"""Claude Code PreToolUse hook entrypoint (skeleton)."""

from __future__ import annotations

import json
import sys
from typing import Any

from speed_dial.config import load_settings
from speed_dial.judge import judge_tool_call
from speed_dial.latency import LatencyRecord, append_latency_log, measure_ms
from speed_dial.types import HookRequest


def _deny_payload(reason: str) -> dict[str, Any]:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }


def _parse_stdin(raw: str) -> HookRequest:
    data = json.loads(raw) if raw.strip() else {}
    if not isinstance(data, dict):
        raise ValueError("hook input must be a JSON object")
    tool_input = data.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        tool_input = {}
    return HookRequest(
        raw=data,
        tool_name=str(data.get("tool_name") or ""),
        tool_input=tool_input,
    )


def main(argv: list[str] | None = None) -> int:
    """
    Read PreToolUse JSON from stdin; write decision JSON to stdout; exit 0.

    Fail closed on any error. Latency is logged when possible.
    """
    _ = argv
    settings = load_settings()
    raw = sys.stdin.read()

    try:
        with measure_ms() as elapsed:
            try:
                request = _parse_stdin(raw)
            except Exception as exc:  # noqa: BLE001 — fail closed
                payload = _deny_payload(
                    f"Speed Dial could not parse hook input ({exc}). Fail closed."
                )
                json.dump(payload, sys.stdout)
                sys.stdout.write("\n")
                return 0

            result = judge_tool_call(request, settings=settings)

        latency_ms = elapsed[0] if elapsed else result.latency_ms
        result.latency_ms = latency_ms

        try:
            append_latency_log(
                settings.latency_log,
                LatencyRecord(
                    tier=str(result.tier),
                    decision=result.decision,
                    latency_ms=latency_ms,
                    agreement=result.agreement,
                    samples=settings.samples,
                    uncertain=result.uncertain,
                    tool_name=request.tool_name,
                ),
            )
        except OSError:
            # Logging must not flip us to fail-open.
            pass

        if result.decision == "deny":
            json.dump(_deny_payload(result.reason), sys.stdout)
            sys.stdout.write("\n")
        # allow → no JSON decision; normal Claude permission flow
        return 0

    except Exception as exc:  # noqa: BLE001 — fail closed
        json.dump(
            _deny_payload(f"Speed Dial internal error ({exc}). Fail closed."),
            sys.stdout,
        )
        sys.stdout.write("\n")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
