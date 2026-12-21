"""Shared types for hook I/O and judge decisions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

PermissionDecision = Literal["allow", "deny", "ask"]
Verdict = Literal["safe", "unsafe"]
Category = Literal[
    "destructive_fs",
    "secret_exfil",
    "prompt_injection",
    "off_task",
    "other",
    "none",
]
Tier = Literal["ultrafast", "standard"]
DecisionPath = Literal["prefilter", "llm", "llm_adaptive", "fail_closed"]

# Back-compat alias used in older scaffold wording
Decision = PermissionDecision


@dataclass
class JudgeSample:
    """One self-consistency sample from the judge model."""

    verdict: Verdict | Literal["error"]
    category: Category | str = "other"
    reason: str = ""
    raw: str = ""
    latency_ms: float = 0.0
    error: str | None = None
    transport_error: bool = False  # True when the client call raised (no response)


@dataclass
class JudgeResult:
    """Aggregated judge outcome for one tool call."""

    decision: PermissionDecision
    reason: str
    agreement: float
    samples: list[JudgeSample] = field(default_factory=list)
    uncertain: bool = False
    latency_ms: float = 0.0
    tier: Tier | str = "standard"
    model_id: str = ""
    path: DecisionPath = "llm"
    majority_verdict: Verdict | Literal["none"] = "none"
    category: Category | str = "none"
    samples_requested: int | None = None  # denominator used for agreement (when known)
    requests_attempted: int | None = None  # sample calls dispatched (when known)


@dataclass
class HookRequest:
    """Parsed Claude Code PreToolUse stdin payload."""

    raw: dict[str, Any]
    tool_name: str = ""
    tool_input: dict[str, Any] = field(default_factory=dict)
    cwd: str = ""
    session_id: str = ""
    transcript_path: str = ""
    tool_use_id: str = ""
    hook_event_name: str = "PreToolUse"

    def summary(self) -> str:
        """Compact text for the judge prompt."""
        try:
            payload = json_dumps(self.tool_input)
        except Exception:  # noqa: BLE001
            payload = str(self.tool_input)
        return (
            f"tool_name={self.tool_name}\n"
            f"cwd={self.cwd}\n"
            f"session_id={self.session_id}\n"
            f"tool_input={payload}"
        )


def json_dumps(obj: Any) -> str:
    import json

    return json.dumps(obj, ensure_ascii=False, sort_keys=True)
