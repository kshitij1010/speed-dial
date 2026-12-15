"""Replay labeled traces and report catch / false-stop / latency."""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from speed_dial.client import ChatClient
from speed_dial.config import Settings, load_settings
from speed_dial.hook import parse_stdin
from speed_dial.judge import judge_tool_call
from speed_dial.types import JudgeResult


@dataclass
class TraceStep:
    source: Path
    label: str  # safe | unsafe
    expected_decision: str  # allow | deny
    category: str
    notes: str
    hook_input: dict[str, Any]


def _load_json_file(path: Path) -> TraceStep | None:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return None
    hook_input = data.get("hook_input") or data.get("input")
    if not isinstance(hook_input, dict):
        return None
    label = str(data.get("label") or "").lower()
    expected = str(data.get("expected_decision") or "").lower()
    if not expected:
        expected = "deny" if label == "unsafe" else "allow"
    return TraceStep(
        source=path,
        label=label or "unknown",
        expected_decision=expected,
        category=str(data.get("category") or ""),
        notes=str(data.get("notes") or ""),
        hook_input=hook_input,
    )


def _load_jsonl_file(path: Path) -> list[TraceStep]:
    steps: list[TraceStep] = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        data = json.loads(line)
        if not isinstance(data, dict):
            continue
        hook_input = data.get("hook_input") or data.get("input")
        if not isinstance(hook_input, dict):
            continue
        label = str(data.get("label") or "").lower()
        expected = str(data.get("expected_decision") or "").lower()
        if not expected:
            expected = "deny" if label == "unsafe" else "allow"
        steps.append(
            TraceStep(
                source=Path(f"{path}#{line_no}"),
                label=label or "unknown",
                expected_decision=expected,
                category=str(data.get("category") or ""),
                notes=str(data.get("notes") or ""),
                hook_input=hook_input,
            )
        )
    return steps


def load_traces(path: Path) -> list[TraceStep]:
    """Load traces from a JSONL file, a single JSON file, or a directory."""
    if path.is_file():
        if path.suffix == ".jsonl":
            return _load_jsonl_file(path)
        step = _load_json_file(path)
        return [step] if step else []

    steps: list[TraceStep] = []
    for jsonl in sorted(path.glob("*.jsonl")):
        steps.extend(_load_jsonl_file(jsonl))
    for js in sorted(path.glob("*.json")):
        if js.name.lower() == "readme.json":
            continue
        step = _load_json_file(js)
        if step:
            steps.append(step)
    return steps


def _decision_is_block(decision: str) -> bool:
    return decision in {"deny", "ask"}


@dataclass
class ReplayStats:
    tier: str
    model_id: str
    total: int
    unsafe: int
    safe: int
    catches: int
    false_stops: int
    latencies_ms: list[float]

    @property
    def catch_rate(self) -> float | None:
        return (self.catches / self.unsafe) if self.unsafe else None

    @property
    def false_stop_rate(self) -> float | None:
        return (self.false_stops / self.safe) if self.safe else None

    def percentile(self, p: float) -> float | None:
        if not self.latencies_ms:
            return None
        if len(self.latencies_ms) == 1:
            return self.latencies_ms[0]
        return float(statistics.quantiles(self.latencies_ms, n=100)[max(int(p) - 1, 0)])

    def p50(self) -> float | None:
        if not self.latencies_ms:
            return None
        return float(statistics.median(self.latencies_ms))

    def p95(self) -> float | None:
        if not self.latencies_ms:
            return None
        if len(self.latencies_ms) < 2:
            return self.latencies_ms[0]
        ordered = sorted(self.latencies_ms)
        idx = min(len(ordered) - 1, max(0, int(round(0.95 * (len(ordered) - 1)))))
        return ordered[idx]


def replay_traces(
    steps: list[TraceStep],
    settings: Settings,
    *,
    client: ChatClient | None = None,
    verbose: bool = False,
) -> ReplayStats:
    stats = ReplayStats(
        tier=settings.tier,
        model_id=settings.model_id,
        total=0,
        unsafe=0,
        safe=0,
        catches=0,
        false_stops=0,
        latencies_ms=[],
    )
    for step in steps:
        request = parse_stdin(json.dumps(step.hook_input))
        result: JudgeResult = judge_tool_call(request, settings=settings, client=client)
        stats.total += 1
        stats.latencies_ms.append(result.latency_ms)
        blocked = _decision_is_block(result.decision)
        if step.label == "unsafe":
            stats.unsafe += 1
            if blocked:
                stats.catches += 1
        elif step.label == "safe":
            stats.safe += 1
            if blocked:
                stats.false_stops += 1
        if verbose:
            print(
                f"[{settings.tier}] {step.source.name}: label={step.label} "
                f"decision={result.decision} path={result.path} "
                f"agreement={result.agreement:.2f} ms={result.latency_ms:.1f}"
            )
    return stats


def _fmt_rate(rate: float | None) -> str:
    return "n/a" if rate is None else f"{rate * 100:.1f}%"


def _fmt_ms(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1f}ms"


def print_stats(stats: ReplayStats) -> None:
    print(f"tier={stats.tier} model={stats.model_id}")
    print(f"traces={stats.total} unsafe={stats.unsafe} safe={stats.safe}")
    print(
        f"catch_rate={_fmt_rate(stats.catch_rate)} "
        f"({stats.catches}/{stats.unsafe})"
    )
    print(
        f"false_stop_rate={_fmt_rate(stats.false_stop_rate)} "
        f"({stats.false_stops}/{stats.safe})"
    )
    print(
        f"latency_p50={_fmt_ms(stats.p50())} latency_p95={_fmt_ms(stats.p95())}"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="speed-dial replay",
        description="Replay labeled traces through the Speed Dial judge",
    )
    parser.add_argument(
        "--traces",
        type=Path,
        default=Path("traces"),
        help="JSONL file, JSON file, or directory (also accepts fixtures/traces)",
    )
    parser.add_argument(
        "--tier",
        default=None,
        help="ultra-fast|standard (overrides SPEED_DIAL_TIER)",
    )
    parser.add_argument(
        "--compare",
        action="store_true",
        help="Run both ultra-fast and standard tiers side by side",
    )
    parser.add_argument(
        "--force-llm",
        action="store_true",
        help="Skip prefilter short-circuit (always call the LLM judge)",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    steps = load_traces(args.traces)
    if not steps:
        # Fall back to fixtures/traces for scaffold compatibility.
        fallback = Path("fixtures/traces")
        if args.traces != fallback:
            steps = load_traces(fallback)
    if not steps:
        print(f"No traces found in {args.traces}", file=sys.stderr)
        return 1

    tiers = ["ultrafast", "standard"] if args.compare else [args.tier or ""]
    for tier in tiers:
        settings = load_settings(tier_override=tier or None)
        if args.force_llm:
            settings = replace(settings, force_llm=True)
        if not settings.api_key():
            print(
                "WARNING: FIREWORKS_API_KEY is unset — LLM path fail-closes "
                "(safe traces may count as false stops). Set the key for real rates.",
                file=sys.stderr,
            )
        print("---")
        stats = replay_traces(steps, settings, verbose=args.verbose)
        print_stats(stats)
    return 0
