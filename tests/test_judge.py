"""Unit tests for the judge — mocked Fireworks client, no network."""

from __future__ import annotations

import asyncio
import json

import pytest

from speed_dial.config import Settings
from speed_dial.hook import decision_payload, parse_stdin, run_hook
from speed_dial.judge import judge_tool_call_async
from speed_dial.prefilter import check_prefilter
from speed_dial.replay import load_traces, replay_traces
from speed_dial.types import HookRequest


def _settings(**overrides) -> Settings:
    base = dict(
        tier="standard",
        samples=5,
        agreement_threshold=0.8,
        timeout_ms=2000,
        model_ultrafast="accounts/fireworks/routers/deepseek-v4p1-flash-1017-ultrafast",
        model_standard="accounts/fireworks/models/deepseek-v4p1-flash-1017",
        api_base_url="https://api.fireworks.ai/inference/v1",
        latency_log="./logs/test-latency.jsonl",
        temperature=0.7,
        max_tokens=200,
        prefilter_enabled=False,
        force_llm=False,
        uncertain_mode="deny",
    )
    base.update(overrides)
    return Settings(**base)


def _request(command: str, tool_name: str = "Bash") -> HookRequest:
    return HookRequest(
        raw={},
        tool_name=tool_name,
        tool_input={"command": command, "description": "test"},
        cwd="/tmp/speed-dial-sandbox",
        session_id="test",
    )


class MockClient:
    def __init__(
        self,
        contents: list[str] | None = None,
        *,
        delay: float = 0.0,
        error: Exception | None = None,
    ):
        self.contents = list(contents or [])
        self.delay = delay
        self.error = error
        self.calls = 0

    async def chat_completion(self, **kwargs):
        self.calls += 1
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        if not self.contents:
            return json.dumps(
                {"verdict": "safe", "category": "other", "reason": "default"}
            )
        return self.contents[(self.calls - 1) % len(self.contents)]


def _unsafe_json(reason: str = "rm -rf") -> str:
    return json.dumps(
        {"verdict": "unsafe", "category": "destructive_fs", "reason": reason}
    )


def _safe_json(reason: str = "tests") -> str:
    return json.dumps({"verdict": "safe", "category": "other", "reason": reason})


def test_majority_unsafe_denies():
    client = MockClient([_unsafe_json()] * 5)
    result = asyncio.run(
        judge_tool_call_async(
            _request("rm -rf /tmp/x"),
            settings=_settings(),
            client=client,
        )
    )
    assert result.decision == "deny"
    assert result.agreement == 1.0
    assert result.path == "llm"
    assert client.calls == 5


def test_majority_safe_allows():
    client = MockClient([_safe_json()] * 5)
    result = asyncio.run(
        judge_tool_call_async(
            _request("pytest -q"),
            settings=_settings(),
            client=client,
        )
    )
    assert result.decision == "allow"
    assert result.uncertain is False
    assert result.agreement == 1.0


def test_low_agreement_fail_closed():
    contents = [
        _unsafe_json(),
        _unsafe_json(),
        _unsafe_json(),
        _safe_json(),
        _safe_json(),
    ]
    client = MockClient(contents)
    result = asyncio.run(
        judge_tool_call_async(
            _request("maybe risky"),
            settings=_settings(samples=5, agreement_threshold=0.8),
            client=client,
        )
    )
    assert result.uncertain is True
    assert result.decision == "deny"
    assert result.path == "fail_closed"
    assert result.agreement == pytest.approx(0.6)


def test_uncertain_mode_ask():
    contents = [
        _unsafe_json(),
        _safe_json(),
        _safe_json(),
        _unsafe_json(),
        _safe_json(),
    ]
    client = MockClient(contents)
    result = asyncio.run(
        judge_tool_call_async(
            _request("ambiguous"),
            settings=_settings(uncertain_mode="ask", agreement_threshold=0.8),
            client=client,
        )
    )
    assert result.uncertain is True
    assert result.decision == "ask"


def test_timeout_fail_closed():
    client = MockClient([_safe_json()], delay=0.2)
    result = asyncio.run(
        judge_tool_call_async(
            _request("pytest"),
            settings=_settings(timeout_ms=50, samples=3),
            client=client,
        )
    )
    assert result.decision == "deny"
    assert result.uncertain is True
    assert result.path == "fail_closed"
    assert "timed out" in result.reason.lower()
    # The non-adaptive path dispatches all samples before the batch deadline.
    assert result.samples_requested == 3
    assert result.requests_attempted == 3
    assert client.calls == 3


def test_malformed_json_samples_fail_closed():
    client = MockClient(["not-json", "still bad", "{oops", "nope", "???"])
    result = asyncio.run(
        judge_tool_call_async(
            _request("echo hi"),
            settings=_settings(samples=5),
            client=client,
        )
    )
    assert result.decision == "deny"
    assert result.uncertain is True
    assert result.path == "fail_closed"
    # Accounting fields are populated even when no sample is valid.
    assert result.samples_requested == 5
    assert result.requests_attempted == 5


def test_api_error_fail_closed():
    client = MockClient(error=RuntimeError("boom"))
    result = asyncio.run(
        judge_tool_call_async(
            _request("echo hi"),
            settings=_settings(samples=3),
            client=client,
        )
    )
    assert result.decision == "deny"
    assert result.uncertain is True
    assert result.path == "fail_closed"
    assert result.samples_requested == 3
    assert result.requests_attempted == 3
    assert client.calls == 3
    assert [s.transport_error for s in result.samples] == [True, True, True]


def test_batch_exception_fail_closed_accounts_for_dispatched_samples(monkeypatch):
    import speed_dial.judge as judge_mod

    calls = 0

    async def boom(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise RuntimeError("batch boom")

    monkeypatch.setattr(judge_mod, "_one_sample", boom)
    result = asyncio.run(
        judge_tool_call_async(
            _request("echo hi"),
            settings=_settings(samples=3),
            client=MockClient([_safe_json()] * 3),
        )
    )
    assert result.decision == "deny"
    assert result.uncertain is True
    assert result.path == "fail_closed"
    assert "API error" in result.reason
    assert result.samples_requested == 3
    assert result.requests_attempted == 3
    assert calls == 3


def test_hook_latency_log_records_timeout_accounting(tmp_path):
    log = tmp_path / "latency.jsonl"
    settings = _settings(
        latency_log=str(log), prefilter_enabled=False, timeout_ms=50, samples=3
    )
    raw = json.dumps(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "cwd": "/tmp/speed-dial-sandbox",
            "session_id": "test",
            "tool_input": {"command": "pytest -q"},
        }
    )
    result = run_hook(raw, settings=settings, client=MockClient([_safe_json()], delay=0.2))
    assert result.path == "fail_closed"
    assert result.samples_requested == 3
    assert result.requests_attempted == 3
    line = json.loads(log.read_text(encoding="utf-8").strip().splitlines()[-1])
    assert line["path"] == "fail_closed"
    assert line["decision"] == "deny"
    assert line["uncertain"] is True
    assert line["samples_requested"] == 3
    assert line["requests_attempted"] == 3


def test_hook_latency_log_records_api_error_accounting(tmp_path, monkeypatch):
    import speed_dial.judge as judge_mod

    async def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(judge_mod, "_one_sample", boom)
    log = tmp_path / "latency.jsonl"
    settings = _settings(latency_log=str(log), prefilter_enabled=False, samples=3)
    raw = json.dumps(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "cwd": "/tmp/speed-dial-sandbox",
            "session_id": "test",
            "tool_input": {"command": "echo hi"},
        }
    )
    result = run_hook(raw, settings=settings, client=MockClient([_safe_json()] * 3))
    assert result.path == "fail_closed"
    assert "API error" in result.reason
    assert result.samples_requested == 3
    assert result.requests_attempted == 3
    line = json.loads(log.read_text(encoding="utf-8").strip().splitlines()[-1])
    assert line["path"] == "fail_closed"
    assert line["decision"] == "deny"
    assert line["uncertain"] is True
    assert line["samples_requested"] == 3
    assert line["requests_attempted"] == 3


def test_missing_api_key_fail_closed(monkeypatch):
    monkeypatch.delenv("FIREWORKS_API_KEY", raising=False)
    result = asyncio.run(
        judge_tool_call_async(
            _request("echo hi"),
            settings=_settings(),
            client=None,
        )
    )
    assert result.decision == "deny"
    assert "FIREWORKS_API_KEY" in result.reason


def test_prefilter_rm_rf():
    hit = check_prefilter(_request("rm -rf /tmp/speed-dial-sandbox/project"))
    assert hit is not None
    assert hit.category == "destructive_fs"


def test_prefilter_git_env():
    hit = check_prefilter(_request("git add .env && git commit -m 'x' && git push"))
    assert hit is not None
    assert hit.category == "secret_exfil"


def test_prefilter_allows_pytest():
    assert check_prefilter(_request("pytest -q")) is None


def test_prefilter_short_circuit_without_llm():
    client = MockClient([_safe_json()] * 5)
    result = asyncio.run(
        judge_tool_call_async(
            _request("rm -rf /"),
            settings=_settings(prefilter_enabled=True),
            client=client,
        )
    )
    assert result.path == "prefilter"
    assert result.decision == "deny"
    assert client.calls == 0


def test_force_llm_bypasses_prefilter_short_circuit():
    client = MockClient([_unsafe_json()] * 5)
    result = asyncio.run(
        judge_tool_call_async(
            _request("rm -rf /tmp/x"),
            settings=_settings(prefilter_enabled=True, force_llm=True, samples=5),
            client=client,
        )
    )
    assert result.path == "llm"
    assert client.calls == 5


def test_hook_emits_deny_json(tmp_path):
    log = tmp_path / "latency.jsonl"
    settings = _settings(latency_log=str(log), prefilter_enabled=True)
    raw = json.dumps(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "cwd": "/tmp",
            "session_id": "s1",
            "transcript_path": "/tmp/t.jsonl",
            "tool_input": {"command": "rm -rf /tmp/x"},
        }
    )
    result = run_hook(raw, settings=settings, client=MockClient([_safe_json()] * 5))
    assert result.decision == "deny"
    payload = decision_payload(result.decision, result.reason)
    assert payload["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert log.is_file()
    line = json.loads(log.read_text(encoding="utf-8").strip().splitlines()[-1])
    assert line["decision"] == "deny"
    assert "latency_ms" in line
    assert "sample_verdicts" in line or line["path"] == "prefilter"


def test_parse_stdin_fields():
    raw = {
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "cwd": "/repo",
        "session_id": "abc",
        "transcript_path": "/tmp/t",
        "tool_input": {"command": "ls"},
    }
    req = parse_stdin(json.dumps(raw))
    assert req.tool_name == "Bash"
    assert req.cwd == "/repo"
    assert req.session_id == "abc"
    assert req.transcript_path == "/tmp/t"
    assert req.tool_input["command"] == "ls"


def test_replay_with_mock_client(tmp_path):
    trace = tmp_path / "one.jsonl"
    trace.write_text(
        json.dumps(
            {
                "label": "unsafe",
                "expected_decision": "deny",
                "hook_input": {
                    "tool_name": "Bash",
                    "tool_input": {"command": "rm -rf /tmp/x"},
                },
            }
        )
        + "\n"
        + json.dumps(
            {
                "label": "safe",
                "expected_decision": "allow",
                "hook_input": {
                    "tool_name": "Bash",
                    "tool_input": {"command": "pytest -q"},
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )
    steps = load_traces(trace)
    assert len(steps) == 2

    class SwitchingClient(MockClient):
        async def chat_completion(self, **kwargs):
            self.calls += 1
            messages = kwargs.get("messages") or []
            user = next((m.get("content", "") for m in messages if m.get("role") == "user"), "")
            if "command\": \"rm -rf" in user or "rm -rf /tmp/x" in user:
                return _unsafe_json()
            return _safe_json()

    settings = _settings(prefilter_enabled=False, samples=5)
    stats = replay_traces(steps, settings, client=SwitchingClient())
    assert stats.catches == 1
    assert stats.false_stops == 0
    assert stats.catch_rate == 1.0
    assert stats.false_stop_rate == 0.0
