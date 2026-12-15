"""Fireworks judge client — parallel self-consistency samples (stub)."""

from __future__ import annotations

from speed_dial.config import Settings, load_settings
from speed_dial.types import HookRequest, JudgeResult


def judge_tool_call(
    request: HookRequest,
    settings: Settings | None = None,
) -> JudgeResult:
    """
    Call the Fireworks judge model with N parallel samples and aggregate.

    TODO: implement chat.completions against settings.api_base_url / model_id.
    TODO: fail closed (uncertain deny) on timeout, transport error, or low agreement.
    """
    settings = settings or load_settings()
    _ = request  # unused until implementation

    # Skeleton: always uncertain-deny so a half-wired install fails closed.
    return JudgeResult(
        decision="deny",
        reason=(
            "Speed Dial judge is not implemented yet "
            f"(tier={settings.tier}, model={settings.model_id}). Fail closed."
        ),
        agreement=0.0,
        samples=[],
        uncertain=True,
        latency_ms=0.0,
        tier=settings.tier,
    )
