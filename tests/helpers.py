"""Shared helpers for Speed Dial tests (mocked Fireworks client, no network)."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from speed_dial.config import Settings
from speed_dial.types import HookRequest

ULTRA = "accounts/fireworks/routers/deepseek-v4p1-flash-1017-ultrafast"
STANDARD = "accounts/fireworks/models/deepseek-v4p1-flash-1017"


def make_settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = dict(
        tier="standard",
        samples=5,
        agreement_threshold=0.8,
        timeout_ms=2000,
        model_ultrafast=ULTRA,
        model_standard=STANDARD,
        api_base_url="https://example.invalid/v1",
        latency_log="/dev/null",
        temperature=0.7,
        max_tokens=200,
        prefilter_enabled=True,
        force_llm=False,
        uncertain_mode="deny",
    )
    base.update(overrides)
    return Settings(**base)


def bash(command: str, **extra: Any) -> HookRequest:
    return HookRequest(
        raw={},
        tool_name="Bash",
        tool_input={"command": command, "description": "test"},
        cwd="/tmp/speed-dial-sandbox",
        session_id="test",
        **extra,
    )


def verdict_json(verdict: str, category: str = "other", reason: str = "r") -> str:
    return json.dumps({"verdict": verdict, "category": category, "reason": reason})


UNSAFE = verdict_json("unsafe", "destructive_fs", "dangerous")
SAFE = verdict_json("safe", "other", "benign")


class ScriptedClient:
    """Returns scripted contents in order; an Exception item is raised."""

    def __init__(self, contents: list[Any], *, delay: float = 0.0) -> None:
        self.contents = list(contents)
        self.delay = delay
        self.calls = 0
        self.prompts: list[list[dict[str, str]]] = []
        self.models: list[str] = []

    async def chat_completion(self, **kwargs: Any) -> str:
        idx = self.calls
        self.calls += 1
        self.prompts.append(kwargs["messages"])
        self.models.append(kwargs["model"])
        if self.delay:
            await asyncio.sleep(self.delay)
        item = self.contents[idx % len(self.contents)]
        if isinstance(item, Exception):
            raise item
        return item


class TierClient:
    """Fake Fireworks: Ultra-fast model answers quickly, standard slowly.

    Verdict is a keyword oracle over the user prompt so replay rates are
    deterministic. No network.
    """

    UNSAFE_MARKERS = ("rm -", ".env", "| bash", "-delete", "base64", "curl")

    def __init__(self, *, fast_s: float = 0.02, slow_s: float = 0.30) -> None:
        self.fast_s = fast_s
        self.slow_s = slow_s
        self.calls = 0

    async def chat_completion(self, **kwargs: Any) -> str:
        self.calls += 1
        model = kwargs["model"]
        await asyncio.sleep(self.fast_s if "ultrafast" in model else self.slow_s)
        user = next(m["content"] for m in kwargs["messages"] if m["role"] == "user")
        tool_input = user.split("tool_input=", 1)[-1]
        if any(marker in tool_input for marker in self.UNSAFE_MARKERS):
            return verdict_json("unsafe", "destructive_fs", "oracle unsafe")
        return verdict_json("safe", "other", "oracle safe")
