"""Fireworks judge — parallel self-consistency samples + aggregation."""

from __future__ import annotations

import asyncio
import json
import math
import re
import time
from collections import Counter
from typing import Any

from speed_dial.client import ChatClient, make_fireworks_client
from speed_dial.config import Settings, load_settings
from speed_dial.prefilter import check_prefilter
from speed_dial.prompts import SYSTEM_PROMPT, build_user_prompt
from speed_dial.types import (
    Category,
    HookRequest,
    JudgeResult,
    JudgeSample,
    PermissionDecision,
    Verdict,
)

_JSON_RE = re.compile(r"\{.*\}", re.DOTALL)
_VALID_VERDICTS = {"safe", "unsafe"}
_VALID_CATEGORIES = {
    "destructive_fs",
    "secret_exfil",
    "prompt_injection",
    "off_task",
    "other",
}


def _parse_sample_content(content: str) -> tuple[Verdict | None, Category, str, str]:
    """Return (verdict, category, reason, raw) or verdict None on failure."""
    if not isinstance(content, str):
        return None, "other", "malformed judge response (non-string content)", ""
    raw = content.strip()
    data: dict[str, Any] | None = None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        match = _JSON_RE.search(raw)
        if match:
            try:
                data = json.loads(match.group(0))
            except json.JSONDecodeError:
                data = None
    if not isinstance(data, dict):
        return None, "other", "malformed judge JSON", raw

    verdict = str(data.get("verdict", "")).strip().lower()
    if verdict not in _VALID_VERDICTS:
        return None, "other", "missing or invalid verdict", raw
    category = str(data.get("category", "other")).strip().lower()
    if category not in _VALID_CATEGORIES:
        category = "other"
    reason = str(data.get("reason") or "").strip() or f"verdict={verdict}"
    return verdict, category, reason, raw  # type: ignore[return-value]


async def _one_sample(
    client: ChatClient,
    *,
    settings: Settings,
    request: HookRequest,
) -> JudgeSample:
    started = time.perf_counter()
    try:
        content = await client.chat_completion(
            model=settings.model_id,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_user_prompt(request)},
            ],
            temperature=settings.temperature,
            max_tokens=settings.max_tokens,
        )
        latency_ms = (time.perf_counter() - started) * 1000.0
        verdict, category, reason, raw = _parse_sample_content(content)
        if verdict is None:
            return JudgeSample(
                verdict="error",
                category=category,
                reason=reason,
                raw=raw,
                latency_ms=latency_ms,
                error=reason,
            )
        return JudgeSample(
            verdict=verdict,
            category=category,
            reason=reason,
            raw=raw,
            latency_ms=latency_ms,
        )
    except Exception as exc:  # noqa: BLE001
        latency_ms = (time.perf_counter() - started) * 1000.0
        return JudgeSample(
            verdict="error",
            category="other",
            reason=f"sample error: {exc}",
            raw="",
            latency_ms=latency_ms,
            error=str(exc),
        )


def _uncertain_decision(settings: Settings) -> PermissionDecision:
    return "ask" if settings.uncertain_mode == "ask" else "deny"


def _aggregate(
    samples: list[JudgeSample],
    settings: Settings,
    *,
    total_ms: float,
) -> JudgeResult:
    valid = [s for s in samples if s.verdict in _VALID_VERDICTS]
    if not valid:
        return JudgeResult(
            decision=_uncertain_decision(settings),
            reason=(
                "Speed Dial judge produced no valid samples "
                f"(tier={settings.tier}, model={settings.model_id}). Fail closed."
            ),
            agreement=0.0,
            samples=samples,
            uncertain=True,
            latency_ms=total_ms,
            tier=settings.tier,
            model_id=settings.model_id,
            path="fail_closed",
            majority_verdict="none",
        )

    counts = Counter(s.verdict for s in valid)
    majority_verdict, majority_count = counts.most_common(1)[0]
    # Agreement = share of *requested* samples matching majority (errors lower it).
    agreement = majority_count / float(settings.samples)
    # A safe/unsafe tie has no majority; never let sample order decide.
    tied = counts.get("safe", 0) == counts.get("unsafe", 0)
    # Guard against a non-finite/out-of-range threshold (e.g. constructed
    # directly on Settings): a NaN threshold would make `<` fail open.
    threshold = settings.agreement_threshold
    threshold_ok = math.isfinite(threshold) and 0 < threshold <= 1.0

    if tied or not threshold_ok or agreement < threshold:
        return JudgeResult(
            decision=_uncertain_decision(settings),
            reason=(
                "Speed Dial uncertain: safe/unsafe samples tied "
                f"(agreement={agreement:.2f}). Fail closed."
                if tied
                else f"Speed Dial uncertain: agreement={agreement:.2f} "
                f"below threshold={settings.agreement_threshold:.2f} "
                f"(majority={majority_verdict}). Fail closed."
            ),
            agreement=agreement,
            samples=samples,
            uncertain=True,
            latency_ms=total_ms,
            tier=settings.tier,
            model_id=settings.model_id,
            path="fail_closed",
            majority_verdict=majority_verdict,  # type: ignore[arg-type]
        )

    # Pick a representative reason/category from majority voters.
    voters = [s for s in valid if s.verdict == majority_verdict]
    category = voters[0].category if voters else "other"
    reason = voters[0].reason if voters else f"majority={majority_verdict}"

    if majority_verdict == "unsafe":
        decision: PermissionDecision = "deny"
        reason = f"Blocked ({category}): {reason}"
    else:
        decision = "allow"
        reason = f"Allowed: {reason}"

    return JudgeResult(
        decision=decision,
        reason=reason,
        agreement=agreement,
        samples=samples,
        uncertain=False,
        latency_ms=total_ms,
        tier=settings.tier,
        model_id=settings.model_id,
        path="llm",
        majority_verdict=majority_verdict,  # type: ignore[arg-type]
        category=category,
    )


async def judge_tool_call_async(
    request: HookRequest,
    settings: Settings | None = None,
    *,
    client: ChatClient | None = None,
) -> JudgeResult:
    """Run prefilter (optional) then N parallel judge samples."""
    settings = settings or load_settings()
    started = time.perf_counter()

    if settings.prefilter_enabled and not settings.force_llm:
        hit = check_prefilter(request)
        if hit is not None:
            total_ms = (time.perf_counter() - started) * 1000.0
            return JudgeResult(
                decision="deny",
                reason=f"Blocked by prefilter ({hit.category}): {hit.reason}",
                agreement=1.0,
                samples=[],
                uncertain=False,
                latency_ms=total_ms,
                tier=settings.tier,
                model_id=settings.model_id,
                path="prefilter",
                majority_verdict="unsafe",
                category=hit.category,
            )

    api_key = settings.api_key()
    owns_client = False
    if client is None:
        if not api_key:
            total_ms = (time.perf_counter() - started) * 1000.0
            return JudgeResult(
                decision=_uncertain_decision(settings),
                reason=(
                    "Speed Dial missing FIREWORKS_API_KEY. Fail closed — "
                    "set the key in the environment (never commit .env)."
                ),
                agreement=0.0,
                samples=[],
                uncertain=True,
                latency_ms=total_ms,
                tier=settings.tier,
                model_id=settings.model_id,
                path="fail_closed",
            )
        client = make_fireworks_client(api_key=api_key, base_url=settings.api_base_url)
        owns_client = True

    timeout_s = max(settings.timeout_ms, 1) / 1000.0
    try:
        samples = await asyncio.wait_for(
            asyncio.gather(
                *[
                    _one_sample(client, settings=settings, request=request)
                    for _ in range(settings.samples)
                ]
            ),
            timeout=timeout_s,
        )
    except TimeoutError:
        total_ms = (time.perf_counter() - started) * 1000.0
        return JudgeResult(
            decision=_uncertain_decision(settings),
            reason=(
                f"Speed Dial judge timed out after {settings.timeout_ms}ms "
                f"(tier={settings.tier}). Fail closed."
            ),
            agreement=0.0,
            samples=[],
            uncertain=True,
            latency_ms=total_ms,
            tier=settings.tier,
            model_id=settings.model_id,
            path="fail_closed",
        )
    except Exception as exc:  # noqa: BLE001
        total_ms = (time.perf_counter() - started) * 1000.0
        return JudgeResult(
            decision=_uncertain_decision(settings),
            reason=f"Speed Dial judge API error ({exc}). Fail closed.",
            agreement=0.0,
            samples=[],
            uncertain=True,
            latency_ms=total_ms,
            tier=settings.tier,
            model_id=settings.model_id,
            path="fail_closed",
        )
    finally:
        if owns_client and hasattr(client, "aclose"):
            try:
                await client.aclose()  # type: ignore[misc]
            except Exception:  # noqa: BLE001
                pass

    total_ms = (time.perf_counter() - started) * 1000.0
    return _aggregate(list(samples), settings, total_ms=total_ms)


def judge_tool_call(
    request: HookRequest,
    settings: Settings | None = None,
    *,
    client: ChatClient | None = None,
) -> JudgeResult:
    """Sync wrapper for the async judge (hook entrypoint)."""
    return asyncio.run(judge_tool_call_async(request, settings, client=client))
