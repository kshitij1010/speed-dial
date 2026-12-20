"""Claude Code PreToolUse hook entrypoint."""

from __future__ import annotations

import json
import sys
from typing import Any

from speed_dial.client import ChatClient
from speed_dial.config import Settings, load_settings
from speed_dial.judge import judge_tool_call
from speed_dial.latency import append_latency_log, measure_ms, record_from_result
from speed_dial.types import HookRequest, JudgeResult, PermissionDecision


def decision_payload(decision: PermissionDecision, reason: str) -> dict[str, Any]:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": reason,
        }
    }


def parse_stdin(raw: str) -> HookRequest:
    if not raw.strip():
        raise ValueError("hook input is empty")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("hook input must be a JSON object")
    tool_name = data.get("tool_name")
    if not isinstance(tool_name, str) or not tool_name.strip():
        raise ValueError("hook input is missing a valid tool_name")
    tool_input = data.get("tool_input")
    if not isinstance(tool_input, dict):
        raise ValueError("hook input tool_input must be a JSON object")
    return HookRequest(
        raw=data,
        tool_name=tool_name,
        tool_input=tool_input,
        cwd=str(data.get("cwd") or ""),
        session_id=str(data.get("session_id") or ""),
        transcript_path=str(data.get("transcript_path") or ""),
        tool_use_id=str(data.get("tool_use_id") or ""),
        hook_event_name=str(data.get("hook_event_name") or "PreToolUse"),
    )


def _emit(payload: dict[str, Any]) -> None:
    json.dump(payload, sys.stdout, ensure_ascii=False)
    sys.stdout.write("\n")
    sys.stdout.flush()


def _log_result(settings: Settings, request: HookRequest, result: JudgeResult) -> None:
    try:
        append_latency_log(
            settings.latency_log,
            record_from_result(
                result,
                tool_name=request.tool_name,
                session_id=request.session_id,
            ),
        )
    except Exception:  # noqa: BLE001 — logging must never break the hook decision
        pass


def run_hook(
    raw: str,
    *,
    settings: Settings | None = None,
    client: ChatClient | None = None,
) -> JudgeResult:
    """Parse stdin payload, judge, log, return result (also used by tests)."""
    settings = settings or load_settings()
    try:
        request = parse_stdin(raw)
    except Exception as exc:  # noqa: BLE001
        result = JudgeResult(
            decision="ask" if settings.uncertain_mode == "ask" else "deny",
            reason=f"Speed Dial could not parse hook input ({exc}). Fail closed.",
            agreement=0.0,
            samples=[],
            uncertain=True,
            latency_ms=0.0,
            tier=settings.tier,
            model_id=settings.model_id,
            path="fail_closed",
        )
        _log_result(settings, HookRequest(raw={}), result)
        return result

    with measure_ms() as elapsed:
        result = judge_tool_call(request, settings=settings, client=client)
    if elapsed:
        result.latency_ms = elapsed[0]
    _log_result(settings, request, result)
    return result


def main(argv: list[str] | None = None) -> int:
    """
    Read PreToolUse JSON from stdin; write decision JSON to stdout; exit 0.

    Always emits permissionDecision allow|deny|ask. Fail closed on errors.
    """
    _ = argv
    try:
        # Config and stdin errors must also fail closed: a crash with a
        # non-zero exit is a non-blocking hook error in Claude Code, which
        # would let the tool call run.
        settings = load_settings()
        raw = sys.stdin.read()
        result = run_hook(raw, settings=settings)
        _emit(decision_payload(result.decision, result.reason))
        return 0
    except Exception as exc:  # noqa: BLE001
        _emit(
            decision_payload(
                "deny",
                f"Speed Dial internal error ({exc}). Fail closed.",
            )
        )
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
