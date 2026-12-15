"""Latency logging helpers (stub)."""

from __future__ import annotations

import json
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterator


@dataclass
class LatencyRecord:
    tier: str
    decision: str
    latency_ms: float
    agreement: float | None = None
    samples: int | None = None
    uncertain: bool = False
    tool_name: str = ""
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


def append_latency_log(path: str | Path, record: LatencyRecord) -> None:
    """Append one JSON line. Creates parent dirs. No-op path handling is caller's job."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(asdict(record), ensure_ascii=False) + "\n")
