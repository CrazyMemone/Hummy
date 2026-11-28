"""Embeddings through OpenCode Go (OpenAI embeddings API)."""

from __future__ import annotations

import logging
from typing import Iterable

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)


class EmbeddingsClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        root = settings.opencode_base_url.rstrip("/")
        if root.endswith("/v1"):
            root = root[: -len("/v1")]
        self._root = root
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(45.0, connect=10.0),
            headers={
                "Authorization": f"Bearer {settings.opencode_api_key}",
                "Content-Type": "application/json",
                "User-Agent": "hummy-sous-chef-demo/1.0",
            },
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def embed(self, texts: Iterable[str]) -> list[list[float]]:
        inputs = [text.strip() for text in texts if text and text.strip()]
        if not inputs:
            return []
        if not self.settings.opencode_api_key:
            raise RuntimeError("OPENCODE_API_KEY non configurata")
        response = await self._client.post(
            f"{self._root}/openai/v1/embeddings",
            json={
                "model": self.settings.opencode_embedding_model,
                "input": inputs,
                "encoding_format": "float",
            },
        )
        if response.status_code >= 400:
            raise RuntimeError(f"Embeddings {response.status_code}: {response.text[:400]}")
        data = response.json()
        rows = sorted(data.get("data", []), key=lambda row: row.get("index", 0))
        return [row["embedding"] for row in rows]
