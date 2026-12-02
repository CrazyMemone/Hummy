"""OpenCode Go client (OpenAI-compatible chat completions)."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)


class LLMError(RuntimeError):
    pass


class LLMClient:
    """Small, dependency-free client for OpenCode Go.

    DeepSeek V4.1 Flash is the default agent model. The Go gateway is
    OpenAI-compatible for chat completions, so the standard tools/tool_calls
    format works unchanged.
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        root = settings.opencode_base_url.rstrip("/")
        if root.endswith("/v1"):
            root = root[: -len("/v1")]
        self._root = root
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(75.0, connect=15.0),
            headers={
                "Authorization": f"Bearer {settings.opencode_api_key}",
                "Content-Type": "application/json",
                "User-Agent": "hummy-sous-chef-demo/1.0",
            },
        )

    @property
    def model(self) -> str:
        return self.settings.opencode_model

    async def close(self) -> None:
        await self._client.aclose()

    async def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        session_id: str | None = None,
        temperature: float | None = None,
        max_tokens: int = 900,
    ) -> dict[str, Any]:
        if not self.settings.opencode_api_key:
            raise LLMError("OPENCODE_API_KEY non configurata")

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": self.settings.agent_temperature if temperature is None else temperature,
            "max_tokens": max_tokens,
        }
        if self.settings.opencode_reasoning_effort:
            payload["reasoning_effort"] = self.settings.opencode_reasoning_effort
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        headers = {}
        if session_id:
            headers["x-opencode-session"] = f"{self.settings.opencode_session_prefix}-{session_id}"

        started = time.perf_counter()
        last_error: Exception | None = None
        for attempt in range(2):
            try:
                response = await self._client.post(
                    f"{self._root}/v1/chat/completions",
                    json=payload,
                    headers=headers,
                )
                if response.status_code in (429, 500, 502, 503, 504) and attempt == 0:
                    await asyncio.sleep(0.8)
                    continue
                if response.status_code >= 400:
                    raise LLMError(f"OpenCode Go {response.status_code}: {response.text[:500]}")
                data = response.json()
                choice = (data.get("choices") or [{}])[0]
                message = choice.get("message") or {}
                normalized = {
                    "role": "assistant",
                    "content": message.get("content"),
                    "tool_calls": message.get("tool_calls") or [],
                }
                return {
                    "message": normalized,
                    "finish_reason": choice.get("finish_reason"),
                    "usage": data.get("usage") or {},
                    "model": data.get("model") or self.model,
                    "latency_ms": int((time.perf_counter() - started) * 1000),
                }
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = exc
                if attempt == 0:
                    await asyncio.sleep(0.6)
                    continue
                break
        raise LLMError(f"OpenCode Go non raggiungibile: {last_error}")
