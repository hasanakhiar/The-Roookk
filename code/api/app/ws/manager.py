import asyncio
from collections import defaultdict
from typing import Any
from uuid import UUID

from fastapi import WebSocket


class MatchConnectionManager:
    def __init__(self) -> None:
        self._rooms: dict[UUID, set[WebSocket]] = defaultdict(set)
        self._locks: dict[UUID, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def connect(self, match_id: UUID, ws: WebSocket) -> None:
        await ws.accept()
        self._rooms[match_id].add(ws)

    def disconnect(self, match_id: UUID, ws: WebSocket) -> None:
        room = self._rooms.get(match_id)
        if not room:
            return
        room.discard(ws)
        if not room:
            self._rooms.pop(match_id, None)

    def lock_for(self, match_id: UUID) -> asyncio.Lock:
        return self._locks[match_id]

    async def broadcast(self, match_id: UUID, message: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in list(self._rooms.get(match_id, ())):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(match_id, ws)


manager = MatchConnectionManager()
