from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Dict, Set

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class RealtimeHub:
    """Broadcasts live RetailIQ domain events to WebSocket and SSE subscribers."""

    def __init__(self) -> None:
        self._ws_clients: Set[WebSocket] = set()
        self._sse_queues: Set[asyncio.Queue] = set()
        self._lock = asyncio.Lock()

    async def connect_ws(self, ws: WebSocket) -> None:
        await ws.accept()
        async with self._lock:
            self._ws_clients.add(ws)

    async def disconnect_ws(self, ws: WebSocket) -> None:
        async with self._lock:
            self._ws_clients.discard(ws)

    def subscribe_sse(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=100)
        self._sse_queues.add(q)
        return q

    def unsubscribe_sse(self, q: asyncio.Queue) -> None:
        self._sse_queues.discard(q)

    async def broadcast(self, event_type: str, data: Dict[str, Any], data_environment: str = "demo") -> None:
        message = {
            "type": event_type,
            "data_environment": data_environment,
            "payload": data,
        }
        serialized = json.dumps(message, default=str)

        # Broadcast to WebSockets
        stale_ws: list[WebSocket] = []
        async with self._lock:
            ws_snapshot = list(self._ws_clients)
        for ws in ws_snapshot:
            try:
                await ws.send_text(serialized)
            except Exception:
                stale_ws.append(ws)
        if stale_ws:
            async with self._lock:
                for ws in stale_ws:
                    self._ws_clients.discard(ws)

        # Broadcast to SSE queues
        for q in list(self._sse_queues):
            try:
                q.put_nowait(serialized)
            except asyncio.QueueFull:
                try:
                    q.get_nowait()
                    q.put_nowait(serialized)
                except Exception:
                    pass

    @property
    def active_connections(self) -> int:
        return len(self._ws_clients) + len(self._sse_queues)


realtime_hub = RealtimeHub()
