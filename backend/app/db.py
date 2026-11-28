"""Minimal async Supabase REST client built on httpx.

The demo uses the Supabase *public* schema through PostgREST. Keeping this
client small avoids a heavy ORM dependency while still giving us typed helpers,
clear errors and consistent `Prefer` headers.
"""

from __future__ import annotations

import logging
from typing import Any, Iterable, Sequence

import httpx

logger = logging.getLogger(__name__)

FilterTuple = tuple[str, str]


class SupabaseError(RuntimeError):
    def __init__(self, status_code: int, message: str, *, table: str | None = None):
        self.status_code = status_code
        self.table = table
        self.message = message
        super().__init__(f"Supabase {status_code} on {table or 'request'}: {message}")


class SupabaseRest:
    def __init__(self, url: str, service_role_key: str, *, timeout: float = 25.0):
        if not url or not service_role_key:
            raise ValueError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required")
        self._client = httpx.AsyncClient(
            base_url=f"{url.rstrip('/')}/rest/v1",
            timeout=timeout,
            headers={
                "apikey": service_role_key,
                "Authorization": f"Bearer {service_role_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )

    async def close(self) -> None:
        await self._client.aclose()

    @staticmethod
    def _filter_params(filters: Iterable[FilterTuple] | dict[str, Any] | None) -> list[tuple[str, str]]:
        if not filters:
            return []
        if isinstance(filters, dict):
            return [(key, value if isinstance(value, str) else f"eq.{value}") for key, value in filters.items()]
        return list(filters)

    async def select(
        self,
        table: str,
        *,
        columns: str = "*",
        filters: Iterable[FilterTuple] | dict[str, Any] | None = None,
        order: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> list[dict[str, Any]]:
        params: list[tuple[str, str]] = [("select", columns)]
        params.extend(self._filter_params(filters))
        if order:
            params.append(("order", order))
        if limit is not None:
            params.append(("limit", str(limit)))
        if offset is not None:
            params.append(("offset", str(offset)))
        response = await self._client.get(f"/{table}", params=params)
        return self._json(response, table=table)

    async def first(
        self,
        table: str,
        *,
        columns: str = "*",
        filters: Iterable[FilterTuple] | dict[str, Any] | None = None,
        order: str | None = None,
    ) -> dict[str, Any] | None:
        rows = await self.select(table, columns=columns, filters=filters, order=order, limit=1)
        return rows[0] if rows else None

    async def insert(self, table: str, payload: dict[str, Any] | Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
        response = await self._client.post(
            f"/{table}",
            json=payload,
            headers={"Prefer": "return=representation"},
        )
        return self._json(response, table=table)

    async def upsert(
        self,
        table: str,
        payload: dict[str, Any] | Sequence[dict[str, Any]],
        *,
        on_conflict: str,
    ) -> list[dict[str, Any]]:
        response = await self._client.post(
            f"/{table}",
            params={"on_conflict": on_conflict},
            json=payload,
            headers={"Prefer": "resolution=merge-duplicates,return=representation"},
        )
        return self._json(response, table=table)

    async def update(
        self,
        table: str,
        payload: dict[str, Any],
        *,
        filters: Iterable[FilterTuple] | dict[str, Any],
    ) -> list[dict[str, Any]]:
        response = await self._client.patch(
            f"/{table}",
            params=self._filter_params(filters),
            json=payload,
            headers={"Prefer": "return=representation"},
        )
        return self._json(response, table=table)

    async def delete(
        self,
        table: str,
        *,
        filters: Iterable[FilterTuple] | dict[str, Any],
    ) -> list[dict[str, Any]]:
        response = await self._client.delete(
            f"/{table}",
            params=self._filter_params(filters),
            headers={"Prefer": "return=representation"},
        )
        return self._json(response, table=table)

    async def rpc(self, function: str, payload: dict[str, Any]) -> Any:
        response = await self._client.post(f"/rpc/{function}", json=payload)
        if response.status_code >= 400:
            raise SupabaseError(response.status_code, response.text[:600], table=f"rpc:{function}")
        if not response.content:
            return None
        return response.json()

    @staticmethod
    def _json(response: httpx.Response, *, table: str) -> Any:
        if response.status_code >= 400:
            raise SupabaseError(response.status_code, response.text[:800], table=table)
        if not response.content:
            return []
        try:
            return response.json()
        except ValueError as exc:  # pragma: no cover - defensive
            raise SupabaseError(response.status_code, f"Invalid JSON: {exc}", table=table) from exc
