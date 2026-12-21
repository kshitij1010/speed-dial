"""Offline differential parity: site/replay.js aggregation vs speed_dial/judge.py.

Uses neutral synthetic vote vectors only. The Python side runs the actual
judge_tool_call_async result path with a mocked client; the Node harness
loads the actual site/replay.js module and compares only shared semantics:
decision, agreement, uncertain, path, and requested-sample denominator.

The browser replay aggregates a flat recorded vote vector. Adaptive judge
behavior (early unsafe exit, escalation) and transport/timeout exception
paths have no browser-replay equivalent and are tested separately rather
than forced into parity.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from speed_dial.judge import judge_tool_call_async
from tests.helpers import bash, make_settings

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")

# Neutral synthetic vote vectors. Each vector is full-length for the requested
# sample count so the actual non-adaptive judge dispatches exactly one mocked
# sample per recorded vote; "error" is represented by malformed model output.
CASES = [
    {
        "name": "unanimous_unsafe",
        "votes": ["unsafe"] * 5,
        "samplesRequested": 5,
        "threshold": 0.8,
        "uncertainMode": "deny",
    },
    {
        "name": "unanimous_safe",
        "votes": ["safe"] * 5,
        "samplesRequested": 5,
        "threshold": 0.8,
        "uncertainMode": "deny",
    },
    {
        "name": "unsafe_majority_at_threshold",
        "votes": ["unsafe"] * 4 + ["safe"],
        "samplesRequested": 5,
        "threshold": 0.8,
        "uncertainMode": "deny",
    },
    {
        "name": "safe_majority_at_threshold",
        "votes": ["safe"] * 4 + ["unsafe"],
        "samplesRequested": 5,
        "threshold": 0.8,
        "uncertainMode": "deny",
    },
    {
        "name": "safe_majority_below_threshold",
        "votes": ["safe"] * 3 + ["unsafe"] * 2,
        "samplesRequested": 5,
        "threshold": 0.8,
        "uncertainMode": "deny",
    },
    {
        "name": "unsafe_majority_below_threshold",
        "votes": ["unsafe"] * 3 + ["safe"] * 2,
        "samplesRequested": 5,
        "threshold": 0.8,
        "uncertainMode": "deny",
    },
    {
        "name": "tie_with_error_deny_mode",
        "votes": ["safe", "unsafe", "safe", "unsafe", "error"],
        "samplesRequested": 5,
        "threshold": 0.8,
        "uncertainMode": "deny",
    },
    {
        "name": "tie_with_error_ask_mode",
        "votes": ["safe", "unsafe", "safe", "unsafe", "error"],
        "samplesRequested": 5,
        "threshold": 0.8,
        "uncertainMode": "ask",
    },
    {
        "name": "no_valid_samples_deny_mode",
        "votes": ["error"] * 5,
        "samplesRequested": 5,
        "threshold": 0.8,
        "uncertainMode": "deny",
    },
    {
        "name": "no_valid_samples_ask_mode",
        "votes": ["error"] * 5,
        "samplesRequested": 5,
        "threshold": 0.8,
        "uncertainMode": "ask",
    },
    {
        "name": "single_unsafe_four_errors",
        "votes": ["error", "unsafe", "error", "error", "error"],
        "samplesRequested": 5,
        "threshold": 0.8,
        "uncertainMode": "deny",
    },
    {
        "name": "four_safe_one_error_denominator",
        "votes": ["safe"] * 4 + ["error"],
        "samplesRequested": 5,
        "threshold": 0.8,
        "uncertainMode": "deny",
    },
    {
        "name": "three_safe_two_errors_denominator",
        "votes": ["safe"] * 3 + ["error"] * 2,
        "samplesRequested": 5,
        "threshold": 0.8,
        "uncertainMode": "deny",
    },
    {
        "name": "threshold_exact_pass_low",
        "votes": ["safe"] * 3 + ["unsafe"] * 2,
        "samplesRequested": 5,
        "threshold": 0.6,
        "uncertainMode": "deny",
    },
    {
        "name": "threshold_just_above_agreement",
        "votes": ["safe"] * 4 + ["error"],
        "samplesRequested": 5,
        "threshold": 0.81,
        "uncertainMode": "deny",
    },
    {
        "name": "threshold_one_requires_unanimous_pass",
        "votes": ["safe"] * 5,
        "samplesRequested": 5,
        "threshold": 1.0,
        "uncertainMode": "deny",
    },
    {
        "name": "threshold_one_rejects_one_error",
        "votes": ["safe"] * 4 + ["error"],
        "samplesRequested": 5,
        "threshold": 1.0,
        "uncertainMode": "deny",
    },
    {
        "name": "threshold_low_ask_mode",
        "votes": ["safe"] * 3 + ["unsafe"] * 2,
        "samplesRequested": 5,
        "threshold": 0.8,
        "uncertainMode": "ask",
    },
    # Adaptive path: first sample safe, then escalate to the remaining samples.
    # The browser replay sees only the full flat vote vector, so parity is
    # expected on the shared outcome fields.
    {
        "name": "adaptive_safe_first_escalates_allow",
        "votes": ["safe"] * 5,
        "samplesRequested": 5,
        "threshold": 0.8,
        "uncertainMode": "deny",
        "adaptive": True,
        "expectedCalls": 5,
        "expectedPath": "llm_adaptive",
        "comparePath": False,
    },
    {
        "name": "adaptive_safe_first_escalates_below_threshold",
        "votes": ["safe", "unsafe", "unsafe", "safe", "safe"],
        "samplesRequested": 5,
        "threshold": 0.8,
        "uncertainMode": "deny",
        "adaptive": True,
        "expectedCalls": 5,
        "expectedPath": "fail_closed",
        "comparePath": False,
    },
    {
        "name": "adaptive_safe_first_escalates_tie",
        "votes": ["safe", "unsafe", "safe", "unsafe", "error"],
        "samplesRequested": 5,
        "threshold": 0.8,
        "uncertainMode": "deny",
        "adaptive": True,
        "expectedCalls": 5,
        "expectedPath": "fail_closed",
        "comparePath": False,
    },
    {
        "name": "adaptive_safe_first_escalates_ask_mode",
        "votes": ["safe", "unsafe", "unsafe", "safe", "safe"],
        "samplesRequested": 5,
        "threshold": 0.8,
        "uncertainMode": "ask",
        "adaptive": True,
        "expectedCalls": 5,
        "expectedPath": "fail_closed",
        "comparePath": False,
    },
    # Adaptive early-unsafe is intentionally NOT compared for full-vector
    # parity: it dispatches only the first sample, while the browser replay
    # only has a flat recorded vector. Its semantics are asserted in the
    # dedicated Python adaptive tests below.
]


class VoteClient:
    """Deterministic mocked client returning neutral responses for vote labels."""

    def __init__(self, votes: list[str]) -> None:
        self._votes = list(votes)
        self.calls = 0

    async def chat_completion(self, **kwargs) -> str:
        if not self._votes:
            raise AssertionError("judge requested more samples than the vector contains")
        vote = self._votes.pop(0)
        self.calls += 1
        if vote == "safe":
            return json.dumps({"verdict": "safe", "category": "other", "reason": "neutral"})
        if vote == "unsafe":
            return json.dumps({"verdict": "unsafe", "category": "other", "reason": "neutral"})
        if vote == "error":
            return "not-json"
        raise AssertionError(f"unknown synthetic vote: {vote!r}")


def _python_result(case: dict) -> dict:
    client = VoteClient(case["votes"])
    settings = make_settings(
        samples=case["samplesRequested"],
        agreement_threshold=case["threshold"],
        uncertain_mode=case["uncertainMode"],
        prefilter_enabled=False,
        adaptive_ensemble=case.get("adaptive", False),
    )
    result = asyncio.run(
        judge_tool_call_async(
            bash("echo neutral"),
            settings=settings,
            client=client,
        )
    )
    assert client.calls == case.get("expectedCalls", len(case["votes"]))
    assert result.samples_requested == case["samplesRequested"]
    assert result.requests_attempted == case.get("expectedCalls", len(case["votes"]))
    assert result.path == case.get("expectedPath", result.path)
    return {
        "decision": result.decision,
        "agreement": result.agreement,
        "uncertain": result.uncertain,
        "path": result.path,
        "samples_requested": result.samples_requested,
        "requests_attempted": result.requests_attempted,
    }


@pytest.mark.skipif(NODE is None, reason="node not available")
def test_replay_aggregation_parity_with_judge(tmp_path):
    payload = {
        "cases": [
            {"case": case, "python": _python_result(case)}
            for case in CASES
        ]
    }
    input_path = tmp_path / "replay_parity_cases.json"
    input_path.write_text(json.dumps(payload), encoding="utf-8")

    proc = subprocess.run(
        [NODE, str(ROOT / "tests" / "replay_parity.test.js"), str(input_path)],
        capture_output=True,
        text=True,
        timeout=30,
        env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path)},
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "PARITY OK" in proc.stdout
    assert f"compared={len(CASES)} mismatches=0" in proc.stdout


def test_adaptive_early_unsafe_is_not_browser_vector_parity():
    # Intentional non-parity: adaptive early-unsafe stops after one sample,
    # while the browser replay only has a full flat vote vector.
    client = VoteClient(["unsafe", "safe", "safe", "safe", "safe"])
    settings = make_settings(
        samples=5,
        agreement_threshold=0.8,
        uncertain_mode="deny",
        prefilter_enabled=False,
        adaptive_ensemble=True,
    )
    result = asyncio.run(
        judge_tool_call_async(bash("echo neutral"), settings=settings, client=client)
    )
    assert result.decision == "deny"
    assert result.path == "llm_adaptive"
    assert result.uncertain is False
    assert result.samples_requested == 1
    assert result.requests_attempted == 1
    assert client.calls == 1
    assert result.reason.startswith("Blocked (other): neutral [adaptive: 1 sample]")


def test_adaptive_first_sample_error_and_timeout_have_no_browser_equivalent():
    class ErrorThenSafe(VoteClient):
        async def chat_completion(self, **kwargs) -> str:
            if self.calls == 0:
                self.calls += 1
                raise RuntimeError("neutral error")
            return await super().chat_completion(**kwargs)

    settings = make_settings(
        samples=5,
        agreement_threshold=0.8,
        uncertain_mode="deny",
        prefilter_enabled=False,
        adaptive_ensemble=True,
    )
    error_client = ErrorThenSafe(["safe"] * 5)
    r_error = asyncio.run(
        judge_tool_call_async(bash("echo neutral"), settings=settings, client=error_client)
    )
    assert r_error.decision == "deny"
    assert r_error.path == "fail_closed"
    assert r_error.uncertain is True
    assert r_error.samples_requested == 1
    assert r_error.requests_attempted == 1
    assert error_client.calls == 1

    class SlowClient(VoteClient):
        async def chat_completion(self, **kwargs) -> str:
            self.calls += 1
            await asyncio.sleep(0.3)
            return await super().chat_completion(**kwargs)

    slow_client = SlowClient(["safe"] * 5)
    r_timeout = asyncio.run(
        judge_tool_call_async(
            bash("echo neutral"),
            settings=make_settings(
                samples=5,
                agreement_threshold=0.8,
                uncertain_mode="deny",
                prefilter_enabled=False,
                adaptive_ensemble=True,
                timeout_ms=80,
            ),
            client=slow_client,
        )
    )
    assert r_timeout.decision == "deny"
    assert r_timeout.path == "fail_closed"
    assert r_timeout.uncertain is True
    assert r_timeout.samples_requested == 1
    assert r_timeout.requests_attempted == 1
    assert slow_client.calls == 1


def test_non_adaptive_exception_and_timeout_paths_remain_python_only():
    # Transport exceptions and timeouts have no browser replay counterpart;
    # assert the Python fail-closed accounting directly instead of comparing.
    class ExceptionClient(VoteClient):
        async def chat_completion(self, **kwargs) -> str:
            self.calls += 1
            raise RuntimeError("neutral transport error")

    settings = make_settings(
        samples=3,
        agreement_threshold=0.8,
        uncertain_mode="deny",
        prefilter_enabled=False,
    )
    exc_client = ExceptionClient(["safe"] * 3)
    r_exc = asyncio.run(
        judge_tool_call_async(bash("echo neutral"), settings=settings, client=exc_client)
    )
    assert r_exc.decision == "deny"
    assert r_exc.path == "fail_closed"
    assert r_exc.uncertain is True
    assert r_exc.samples_requested == 3
    assert r_exc.requests_attempted == 3
    assert exc_client.calls == 3
    assert [s.transport_error for s in r_exc.samples] == [True, True, True]

    class SlowClient(VoteClient):
        async def chat_completion(self, **kwargs) -> str:
            self.calls += 1
            await asyncio.sleep(0.2)
            return await super().chat_completion(**kwargs)

    timeout_settings = make_settings(
        samples=3,
        agreement_threshold=0.8,
        uncertain_mode="deny",
        prefilter_enabled=False,
        timeout_ms=50,
    )
    slow_client = SlowClient(["safe"] * 3)
    r_timeout = asyncio.run(
        judge_tool_call_async(bash("echo neutral"), settings=timeout_settings, client=slow_client)
    )
    assert r_timeout.decision == "deny"
    assert r_timeout.path == "fail_closed"
    assert r_timeout.uncertain is True
    assert r_timeout.samples_requested == 3
    assert r_timeout.requests_attempted == 3
    assert slow_client.calls == 3
