"""Hybrid RAG: pgvector when available, cosine/lexical fallbacks otherwise."""

from __future__ import annotations

import logging
import math
import re
import time
from typing import Any

from app.errors import HummyError
from app.runtime import AppContext
from app.services.embeddings import EmbeddingsClient

logger = logging.getLogger(__name__)

_rpc_available: bool | None = None
_TOKEN_RE = re.compile(r"[a-zA-ZÀ-ÿ0-9]{2,}")
_CACHE_TTL_SECONDS = 120
_result_cache: dict[tuple[Any, ...], tuple[float, dict[str, Any]]] = {}
_embedding_cache: dict[str, tuple[float, list[float]]] = {}


def _cosine(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    norm_left = math.sqrt(sum(a * a for a in left))
    norm_right = math.sqrt(sum(b * b for b in right))
    if not norm_left or not norm_right:
        return 0.0
    return dot / (norm_left * norm_right)


def _lexical_score(query: str, content: str) -> float:
    tokens = {token.lower() for token in _TOKEN_RE.findall(query) if len(token) > 2}
    if not tokens:
        return 0.0
    haystack = content.lower()
    hits = sum(1 for token in tokens if token in haystack)
    return hits / len(tokens)


def _mode_matches(metadata: dict[str, Any], mode: str) -> bool:
    if mode == "both":
        return True
    chunk_mode = str(metadata.get("mode", "both"))
    return chunk_mode in (mode, "both")


class RAGService:
    def __init__(self, ctx: AppContext):
        self.ctx = ctx
        self.embeddings = EmbeddingsClient(ctx.settings)

    async def close(self) -> None:
        await self.embeddings.close()

    async def search(
        self,
        query: str,
        *,
        recipe_id: str | None = None,
        step_id: str | None = None,
        mode: str = "both",
        limit: int = 5,
    ) -> dict[str, Any]:
        global _rpc_available
        cache_key = (query.strip().lower(), recipe_id, step_id, mode, limit)
        cached = _result_cache.get(cache_key)
        if cached and time.time() - cached[0] < _CACHE_TTL_SECONDS:
            return {**cached[1], "cached": True}

        rows: list[dict[str, Any]] = []
        engine = "lexical"
        query_embedding: list[float] | None = None

        embed_key = query.strip().lower()
        cached_embedding = _embedding_cache.get(embed_key)
        if cached_embedding and time.time() - cached_embedding[0] < _CACHE_TTL_SECONDS:
            query_embedding = cached_embedding[1]
        else:
            try:
                vectors = await self.embeddings.embed([query])
                query_embedding = vectors[0] if vectors else None
                if query_embedding:
                    _embedding_cache[embed_key] = (time.time(), query_embedding)
                    if len(_embedding_cache) > 64:
                        oldest = min(_embedding_cache, key=lambda key: _embedding_cache[key][0])
                        _embedding_cache.pop(oldest, None)
            except Exception as exc:
                logger.warning("Embedding query failed, using lexical RAG: %s", exc)

        if query_embedding:
            if _rpc_available is not False and self.ctx.settings.rag_use_pgvector_rpc:
                try:
                    result = await self.ctx.db.rpc(
                        "match_embeddings",
                        {
                            "query_embedding": query_embedding,
                            "match_recipe_id": recipe_id,
                            "match_entity_type": None,
                            "match_count": max(limit * 4, 12),
                        },
                    )
                    _rpc_available = True
                    rows = result or []
                    engine = "pgvector"
                except Exception as exc:
                    _rpc_available = False
                    logger.info("pgvector RPC unavailable, using Python cosine: %s", exc)

            if _rpc_available is False or not self.ctx.settings.rag_use_pgvector_rpc:
                filters = [("recipe_id", "eq." + recipe_id)] if recipe_id else None
                candidates = await self.ctx.db.select(
                    "embeddings",
                    columns="id,entity_type,entity_id,content,metadata,embedding,recipe_id",
                    filters=filters,
                    limit=200,
                )
                for row in candidates:
                    embedding = row.get("embedding")
                    if isinstance(embedding, str):
                        embedding = [float(part) for part in embedding.strip("[]").split(",") if part]
                    row["similarity"] = _cosine(query_embedding, embedding or [])
                    rows.append(row)
                rows.sort(key=lambda row: row.get("similarity", 0), reverse=True)
                engine = "python-cosine" if rows else "lexical"

        if not rows:
            filters = [("recipe_id", "eq." + recipe_id)] if recipe_id else None
            candidates = await self.ctx.db.select(
                "embeddings",
                columns="id,entity_type,entity_id,content,metadata,recipe_id",
                filters=filters,
                limit=200,
            )
            for row in candidates:
                row["similarity"] = _lexical_score(query, row.get("content", ""))
                rows.append(row)
            rows.sort(key=lambda row: row.get("similarity", 0), reverse=True)
            engine = "lexical"

        filtered: list[dict[str, Any]] = []
        for row in rows:
            metadata = row.get("metadata") or {}
            if not isinstance(metadata, dict):
                metadata = {}
            if step_id and str(metadata.get("step_id", "")) != step_id and row.get("entity_id") != step_id:
                continue
            if not _mode_matches(metadata, mode):
                continue
            filtered.append(row)

        results = [
            {
                "content": row.get("content"),
                "similarity": round(float(row.get("similarity") or 0), 4),
                "entity_type": row.get("entity_type"),
                "metadata": row.get("metadata") or {},
            }
            for row in filtered[:limit]
        ]
        response = {"ok": True, "engine": engine, "query": query, "results": results}
        _result_cache[cache_key] = (time.time(), response)
        if len(_result_cache) > 64:
            oldest = min(_result_cache, key=lambda key: _result_cache[key][0])
            _result_cache.pop(oldest, None)
        return response

    @staticmethod
    def format_context(results: list[dict[str, Any]]) -> str:
        if not results:
            return "Nessun estratto rilevante trovato nella knowledge base."
        blocks = []
        for index, result in enumerate(results, start=1):
            metadata = result.get("metadata") or {}
            header = metadata.get("recipe_code") or metadata.get("recipe_id") or "KB"
            if metadata.get("position"):
                header += f' · step {metadata["position"]}'
            if metadata.get("machinery"):
                header += f' · {metadata["machinery"]}'
            blocks.append(f"[{index}] ({header}, score {result['similarity']})\n{result['content']}")
        return "\n\n".join(blocks)


async def search_knowledge(
    ctx: AppContext,
    *,
    query: str,
    recipe_id: str | None = None,
    step_id: str | None = None,
    mode: str = "both",
    limit: int = 5,
) -> dict[str, Any]:
    if not query or not query.strip():
        raise HummyError("La query RAG è vuota")
    service = RAGService(ctx)
    try:
        return await service.search(
            query, recipe_id=recipe_id, step_id=step_id, mode=mode, limit=limit
        )
    finally:
        await service.close()
