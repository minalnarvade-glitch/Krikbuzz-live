"""Optional, additive Redis Pub/Sub scaling layer for WebSocket fan-out (G1).

Design guarantees:
- Completely optional: when `REDIS_URL` is unset (or `redis` package is absent),
  single-instance in-memory WebSocket delivery works identically with zero changes.
- Multi-instance safe: publishes `{origin, kind, target, data}` on `krikbuzz:ws:events`
  so peer FastAPI instances deliver match/room events to their locally connected clients
  while ignoring their own echoes (`origin == instance_id`).
- Fault-tolerant: Redis publish/subscribe disconnects log a sanitized warning and
  never interrupt local WebSocket delivery, persistence, replay, or scoring.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import uuid
from typing import Any, Awaitable, Callable, Optional

logger = logging.getLogger("krikbuzz.redis_ws")

DEFAULT_CHANNEL = "krikbuzz:ws:events"

LocalDispatch = Callable[[str, Any, dict[str, Any]], Awaitable[None]]


class RedisWebSocketBridge:
    """Optional Redis Pub/Sub relay connecting multiple FastAPI WebSocket managers."""

    def __init__(
        self,
        *,
        redis_url: Optional[str] = None,
        channel: str = DEFAULT_CHANNEL,
        instance_id: Optional[str] = None,
        client_factory: Optional[Callable[[], Any]] = None,
    ) -> None:
        self.redis_url = (redis_url if redis_url is not None else os.getenv("REDIS_URL", "")).strip()
        self.channel = channel
        self.instance_id = instance_id or uuid.uuid4().hex
        self._client_factory = client_factory
        self._client: Any = None
        self._pubsub: Any = None
        self._listen_task: Optional[asyncio.Task] = None
        self._dispatch: Optional[LocalDispatch] = None
        self._running = False
        self.enabled = False
        self.last_error: Optional[str] = None

    async def start(self, dispatch: LocalDispatch) -> bool:
        """Start optional pub/sub listener. Returns False cleanly when disabled or unavailable."""
        if not self.redis_url and self._client_factory is None:
            self.enabled = False
            return False
        if self._running:
            return self.enabled

        self._dispatch = dispatch
        try:
            if self._client_factory is not None:
                self._client = self._client_factory()
            else:
                import redis.asyncio as aioredis  # type: ignore[import-not-found]

                self._client = aioredis.from_url(self.redis_url, decode_responses=True)

            self._pubsub = self._client.pubsub()
            await self._pubsub.subscribe(self.channel)
            self._running = True
            self.enabled = True
            self.last_error = None
            self._listen_task = asyncio.create_task(self._listen_loop())
            logger.info("Redis WS bridge enabled instance=%s channel=%s", self.instance_id[:8], self.channel)
            return True
        except Exception as exc:
            self.last_error = type(exc).__name__
            self.enabled = False
            self._running = False
            logger.warning("Redis WS bridge unavailable (%s); continuing in single-instance mode", type(exc).__name__)
            await self._close_handles()
            return False

    async def publish(self, kind: str, target: int | str, data: dict[str, Any]) -> bool:
        """Publish an event for peer instances. Never raises on Redis outage."""
        if not self.enabled or self._client is None:
            return False
        envelope = json.dumps(
            {
                "origin": self.instance_id,
                "kind": kind,
                "target": target,
                "data": data,
            }
        )
        try:
            await self._client.publish(self.channel, envelope)
            return True
        except Exception as exc:
            self.last_error = type(exc).__name__
            logger.warning("Redis publish failed (%s); local WS delivery unaffected", type(exc).__name__)
            return False

    async def _listen_loop(self) -> None:
        while self._running and self._pubsub is not None:
            try:
                message = await self._pubsub.get_message(ignore_subscribe_messages=True, timeout=0.2)
                if not message or message.get("type") != "message":
                    await asyncio.sleep(0.01)
                    continue
                raw = message.get("data")
                if not isinstance(raw, str):
                    continue
                payload = json.loads(raw)
                if not isinstance(payload, dict):
                    continue
                # Never echo our own published events back into local subscribers
                if payload.get("origin") == self.instance_id:
                    continue
                kind = payload.get("kind")
                target = payload.get("target")
                data = payload.get("data")
                if self._dispatch and kind in ("match", "room") and isinstance(data, dict):
                    await self._dispatch(str(kind), target, data)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self.last_error = type(exc).__name__
                logger.warning("Redis listener error (%s); retrying shortly", type(exc).__name__)
                await asyncio.sleep(0.1)

    async def _close_handles(self) -> None:
        if self._pubsub is not None:
            try:
                await self._pubsub.unsubscribe(self.channel)
            except Exception:
                pass
            try:
                await self._pubsub.close()
            except Exception:
                pass
            self._pubsub = None
        if self._client is not None:
            try:
                await self._client.close()
            except Exception:
                pass
            self._client = None

    async def stop(self) -> None:
        self._running = False
        self.enabled = False
        if self._listen_task is not None:
            self._listen_task.cancel()
            try:
                await self._listen_task
            except (asyncio.CancelledError, Exception):
                pass
            self._listen_task = None
        await self._close_handles()
