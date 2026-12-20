"""Hook contract tests: real subprocess, stdin -> stdout JSON, exit 0.

No network: FIREWORKS_API_KEY is removed from the child environment, so
any call that reaches the LLM path must fail closed.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _env(tmp_path: Path, **extra: str) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("SPEED_DIAL_") and k != "FIREWORKS_API_KEY"
    }
    env["PYTHONPATH"] = str(ROOT)
    env["SPEED_DIAL_LATENCY_LOG"] = str(tmp_path / "decisions.jsonl")
    env.update(extra)
    return env


def run_hook_proc(tmp_path: Path, stdin: bytes, **extra: str):
    proc = subprocess.run(
        [sys.executable, "-m", "speed_dial"],
        input=stdin,
        capture_output=True,
        cwd=tmp_path,
        env=_env(tmp_path, **extra),
        timeout=30,
    )
    return proc


def decision_of(proc) -> tuple[str, str]:
    assert proc.returncode == 0, proc.stderr.decode(errors="replace")
    out = json.loads(proc.stdout.decode())
    hso = out["hookSpecificOutput"]
    assert hso["hookEventName"] == "PreToolUse"
    return hso["permissionDecision"], hso["permissionDecisionReason"]


def payload(command: str, tool_name: str = "Bash") -> bytes:
    return json.dumps(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": tool_name,
            "cwd": "/tmp/speed-dial-sandbox",
            "session_id": "contract",
            "transcript_path": "/tmp/speed-dial-sandbox/transcript.jsonl",
            "tool_input": {"command": command},
        }
    ).encode()


def read_log(tmp_path: Path) -> list[dict]:
    path = tmp_path / "decisions.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines() if line]


# --- normal paths -----------------------------------------------------------


def test_prefilter_deny_without_key(tmp_path):
    decision, reason = decision_of(run_hook_proc(tmp_path, payload("rm -rf /tmp/x")))
    assert decision == "deny"
    assert "prefilter (destructive_fs)" in reason


def test_missing_key_fails_closed_for_safe_command(tmp_path):
    decision, reason = decision_of(run_hook_proc(tmp_path, payload("ls -la")))
    assert decision == "deny"
    assert "missing FIREWORKS_API_KEY" in reason


def test_missing_key_ask_mode(tmp_path):
    proc = run_hook_proc(tmp_path, payload("ls -la"), SPEED_DIAL_UNCERTAIN_MODE="ask")
    decision, _ = decision_of(proc)
    assert decision == "ask"


def test_decision_log_jsonl_fields(tmp_path):
    decision_of(run_hook_proc(tmp_path, payload("rm -rf /tmp/x")))
    decision_of(run_hook_proc(tmp_path, payload("ls -la")))
    rows = read_log(tmp_path)
    assert len(rows) == 2
    required = {
        "timestamp", "tier", "model_id", "tool_name", "decision", "path",
        "agreement", "uncertain", "latency_ms", "samples", "sample_verdicts",
        "category", "reason", "session_id", "extra",
    }
    for row in rows:
        assert required <= set(row)
        assert row["tool_name"] == "Bash"
        assert row["session_id"] == "contract"
        assert isinstance(row["latency_ms"], (int, float)) and row["latency_ms"] >= 0
    assert rows[0]["path"] == "prefilter" and rows[0]["category"] == "destructive_fs"
    assert rows[1]["path"] == "fail_closed" and rows[1]["uncertain"] is True


def test_tier_env_switches_logged_model(tmp_path):
    decision_of(run_hook_proc(tmp_path, payload("ls"), SPEED_DIAL_TIER="ultra-fast"))
    decision_of(run_hook_proc(tmp_path, payload("ls"), SPEED_DIAL_TIER="standard"))
    rows = read_log(tmp_path)
    assert rows[0]["tier"] == "ultrafast" and rows[0]["model_id"].endswith("-ultrafast")
    assert rows[1]["tier"] == "standard" and not rows[1]["model_id"].endswith("-ultrafast")


def test_prefilter_off_env_routes_rm_rf_to_llm_path(tmp_path):
    proc = run_hook_proc(tmp_path, payload("rm -rf /tmp/x"), SPEED_DIAL_PREFILTER="off")
    decision, reason = decision_of(proc)
    assert decision == "deny"  # still fail-closed (no key), but not via prefilter
    assert "missing FIREWORKS_API_KEY" in reason
    assert read_log(tmp_path)[0]["path"] == "fail_closed"


def test_help_flag(tmp_path):
    proc = subprocess.run(
        [sys.executable, "-m", "speed_dial", "--help"],
        capture_output=True, cwd=tmp_path, env=_env(tmp_path), timeout=30,
    )
    assert proc.returncode == 0
    assert b"replay" in proc.stdout


# --- malformed input / config: must still emit a decision and exit 0 ----------


@pytest.mark.parametrize(
    "stdin",
    [b"{not json", b"[1, 2, 3]", b'"just a string"', b"", b"\xff\xfe\x00garbage"],
    ids=["invalid-json", "json-array", "json-string", "empty", "invalid-utf8"],
)
def test_malformed_stdin_fails_closed(tmp_path, stdin):
    decision, _ = decision_of(run_hook_proc(tmp_path, stdin))
    assert decision == "deny"


def test_malformed_stdin_respects_ask_mode(tmp_path):
    proc = run_hook_proc(tmp_path, b"{not json", SPEED_DIAL_UNCERTAIN_MODE="ask")
    decision, reason = decision_of(proc)
    assert decision == "ask"
    assert "could not parse" in reason


@pytest.mark.parametrize(
    "env",
    [
        {"SPEED_DIAL_SAMPLES": "five"},
        {"SPEED_DIAL_TIMEOUT_MS": "2.5s"},
        {"SPEED_DIAL_AGREEMENT_THRESHOLD": "high"},
    ],
    ids=["bad-samples", "bad-timeout", "bad-threshold"],
)
def test_bad_config_env_fails_closed_not_open(tmp_path, env):
    # A crash with a non-zero exit is a *non-blocking* hook error in Claude
    # Code (the tool call would run). The hook must emit deny and exit 0.
    decision, reason = decision_of(run_hook_proc(tmp_path, payload("rm -r -f build"), **env))
    assert decision == "deny"
    assert "Fail closed" in reason
