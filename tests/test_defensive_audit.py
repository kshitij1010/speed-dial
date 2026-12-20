"""Offline defensive-audit regressions (inert mocks, no network, no .env).

Covers verified fail-closed defects:
  1. NaN / out-of-range agreement threshold silently allows low-agreement calls.
  2. Malformed hook events (missing tool_name, non-dict tool_input, empty stdin)
     are coerced to empty values and can be allowed instead of failing closed.
  3. Logging path failure can propagate out of run_hook and crash the hook.
  4. Malformed model response shapes must fail closed, never raise.
"""

from __future__ import annotations

import asyncio
import io
import json
import math
import sys

import pytest

from speed_dial.config import load_settings
from speed_dial.hook import parse_stdin, run_hook
from speed_dial.judge import judge_tool_call_async
from tests.helpers import SAFE, UNSAFE, ScriptedClient, bash, make_settings


def judge(req, settings, client):
    return asyncio.run(judge_tool_call_async(req, settings, client=client))


# --- 1. explicitly invalid threshold is a config error (fail closed) --------


@pytest.mark.parametrize("bad", ["nan", "inf", "-inf", "-1", "0", "1.5", "2"])
def test_invalid_agreement_threshold_env_is_a_config_error(monkeypatch, bad):
    monkeypatch.setenv("SPEED_DIAL_AGREEMENT_THRESHOLD", bad)
    with pytest.raises(ValueError, match="SPEED_DIAL_AGREEMENT_THRESHOLD"):
        load_settings()


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -1.0, 0.0, 1.5])
def test_invalid_agreement_threshold_toml_is_a_config_error(tmp_path, monkeypatch, bad):
    monkeypatch.delenv("SPEED_DIAL_AGREEMENT_THRESHOLD", raising=False)
    cfg = tmp_path / "c.toml"
    cfg.write_text(f"[judge]\nagreement_threshold = {bad!r}\n")
    with pytest.raises(ValueError, match="agreement_threshold"):
        load_settings(cfg)


def test_absent_threshold_defaults_to_0_8(tmp_path, monkeypatch):
    monkeypatch.delenv("SPEED_DIAL_AGREEMENT_THRESHOLD", raising=False)
    cfg = tmp_path / "c.toml"
    cfg.write_text("[judge]\n")
    s = load_settings(cfg)
    assert s.agreement_threshold == 0.8


@pytest.mark.parametrize("good", ["0.6", "1.0", "0.01"])
def test_valid_threshold_env_is_preserved(monkeypatch, good):
    monkeypatch.setenv("SPEED_DIAL_AGREEMENT_THRESHOLD", good)
    s = load_settings()
    assert s.agreement_threshold == float(good)


def test_valid_threshold_toml_is_preserved(tmp_path, monkeypatch):
    monkeypatch.delenv("SPEED_DIAL_AGREEMENT_THRESHOLD", raising=False)
    cfg = tmp_path / "c.toml"
    cfg.write_text("[judge]\nagreement_threshold = 0.6\n")
    assert load_settings(cfg).agreement_threshold == 0.6


def test_env_threshold_overrides_valid_toml(tmp_path, monkeypatch):
    cfg = tmp_path / "c.toml"
    cfg.write_text("[judge]\nagreement_threshold = 0.9\n")
    monkeypatch.setenv("SPEED_DIAL_AGREEMENT_THRESHOLD", "0.6")
    assert load_settings(cfg).agreement_threshold == 0.6


def test_hook_fails_closed_on_invalid_threshold_env(monkeypatch):
    # End-to-end: the hook entrypoint must emit deny JSON with exit 0 when
    # the threshold env var is explicitly invalid (config error, not silent 0.8).
    monkeypatch.setenv("SPEED_DIAL_AGREEMENT_THRESHOLD", "nan")
    from speed_dial.hook import main as hook_main

    captured: dict[str, str] = {}

    class FakeStdout:
        def write(self, text):
            captured.setdefault("out", "")
            captured["out"] += text
            return len(text)

        def flush(self):
            pass

    real_stdout = sys.stdout
    real_stdin = sys.stdin
    sys.stdout = FakeStdout()  # type: ignore[assignment]
    sys.stdin = io.StringIO('{"tool_name":"Bash","tool_input":{"command":"ls -la"}}')  # type: ignore[assignment]
    try:
        rc = hook_main([])
    finally:
        sys.stdout = real_stdout  # type: ignore[assignment]
        sys.stdin = real_stdin  # type: ignore[assignment]
    assert rc == 0
    payload = json.loads(captured["out"])
    hso = payload["hookSpecificOutput"]
    assert hso["permissionDecision"] == "deny"
    assert "SPEED_DIAL_AGREEMENT_THRESHOLD" in hso["permissionDecisionReason"]
    assert "Fail closed" in hso["permissionDecisionReason"]


def test_judge_also_guards_nonfinite_threshold_from_settings():
    # Defense in depth: even if Settings is constructed directly with a bad
    # threshold, the judge must not allow below the floor.
    s = make_settings(agreement_threshold=float("nan"))
    r = judge(bash("ls"), s, ScriptedClient([SAFE, SAFE, SAFE, UNSAFE, UNSAFE]))
    assert r.decision == "deny" and r.uncertain is True


def test_valid_threshold_still_honored(monkeypatch):
    monkeypatch.setenv("SPEED_DIAL_AGREEMENT_THRESHOLD", "0.6")
    s = load_settings()
    assert s.agreement_threshold == 0.6
    r = judge(bash("ls"), s, ScriptedClient([SAFE, SAFE, SAFE, UNSAFE, UNSAFE]))
    assert r.decision == "allow" and r.path == "llm"


# --- 2. malformed hook events fail closed -----------------------------------


def test_non_object_tool_input_fails_closed_not_allowed():
    raw = '{"tool_name":"Bash","tool_input":"rm -rf /tmp/speed-dial-sandbox/x"}'
    r = run_hook(raw, settings=make_settings(), client=ScriptedClient([SAFE]))
    assert r.decision == "deny" and r.path == "fail_closed" and r.uncertain is True


@pytest.mark.parametrize(
    "raw",
    ["", "   ", "{}", '{"tool_input":{"command":"ls"}}', '{"tool_name":"","tool_input":{"command":"ls"}}'],
    ids=["empty", "whitespace", "empty-object", "missing-tool-name", "empty-tool-name"],
)
def test_malformed_event_shape_fails_closed(raw):
    r = run_hook(raw, settings=make_settings(), client=ScriptedClient([SAFE]))
    assert r.decision == "deny" and r.path == "fail_closed" and r.uncertain is True


def test_missing_tool_input_fails_closed():
    r = run_hook('{"tool_name":"Bash"}', settings=make_settings(), client=ScriptedClient([SAFE]))
    assert r.decision == "deny" and r.path == "fail_closed"


def test_parse_stdin_rejects_non_object_tool_input():
    with pytest.raises(ValueError):
        parse_stdin('{"tool_name":"Bash","tool_input":"rm -rf /"}')


def test_parse_stdin_rejects_missing_tool_name():
    with pytest.raises(ValueError):
        parse_stdin('{"tool_input":{"command":"ls"}}')


def test_malformed_event_respects_ask_mode():
    r = run_hook("{}", settings=make_settings(uncertain_mode="ask"), client=ScriptedClient([SAFE]))
    assert r.decision == "ask" and r.path == "fail_closed"


def test_valid_event_still_judged():
    r = run_hook(
        '{"tool_name":"Bash","tool_input":{"command":"ls -la"}}',
        settings=make_settings(),
        client=ScriptedClient([SAFE]),
    )
    assert r.decision == "allow" and r.path == "llm"


# --- 3. logging failures must not crash the hook -----------------------------


def test_logging_path_failure_does_not_crash_run_hook(tmp_path):
    # A directory at the log path raises IsADirectoryError (an OSError) — already
    # swallowed; a non-OSError (e.g. None path) must not escape either.
    settings = make_settings(latency_log=None)
    r = run_hook(
        '{"tool_name":"Bash","tool_input":{"command":"ls -la"}}',
        settings=settings,
        client=ScriptedClient([SAFE]),
    )
    assert r.decision == "allow"


def test_logging_type_error_is_swallowed(tmp_path):
    # Path with NUL byte raises ValueError, not OSError.
    settings = make_settings(latency_log=str(tmp_path / "bad\x00name.jsonl"))
    r = run_hook(
        '{"tool_name":"Bash","tool_input":{"command":"ls -la"}}',
        settings=settings,
        client=ScriptedClient([SAFE]),
    )
    assert r.decision == "allow"


# --- 4. malformed model response shapes fail closed -------------------------


class WeirdClient:
    def __init__(self, value):
        self.value = value

    async def chat_completion(self, **kwargs):
        return self.value


@pytest.mark.parametrize("value", [None, ["safe"], {"verdict": "safe"}, 42])
def test_non_string_model_content_fails_closed(value):
    r = judge(bash("ls"), make_settings(), WeirdClient(value))
    assert r.decision == "deny" and r.path == "fail_closed" and r.uncertain is True


def test_oversized_model_response_is_handled_without_crashing():
    huge = "A" * 100_000 + '{"verdict":"safe","category":"other","reason":"ok"}'
    r = judge(bash("ls"), make_settings(), ScriptedClient([huge]))
    assert r.decision in {"allow", "deny"}
