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
from speed_dial.prompts import SYSTEM_PROMPT, build_user_prompt, system_prompt_for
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
    context_summary: str | None = None,
) -> JudgeSample:
    started = time.perf_counter()
    try:
        content = await client.chat_completion(
            model=settings.model_id,
            messages=[
                {"role": "system", "content": system_prompt_for(context_summary)},
                {"role": "user", "content": build_user_prompt(request, context_summary=context_summary)},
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
            transport_error=True,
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
            samples_requested=settings.samples,
            requests_attempted=settings.samples,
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
            samples_requested=settings.samples,
            requests_attempted=settings.samples,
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
        samples_requested=settings.samples,
        requests_attempted=settings.samples,
    )


async def _judge_adaptive(
    client: ChatClient,
    settings: Settings,
    request: HookRequest,
    *,
    started: float,
    context_summary: str | None = None,
) -> JudgeResult:
    """Experimental, opt-in adaptive ensemble (SPEED_DIAL_ADAPTIVE=1).

    Escalation rule (bounded by the same overall deadline, settings.timeout_ms):
      1. One fast sample, budget = half the overall timeout (min 1 ms).
         - error / unparseable / timeout / cancellation -> fail closed.
         - verdict == "unsafe" -> deny immediately (blocking early is the
           conservative direction; no safety is traded away).
         - verdict == "safe" -> NOT allowed on a lone uncalibrated sample.
      2. Escalate: run the remaining (samples - 1) samples in parallel within
         the remaining deadline, then aggregate all samples with the normal
         rules (agreement threshold, tie -> fail closed, errors lower
         agreement).
    Default behavior (adaptive_ensemble False) is unchanged.
    """
    timeout_s = max(settings.timeout_ms, 1) / 1000.0
    deadline = started + timeout_s

    def elapsed_ms() -> float:
        return (time.perf_counter() - started) * 1000.0

    def fail(
        reason: str,
        samples: list[JudgeSample] | None = None,
        *,
        requested: int = 0,
        attempted: int = 0,
    ) -> JudgeResult:
        return JudgeResult(
            decision=_uncertain_decision(settings),
            reason=reason,
            agreement=0.0,
            samples=samples or [],
            uncertain=True,
            latency_ms=elapsed_ms(),
            tier=settings.tier,
            model_id=settings.model_id,
            path="fail_closed",
            samples_requested=requested,
            requests_attempted=attempted,
        )

    stage1_budget = max(0.001, timeout_s / 2.0)
    remaining_before_first = deadline - time.perf_counter()
    if remaining_before_first <= 0:
        return fail(
            "Speed Dial adaptive judge deadline expired before first sample. Fail closed."
        )
    stage1_budget = min(stage1_budget, remaining_before_first)
    try:
        first = await asyncio.wait_for(
            _one_sample(client, settings=settings, request=request, context_summary=context_summary),
            timeout=stage1_budget,
        )
    except TimeoutError:
        return fail(
            f"Speed Dial adaptive judge timed out in first-sample stage after "
            f"{int(stage1_budget * 1000)}ms (tier={settings.tier}). Fail closed.",
            requested=1,
            attempted=1,
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001
        return fail(
            f"Speed Dial adaptive judge API error ({exc}). Fail closed.",
            requested=1,
            attempted=1,
        )

    if first.verdict == "error":
        return fail(
            f"Speed Dial adaptive first sample failed ({first.error or first.reason}). Fail closed.",
            [first],
            requested=1,
            attempted=1,
        )
    if first.verdict == "unsafe":
        return JudgeResult(
            decision="deny",
            reason=f"Blocked ({first.category}): {first.reason} [adaptive: 1 sample]",
            agreement=1.0,
            samples=[first],
            uncertain=False,
            latency_ms=elapsed_ms(),
            tier=settings.tier,
            model_id=settings.model_id,
            path="llm_adaptive",
            majority_verdict="unsafe",
            category=first.category,
            samples_requested=1,
            requests_attempted=1,
        )

    # first.verdict == "safe": escalate to the full parallel batch.
    remaining = deadline - time.perf_counter()
    if remaining <= 0:
        return fail(
            "Speed Dial adaptive judge deadline expired before escalation. Fail closed.",
            [first],
            requested=1,
            attempted=1,
        )
    extra = settings.samples - 1
    if extra <= 0:
        return fail(
            "Speed Dial adaptive judge cannot escalate (samples < 2). Fail closed.",
            [first],
            requested=1,
            attempted=1,
        )
    try:
        rest = await asyncio.wait_for(
            asyncio.gather(
                *[
                    _one_sample(
                        client, settings=settings, request=request,
                        context_summary=context_summary,
                    )
                    for _ in range(extra)
                ]
            ),
            timeout=remaining,
        )
    except TimeoutError:
        return fail(
            f"Speed Dial adaptive judge timed out during escalation after "
            f"{settings.timeout_ms}ms (tier={settings.tier}). Fail closed.",
            [first],
            requested=settings.samples,
            attempted=settings.samples,
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001
        return fail(
            f"Speed Dial adaptive judge API error during escalation ({exc}). Fail closed.",
            [first],
            requested=settings.samples,
            attempted=settings.samples,
        )

    samples = [first] + list(rest)
    result = _aggregate(samples, settings, total_ms=elapsed_ms())
    if result.path == "llm":
        result.path = "llm_adaptive"
        result.reason = f"{result.reason} [adaptive: escalated to {settings.samples} samples]"
    result.samples_requested = settings.samples
    result.requests_attempted = settings.samples
    return result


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

    # Opt-in context summary (SPEED_DIAL_CONTEXT=1). Read only when an LLM call
    # will actually be made (after prefilter short-circuit and key check). When
    # disabled (default), the transcript is never read. Requires a configured
    # trusted session root (context_root); otherwise fails closed (no context).
    context_summary: str | None = None
    if settings.context_enabled and request.transcript_path and settings.context_root:
        from speed_dial.context import summarize_transcript, validate_summary

        raw_summary = summarize_transcript(
            request.transcript_path, root=settings.context_root
        )
        context_summary = validate_summary(raw_summary) or None

    if settings.adaptive_ensemble:
        try:
            return await _judge_adaptive(
                client, settings, request, started=started, context_summary=context_summary
            )
        finally:
            if owns_client and hasattr(client, "aclose"):
                try:
                    await client.aclose()  # type: ignore[misc]
                except Exception:  # noqa: BLE001
                    pass

    timeout_s = max(settings.timeout_ms, 1) / 1000.0
    try:
        samples = await asyncio.wait_for(
            asyncio.gather(
                *[
                    _one_sample(
                        client, settings=settings, request=request,
                        context_summary=context_summary,
                    )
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
            # gather dispatched all samples before the overall deadline fired.
            samples_requested=settings.samples,
            requests_attempted=settings.samples,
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
            # gather dispatched all samples before the batch-level error surfaced.
            samples_requested=settings.samples,
            requests_attempted=settings.samples,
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
