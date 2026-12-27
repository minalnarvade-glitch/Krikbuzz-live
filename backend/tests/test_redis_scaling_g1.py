"""G1: Tests for optional Redis Pub/Sub two-instance WebSocket scaling & fault tolerance."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from services.redis_pubsub import RedisWebSocketBridge
from services.ws_manager import MatchWebSocketManager


class _FakePubSubBus:
    """In-memory async pub/sub broker simulating Redis across 2 FastAPI instances."""

    def __init__(self) -> None:
        self.queues: list[asyncio.Queue] = []
        self.fail_publish = False

    def create_client(self):
        return _FakeRedisClient(self)


class _FakePubSub:
    def __init__(self, bus: _FakePubSubBus) -> None:
        self._bus = bus
        self._q: asyncio.Queue = asyncio.Queue()
        self._subscribed = False

    async def subscribe(self, channel: str) -> None:
        self._subscribed = True
        self._bus.queues.append(self._q)

    async def get_message(self, ignore_subscribe_messages: bool = True, timeout: float = 0.2):
        try:
            data = await asyncio.wait_for(self._q.get(), timeout=timeout)
            return {"type": "message", "data": data}
        except asyncio.TimeoutError:
            return None

    async def unsubscribe(self, channel: str) -> None:
        if self._q in self._bus.queues:
            self._bus.queues.remove(self._q)

    async def close(self) -> None:
        await self.unsubscribe("")


class _FakeRedisClient:
    def __init__(self, bus: _FakePubSubBus) -> None:
        self._bus = bus

    def pubsub(self) -> _FakePubSub:
        return _FakePubSub(self._bus)

    async def publish(self, channel: str, payload: str) -> int:
        if self._bus.fail_publish:
            raise ConnectionError("Redis disconnected")
        for q in list(self._bus.queues):
            await q.put(payload)
        return len(self._bus.queues)

    async def close(self) -> None:
        pass


class _CaptureSocket:
    def __init__(self) -> None:
        self.events: list[dict] = []

    async def send_text(self, raw: str) -> None:
        self.events.append(json.loads(raw))

    async def close(self, code: int = 1000, reason: str = "") -> None:
        pass


async def test_two_instance_redis_pubsub_delivery_no_echo_and_disconnect_safety():
    bus = _FakePubSubBus()
    mgr_a = MatchWebSocketManager()
    mgr_b = MatchWebSocketManager()

    bridge_a = RedisWebSocketBridge(instance_id="inst-A", client_factory=bus.create_client)
    bridge_b = RedisWebSocketBridge(instance_id="inst-B", client_factory=bus.create_client)

    assert await bridge_a.start(mgr_a._dispatch_from_redis) is True
    assert await bridge_b.start(mgr_b._dispatch_from_redis) is True
    mgr_a.attach_redis_bridge(bridge_a)
    mgr_b.attach_redis_bridge(bridge_b)

    ws_a = _CaptureSocket()
    ws_b = _CaptureSocket()
    sub_a = mgr_a.subscribe(42, ws_a, since=0)
    sub_b = mgr_b.subscribe(42, ws_b, since=0)

    # Instance A publishes ball seq 1 -> BOTH A (local, once) and B (via Redis, once) receive it
    await mgr_a.broadcast_match(42, {"type": "ball", "seq": 1, "runs": 4})
    await asyncio.sleep(0.08)

    # Also test string room broadcast (real match chat)
    ws_ra = _CaptureSocket()
    ws_rb = _CaptureSocket()
    sub_ra = mgr_a.subscribe_room("real:cricketdata:ext-1", ws_ra)
    sub_rb = mgr_b.subscribe_room("real:cricketdata:ext-1", ws_rb)
    await mgr_a.broadcast_room("real:cricketdata:ext-1", {"type": "chat_message", "text": "Hello!"})
    await asyncio.sleep(0.08)

    # Drain both queues
    for sub in (sub_a, sub_b, sub_ra, sub_rb):
        while not sub.queue.empty():
            await sub.send_event(sub.queue.get_nowait())

    assert [e["seq"] for e in ws_a.events] == [1]  # NO echo duplication
    assert [e["seq"] for e in ws_b.events] == [1]  # Received via Redis pub/sub
    assert ws_ra.events == [{"type": "chat_message", "text": "Hello!"}]
    assert ws_rb.events == [{"type": "chat_message", "text": "Hello!"}]

    # Simulate Redis outage -> local WS delivery on A STILL works without raising!
    bus.fail_publish = True
    await mgr_a.broadcast_match(42, {"type": "ball", "seq": 2, "runs": 6})
    while not sub_a.queue.empty():
        await sub_a.send_event(sub_a.queue.get_nowait())
    assert [e["seq"] for e in ws_a.events] == [1, 2]
    assert bridge_a.last_error == "ConnectionError"

    await bridge_a.stop()
    await bridge_b.stop()
    mgr_a.attach_redis_bridge(None)
    mgr_b.attach_redis_bridge(None)


async def test_redis_bridge_disabled_when_url_unset_and_graceful_on_bad_start():
    bridge = RedisWebSocketBridge(redis_url="")
    assert await bridge.start(lambda *_: asyncio.sleep(0)) is False
    assert bridge.enabled is False

    def _boom():
        raise RuntimeError("Redis unreachable")

    bad_bridge = RedisWebSocketBridge(client_factory=_boom)
    assert await bad_bridge.start(lambda *_: asyncio.sleep(0)) is False
    assert bad_bridge.enabled is False
    assert bad_bridge.last_error == "RuntimeError"
