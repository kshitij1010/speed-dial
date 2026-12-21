"""Decision / latency JSONL logging."""

from __future__ import annotations

import json
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from speed_dial.types import JudgeResult, JudgeSample


@dataclass
class LatencyRecord:
    timestamp: str
    tier: str
    model_id: str
    tool_name: str
    decision: str
    path: str
    agreement: float | None
    uncertain: bool
    latency_ms: float
    samples: int | None = None
    samples_requested: int | None = None
    requests_attempted: int | None = None
    sample_verdicts: list[dict[str, Any]] = field(default_factory=list)
    category: str | None = None
    reason: str | None = None
    session_id: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@contextmanager
def measure_ms() -> Iterator[list[float]]:
    """Yield a one-element list that receives elapsed ms on exit."""
    start = time.perf_counter()
    out: list[float] = []
    try:
        yield out
    finally:
        out.append((time.perf_counter() - start) * 1000.0)


def _sample_dicts(samples: list[JudgeSample]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for s in samples:
        rows.append(
            {
                "verdict": s.verdict,
                "category": s.category,
                "reason": s.reason,
                "latency_ms": round(s.latency_ms, 3),
                "error": s.error,
                "transport_error": s.transport_error,
            }
        )
    return rows


def record_from_result(
    result: JudgeResult,
    *,
    tool_name: str,
    session_id: str = "",
    extra: dict[str, Any] | None = None,
) -> LatencyRecord:
    return LatencyRecord(
        timestamp=datetime.now(timezone.utc).isoformat(),
        tier=str(result.tier),
        model_id=result.model_id,
        tool_name=tool_name,
        decision=result.decision,
        path=result.path,
        agreement=result.agreement,
        uncertain=result.uncertain,
        latency_ms=round(result.latency_ms, 3),
        samples=len(result.samples) or None,
        samples_requested=result.samples_requested,
        requests_attempted=result.requests_attempted,
        sample_verdicts=_sample_dicts(result.samples),
        category=str(result.category) if result.category else None,
        reason=result.reason,
        session_id=session_id or None,
        extra=extra or {},
    )


def append_latency_log(path: str | Path, record: LatencyRecord) -> None:
    """Append one JSON line. Creates parent dirs."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(asdict(record), ensure_ascii=False) + "\n")
