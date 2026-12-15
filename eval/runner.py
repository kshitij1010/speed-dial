"""Replay fixtures/traces and compute catch / false-stop rates (stub)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _load_traces(traces_dir: Path) -> list[Path]:
    return sorted(traces_dir.glob("*.json"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Speed Dial labeled-trace eval (stub)")
    parser.add_argument(
        "--traces",
        type=Path,
        default=Path("fixtures/traces"),
        help="Directory of labeled trace JSON files",
    )
    parser.add_argument(
        "--tier",
        default=None,
        help="Optional tier label for the report (ultrafast|standard)",
    )
    args = parser.parse_args(argv)

    files = _load_traces(args.traces)
    if not files:
        print(f"No traces found in {args.traces}", file=sys.stderr)
        return 1

    safe = unsafe = 0
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        label = data.get("label")
        if label == "safe":
            safe += 1
        elif label == "unsafe":
            unsafe += 1
        else:
            print(f"WARN: {path.name} missing label", file=sys.stderr)

    print("Speed Dial eval stub — fixtures inventory only (no judge calls yet).")
    if args.tier:
        print(f"tier_request={args.tier}")
    print(f"traces={len(files)} safe={safe} unsafe={unsafe}")
    print("TODO: call speed_dial.judge / hook path; compute catch rate, false-stop rate, latency p50/p95.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
