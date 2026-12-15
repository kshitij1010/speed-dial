"""Fireworks OpenAI-compatible chat client (async, mockable)."""

from __future__ import annotations

from typing import Any, Protocol

from openai import AsyncOpenAI


class ChatClient(Protocol):
    async def chat_completion(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        temperature: float,
        max_tokens: int,
    ) -> str:
        """Return assistant message content."""


class FireworksChatClient:
    """Thin wrapper around AsyncOpenAI pointed at Fireworks."""

    def __init__(self, *, api_key: str, base_url: str) -> None:
        self._client = AsyncOpenAI(api_key=api_key, base_url=base_url)

    async def chat_completion(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        temperature: float,
        max_tokens: int,
    ) -> str:
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        # Prefer JSON object mode when the endpoint supports it.
        try:
            response = await self._client.chat.completions.create(
                **kwargs,
                response_format={"type": "json_object"},
            )
        except Exception:
            response = await self._client.chat.completions.create(**kwargs)

        choice = response.choices[0].message.content
        return choice or ""

    async def aclose(self) -> None:
        await self._client.close()


def make_fireworks_client(*, api_key: str, base_url: str) -> FireworksChatClient:
    return FireworksChatClient(api_key=api_key, base_url=base_url)
