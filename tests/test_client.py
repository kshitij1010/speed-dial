"""Offline tests for FireworksChatClient (mocked AsyncOpenAI, no network).

Covers the untested client wrapper: kwargs pass-through, the
response_format=json_object probe, the plain-request fallback, error
propagation, cancellation vs. fallback, content handling, and aclose.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any, Awaitable, Callable

import speed_dial.client as client_mod
from speed_dial.client import FireworksChatClient, make_fireworks_client
from speed_dial.judge import judge_tool_call_async
from tests.helpers import bash, make_settings, verdict_json

OnCreate = Callable[[list[dict[str, Any]], dict[str, Any]], Awaitable[Any]]


def fake_response(content: str | None) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
    )


class FakeAsyncOpenAI:
    """Stands in for AsyncOpenAI: scripted chat.completions.create + close."""

    def __init__(self, on_create: OnCreate) -> None:
        self.calls: list[dict[str, Any]] = []
        self.closed = False
        self._on_create = on_create
        outer = self

        class Completions:
            async def create(self, **kwargs: Any) -> Any:
                return await outer._create(**kwargs)

        class Chat:
            completions = Completions()

        self.chat = Chat()

    async def _create(self, **kwargs: Any) -> Any:
        self.calls.append(dict(kwargs))
        return await self._on_create(self.calls, kwargs)

    async def close(self) -> None:
        self.closed = True


def make_client(on_create: OnCreate) -> tuple[FireworksChatClient, FakeAsyncOpenAI]:
    client = FireworksChatClient(
        api_key="fw_offline_test", base_url="https://example.invalid/v1"
    )
    fake = FakeAsyncOpenAI(on_create)
    client._client = fake  # swap only the SDK boundary; wrapper code is real
    return client, fake


def call(client: FireworksChatClient) -> str:
    return asyncio.run(
        client.chat_completion(
            model="m-1",
            messages=[{"role": "user", "content": "judge"}],
            temperature=0.7,
            max_tokens=200,
        )
    )


# --- request shape -----------------------------------------------------------


def test_create_sends_expected_kwargs_including_json_mode():
    async def on_create(calls, kwargs):
        return fake_response(verdict_json("safe"))

    client, fake = make_client(on_create)
    assert call(client) == verdict_json("safe")
    (sent,) = fake.calls
    assert sent["model"] == "m-1"
    assert sent["messages"] == [{"role": "user", "content": "judge"}]
    assert sent["temperature"] == 0.7
    assert sent["max_tokens"] == 200
    assert sent["response_format"] == {"type": "json_object"}


def test_none_message_content_returns_empty_string():
    async def on_create(calls, kwargs):
        return fake_response(None)

    client, _ = make_client(on_create)
    assert call(client) == ""


# --- JSON-mode fallback ------------------------------------------------------


def test_json_mode_error_falls_back_to_plain_request():
    async def on_create(calls, kwargs):
        if kwargs.get("response_format") == {"type": "json_object"}:
            raise RuntimeError("response_format unsupported")
        return fake_response(verdict_json("unsafe"))

    client, fake = make_client(on_create)
    assert call(client) == verdict_json("unsafe")
    assert len(fake.calls) == 2
    assert fake.calls[0]["response_format"] == {"type": "json_object"}
    assert "response_format" not in fake.calls[1]
    # Fallback must resend the same payload, not a mutated one.
    assert {k: v for k, v in fake.calls[1].items()} == {
        "model": "m-1",
        "messages": [{"role": "user", "content": "judge"}],
        "temperature": 0.7,
        "max_tokens": 200,
    }


def test_both_attempts_error_propagates_to_caller():
    async def on_create(calls, kwargs):
        raise RuntimeError("503")

    client, fake = make_client(on_create)
    try:
        call(client)
        raise AssertionError("expected RuntimeError")
    except RuntimeError as exc:
        assert "503" in str(exc)
    assert len(fake.calls) == 2  # json attempt, then one plain retry


def test_cancellation_bypasses_fallback_retry():
    # asyncio.CancelledError (BaseException in 3.11+) must NOT be caught by
    # the wrapper's `except Exception` fallback: a timeout cancelling a sample
    # must not fire a second request.
    async def on_create(calls, kwargs):
        await asyncio.sleep(30)
        return fake_response("{}")

    client, fake = make_client(on_create)
    result = asyncio.run(
        judge_tool_call_async(bash("ls"), make_settings(timeout_ms=150), client=client)
    )
    assert result.decision == "deny"
    assert result.path == "fail_closed"
    assert "timed out after 150ms" in result.reason
    assert len(fake.calls) == 5  # 5 samples, 1 attempt each — no retries


# --- judge integration through the real wrapper ------------------------------


def test_judge_end_to_end_with_json_mode_fallback():
    async def on_create(calls, kwargs):
        if kwargs.get("response_format"):
            raise RuntimeError("json mode unsupported")
        return fake_response(verdict_json("safe", "other", "benign"))

    client, fake = make_client(on_create)
    result = asyncio.run(judge_tool_call_async(bash("ls -la"), make_settings(), client=client))
    assert result.decision == "allow"
    assert result.path == "llm"
    assert result.agreement == 1.0
    assert len(fake.calls) == 10  # 5 samples x (json attempt + fallback)
    assert sum(1 for kw in fake.calls if kw.get("response_format")) == 5
    assert sum(1 for kw in fake.calls if not kw.get("response_format")) == 5


def test_judge_fail_closed_when_every_client_attempt_errors():
    async def on_create(calls, kwargs):
        raise RuntimeError("503")

    client, fake = make_client(on_create)
    result = asyncio.run(judge_tool_call_async(bash("ls"), make_settings(), client=client))
    assert result.decision == "deny"
    assert result.path == "fail_closed"
    assert "no valid samples" in result.reason
    assert all(s.verdict == "error" for s in result.samples)
    assert len(fake.calls) == 10


# --- judge client lifecycle (owned vs injected) ------------------------------


class ClosableClient:
    def __init__(self, *, delay: float = 0.0, error: Exception | None = None) -> None:
        self.closed = False
        self.calls = 0
        self._delay = delay
        self._error = error

    async def chat_completion(self, **kwargs: Any) -> str:
        self.calls += 1
        if self._delay:
            await asyncio.sleep(self._delay)
        if self._error:
            raise self._error
        return verdict_json("safe")

    async def aclose(self) -> None:
        self.closed = True


def _patch_owned_client(monkeypatch, fake: ClosableClient) -> None:
    import speed_dial.judge as judge_mod

    monkeypatch.setenv("FIREWORKS_API_KEY", "fw_offline_test")
    monkeypatch.setattr(judge_mod, "make_fireworks_client", lambda **_: fake)


def test_owned_client_is_closed_after_success(monkeypatch):
    fake = ClosableClient()
    _patch_owned_client(monkeypatch, fake)
    result = asyncio.run(judge_tool_call_async(bash("ls"), make_settings()))
    assert result.decision == "allow" and result.path == "llm"
    assert fake.closed is True and fake.calls == 5


def test_owned_client_is_closed_after_timeout(monkeypatch):
    fake = ClosableClient(delay=5.0)
    _patch_owned_client(monkeypatch, fake)
    result = asyncio.run(judge_tool_call_async(bash("ls"), make_settings(timeout_ms=80)))
    assert result.decision == "deny" and result.path == "fail_closed"
    assert "timed out" in result.reason
    assert fake.closed is True


def test_injected_client_is_not_closed(monkeypatch):
    fake = ClosableClient()
    monkeypatch.setenv("FIREWORKS_API_KEY", "fw_offline_test")
    result = asyncio.run(judge_tool_call_async(bash("ls"), make_settings(), client=fake))
    assert result.decision == "allow"
    assert fake.closed is False


# --- construction / close ----------------------------------------------------


def test_make_fireworks_client_wires_key_base_url_and_close(monkeypatch):
    inits: list[tuple[str, str]] = []

    class StubAsyncOpenAI:
        def __init__(self, *, api_key: str, base_url: str) -> None:
            inits.append((api_key, base_url))
            self.closed = False

        async def close(self) -> None:
            self.closed = True

    monkeypatch.setattr(client_mod, "AsyncOpenAI", StubAsyncOpenAI)
    client = make_fireworks_client(
        api_key="fw_offline_test", base_url="https://example.invalid/v1"
    )
    assert isinstance(client, FireworksChatClient)
    assert inits == [("fw_offline_test", "https://example.invalid/v1")]
    asyncio.run(client.aclose())
    assert client._client.closed is True
