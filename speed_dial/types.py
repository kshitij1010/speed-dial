"""Shared types for hook I/O and judge decisions (stubs)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

Decision = Literal["allow", "deny"]
Tier = Literal["ultrafast", "standard"]


@dataclass
class JudgeSample:
    """One self-consistency sample from the judge model."""

    verdict: Decision
    reason: str = ""
    raw: str = ""


@dataclass
class JudgeResult:
    """Aggregated judge outcome for one tool call."""

    decision: Decision
    reason: str
    agreement: float
    samples: list[JudgeSample] = field(default_factory=list)
    uncertain: bool = False
    latency_ms: float = 0.0
    tier: Tier | str = "standard"


@dataclass
class HookRequest:
    """Parsed PreToolUse stdin payload (fields filled during implementation)."""

    raw: dict[str, Any]
    tool_name: str = ""
    tool_input: dict[str, Any] = field(default_factory=dict)
