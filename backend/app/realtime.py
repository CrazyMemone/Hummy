"""In-process realtime hub.

The tech-stack document allows either native FastAPI WebSockets or Supabase
Realtime. For the investor demo we use FastAPI WebSockets (option A) because it
gives us full control over agent + timeline events, while Supabase remains the
source of truth. The protocol mirrors the event names in the document.
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ConnectionManager:
    def __init__(self) -> None:
        self._connections: dict[str, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def connect(self, execution_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections[execution_id].add(websocket)
        logger.info("WS connected execution=%s total=%s", execution_id, self.count(execution_id))

    async def disconnect(self, execution_id: str, websocket: WebSocket) -> None:
        async with self._lock:
            self._connections[execution_id].discard(websocket)
            if not self._connections[execution_id]:
                self._connections.pop(execution_id, None)
        logger.info("WS disconnected execution=%s", execution_id)

    def count(self, execution_id: str) -> int:
        return len(self._connections.get(execution_id, ()))

    async def broadcast(self, execution_id: str, event: dict[str, Any]) -> None:
        async with self._lock:
            sockets = list(self._connections.get(execution_id, ()))
        dead: list[WebSocket] = []
        for socket in sockets:
            try:
                await socket.send_json(event)
            except Exception:  # pragma: no cover - connection race
                dead.append(socket)
        if dead:
            async with self._lock:
                for socket in dead:
                    self._connections.get(execution_id, set()).discard(socket)

    async def broadcast_global(self, event: dict[str, Any]) -> None:
        async with self._lock:
            groups = list(self._connections.items())
        for execution_id, _ in groups:
            await self.broadcast(execution_id, event)

    async def close_all(self) -> None:
        async with self._lock:
            groups = list(self._connections.values())
            self._connections.clear()
        for sockets in groups:
            for socket in sockets:
                try:
                    await socket.close()
                except Exception:
                    pass


hub = ConnectionManager()
