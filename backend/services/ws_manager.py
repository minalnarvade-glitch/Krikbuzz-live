"""Per-match WebSocket fan-out manager with bounded queues and monotonic seq dedup."""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from typing import Any, Dict, Set

from fastapi import WebSocket

logger = logging.getLogger("krikbuzz.ws")

DEFAULT_CLIENT_QUEUE_SIZE = 256


@dataclass(eq=False)
class ClientSubscription:
    """Tracks one active WebSocket subscriber and its monotonic ball delivery cursor."""

    websocket: WebSocket
    match_id: int
    last_sent_seq: int = 0
    queue: asyncio.Queue = field(
        default_factory=lambda: asyncio.Queue(maxsize=DEFAULT_CLIENT_QUEUE_SIZE)
    )
    overflowed: bool = False
    _send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def send_event(self, data: Dict[str, Any]) -> bool:
        """
        Send an event to this client.
        For `type == "ball"`, enforces integer `seq > last_sent_seq` to guarantee
        strict ascending order and zero duplicates.
        """
        if data.get("type") == "ball":
            raw_seq = data.get("seq")
            if not isinstance(raw_seq, int) or isinstance(raw_seq, bool):
                logger.warning("Skipping ball payload without integer seq: %r", raw_seq)
                return False
            if raw_seq <= self.last_sent_seq:
                return False
            async with self._send_lock:
                if raw_seq <= self.last_sent_seq:
                    return False
                await self.websocket.send_text(json.dumps(data))
                self.last_sent_seq = raw_seq
                return True

        async with self._send_lock:
            await self.websocket.send_text(json.dumps(data))
            return True


class MatchWebSocketManager:
    """In-memory per-match fan-out coordinator backed by PostgreSQL as source of truth."""

    def __init__(self, max_queue_size: int = DEFAULT_CLIENT_QUEUE_SIZE):
        self.max_queue_size = max_queue_size
        self._subscriptions: Dict[int, Set[ClientSubscription]] = {}
        # Separate string-keyed rooms for external provider matches (never collides with demo int IDs)
        self._rooms: Dict[str, Set[ClientSubscription]] = {}
        self._redis_bridge: Any = None

    def attach_redis_bridge(self, bridge: Any) -> None:
        """Attach an optional RedisWebSocketBridge (None restores pure single-instance mode)."""
        self._redis_bridge = bridge

    async def _dispatch_from_redis(self, kind: str, target: Any, data: Dict[str, Any]) -> None:
        if kind == "match" and isinstance(target, int):
            await self.broadcast_local_match(target, data)
        elif kind == "room" and isinstance(target, str):
            await self.broadcast_local_room(target, data)

    def subscribe(self, match_id: int, websocket: WebSocket, since: int = 0) -> ClientSubscription:
        """Register a bounded queue subscription BEFORE running database replay."""
        sub = ClientSubscription(
            websocket=websocket,
            match_id=match_id,
            last_sent_seq=since,
            queue=asyncio.Queue(maxsize=self.max_queue_size),
        )
        self._subscriptions.setdefault(match_id, set()).add(sub)
        return sub

    def unsubscribe(self, match_id: int, sub: ClientSubscription) -> None:
        """Remove subscriber cleanly and release queued references."""
        subs = self._subscriptions.get(match_id)
        if not subs:
            return
        subs.discard(sub)
        if not subs:
            del self._subscriptions[match_id]
        while not sub.queue.empty():
            try:
                sub.queue.get_nowait()
            except asyncio.QueueEmpty:
                break

    async def broadcast_match(self, match_id: int, data: Dict[str, Any]) -> None:
        """Deliver to local subscribers and optionally relay to peer instances via Redis."""
        await self.broadcast_local_match(match_id, data)
        if self._redis_bridge is not None and getattr(self._redis_bridge, "enabled", False):
            await self._redis_bridge.publish("match", match_id, data)

    async def broadcast_local_match(self, match_id: int, data: Dict[str, Any]) -> None:
        """
        Non-blocking fan-out to every local subscriber of `match_id`.
        Overflowing slow clients are evicted with code 1013 so they reconnect and replay.
        """
        subs = self._subscriptions.get(match_id)
        if not subs:
            return

        to_evict: list[ClientSubscription] = []
        for sub in list(subs):
            try:
                sub.queue.put_nowait(data)
            except asyncio.QueueFull:
                logger.warning(
                    "Slow WS client evicted match_id=%s queue=%s last_seq=%s",
                    match_id,
                    self.max_queue_size,
                    sub.last_sent_seq,
                )
                sub.overflowed = True
                to_evict.append(sub)
            except Exception as exc:
                logger.warning("Enqueue failed match_id=%s (%s)", match_id, type(exc).__name__)
                to_evict.append(sub)

        for bad in to_evict:
            self.unsubscribe(match_id, bad)
            try:
                await bad.websocket.close(code=1013, reason="Slow consumer; reconnect with since")
            except Exception:
                pass

    def get_connection_count(self, match_id: int) -> int:
        return len(self._subscriptions.get(match_id, set()))

    def subscribe_room(self, room_key: str, websocket: WebSocket) -> ClientSubscription:
        """Register a bounded queue subscription for a named external-match room."""
        sub = ClientSubscription(
            websocket=websocket,
            match_id=-1,
            last_sent_seq=0,
            queue=asyncio.Queue(maxsize=self.max_queue_size),
        )
        self._rooms.setdefault(room_key, set()).add(sub)
        return sub

    def unsubscribe_room(self, room_key: str, sub: ClientSubscription) -> None:
        subs = self._rooms.get(room_key)
        if not subs:
            return
        subs.discard(sub)
        if not subs:
            del self._rooms[room_key]
        while not sub.queue.empty():
            try:
                sub.queue.get_nowait()
            except asyncio.QueueEmpty:
                break

    async def broadcast_room(self, room_key: str, data: Dict[str, Any]) -> None:
        """Deliver to local room subscribers and optionally relay via Redis."""
        await self.broadcast_local_room(room_key, data)
        if self._redis_bridge is not None and getattr(self._redis_bridge, "enabled", False):
            await self._redis_bridge.publish("room", room_key, data)

    async def broadcast_local_room(self, room_key: str, data: Dict[str, Any]) -> None:
        """Non-blocking fan-out to local subscribers of a named room (e.g. `real:cricketdata:<uuid>`)."""
        subs = self._rooms.get(room_key)
        if not subs:
            return
        to_evict: list[ClientSubscription] = []
        for sub in list(subs):
            try:
                sub.queue.put_nowait(data)
            except asyncio.QueueFull:
                sub.overflowed = True
                to_evict.append(sub)
            except Exception:
                to_evict.append(sub)
        for bad in to_evict:
            self.unsubscribe_room(room_key, bad)
            try:
                await bad.websocket.close(code=1013, reason="Slow consumer; reconnect")
            except Exception:
                pass

    def get_room_connection_count(self, room_key: str) -> int:
        return len(self._rooms.get(room_key, set()))


ws_manager = MatchWebSocketManager()
