"""Phase 3 Automated Tests — Zero-Gap WebSocket Broadcasting & Missed-Ball Replay."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
import pytest_asyncio
from fastapi import WebSocketDisconnect
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ["SECRET_KEY"] = "test-only-krikbuzz-phase3-secret-at-least-32-chars-long!"
os.environ["ENVIRONMENT"] = "development"
os.environ["DEMO_SIMULATOR_ENABLED"] = "false"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["ASYNC_DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"

from api import ws as ws_module
from api.ws import _serve_match_stream
from db.models import Base, Match, MatchProgress
from services.scorecard import get_balls_since
from services.scoring_engine import BallInput, record_ball_event
from services.simulator import ensure_demo_match
from services.ws_manager import MatchWebSocketManager, ws_manager


class _AsyncSessionShim:
    def __init__(self, sync_session):
        self._s = sync_session

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        self._s.close()

    async def execute(self, statement, *args, **kwargs):
        return self._s.execute(statement, *args, **kwargs)

    def add(self, instance):
        self._s.add(instance)

    async def flush(self):
        self._s.flush()

    async def commit(self):
        self._s.commit()

    async def rollback(self):
        self._s.rollback()

    async def refresh(self, instance):
        self._s.refresh(instance)


class _FakeWebSocket:
    def __init__(self):
        self.sent: list[str] = []
        self.closed_code: int | None = None
        self.closed_reason: str | None = None
        self._incoming: asyncio.Queue[str | None] = asyncio.Queue()

    async def accept(self):
        pass

    async def send_text(self, text: str):
        self.sent.append(text)

    async def receive_text(self) -> str:
        item = await self._incoming.get()
        if item is None:
            raise WebSocketDisconnect(code=1000)
        return item

    async def close(self, code: int = 1000, reason: str = ""):
        self.closed_code = code
        self.closed_reason = reason

    def parsed_json(self) -> list[dict]:
        return [json.loads(x) for x in self.sent if x != "pong"]

    def ball_events(self) -> list[dict]:
        return [m for m in self.parsed_json() if m.get("type") == "ball"]

    def disconnect(self):
        self._incoming.put_nowait(None)

    def send_ping(self):
        self._incoming.put_nowait("ping")


@pytest_asyncio.fixture
async def ws_env(monkeypatch):
    ws_manager._subscriptions.clear()
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def sf():
        return _AsyncSessionShim(SessionLocal())

    monkeypatch.setattr(ws_module, "get_session_factory", lambda: sf)

    async with sf() as db:
        demo = await ensure_demo_match(db, overs=5)
        # Create second independent match for isolation check
        match_b = Match(
            team_a_id=demo.team_a_id,
            team_b_id=demo.team_b_id,
            overs=5,
            match_type="T20",
            status=demo.status,
            match_state=demo.match_state,
            batting_first_id=demo.team_a_id,
            current_inning=1,
        )
        db.add(match_b)
        await db.flush()
        db.add(MatchProgress(match_id=match_b.id, current_over=0, current_ball=0))
        await db.commit()
        ids = {"demo_id": demo.id, "other_id": match_b.id}

    yield sf, ids

    ws_manager._subscriptions.clear()
    engine.dispose()


async def _wait_until(predicate, timeout: float = 2.0):
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while loop.time() < end:
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("Timed out waiting for condition")


async def test_replay_ordering_live_delivery_ping_and_cleanup(ws_env):
    sf, ids = ws_env
    demo_id = ids["demo_id"]

    # Seed 3 persisted balls
    async with sf() as db:
        match = (await db.execute(select(Match).where(Match.id == demo_id))).scalar_one()
        for idx, runs in enumerate((1, 4, 6), start=1):
            await record_ball_event(db, match, BallInput(runs=runs, event_id=f"ws-init-{idx}"))

    fake_ws = _FakeWebSocket()
    stream = asyncio.create_task(_serve_match_stream(fake_ws, demo_id, since=1, session_factory=sf))

    await _wait_until(lambda: len(fake_ws.ball_events()) == 2)
    assert [m["seq"] for m in fake_ws.ball_events()] == [2, 3]
    assert all(m["type"] == "ball" and isinstance(m["seq"], int) for m in fake_ws.ball_events())

    # Send ping heartbeat
    fake_ws.send_ping()
    await _wait_until(lambda: "pong" in fake_ws.sent)

    # Record live ball #4 -> delivered immediately
    async with sf() as db:
        match = (await db.execute(select(Match).where(Match.id == demo_id))).scalar_one()
        await record_ball_event(db, match, BallInput(runs=2, event_id="ws-live-4"))
        # Duplicate event_id MUST NOT re-broadcast
        dup = await record_ball_event(db, match, BallInput(runs=6, event_id="ws-live-4"))
        assert dup["duplicate"] is True

    await _wait_until(lambda: len(fake_ws.ball_events()) == 3)
    assert [m["seq"] for m in fake_ws.ball_events()] == [2, 3, 4]

    # Disconnect cleans up subscriber cleanly
    fake_ws.disconnect()
    await stream
    assert ws_manager.get_connection_count(demo_id) == 0


async def test_zero_gap_race_ball_committed_during_replay(ws_env):
    """Commit a live ball EXACTLY while DB replay is executing -> zero gaps, zero duplicates."""
    sf, ids = ws_env
    demo_id = ids["demo_id"]

    async with sf() as db:
        match = (await db.execute(select(Match).where(Match.id == demo_id))).scalar_one()
        await record_ball_event(db, match, BallInput(runs=1, event_id="race-1"))
        await record_ball_event(db, match, BallInput(runs=2, event_id="race-2"))

    replay_started = asyncio.Event()
    allow_replay_finish = asyncio.Event()
    real_get_balls = get_balls_since

    async def slow_replay(db, match_id: int, since: int = 0):
        result = await real_get_balls(db, match_id, since)
        replay_started.set()
        await allow_replay_finish.wait()
        return result

    fake_ws = _FakeWebSocket()
    with patch("api.ws.get_balls_since", side_effect=slow_replay):
        stream = asyncio.create_task(_serve_match_stream(fake_ws, demo_id, since=0, session_factory=sf))
        await replay_started.wait()

        # Commit ball #3 and #4 while replay is still paused!
        async with sf() as db:
            match = (await db.execute(select(Match).where(Match.id == demo_id))).scalar_one()
            await record_ball_event(db, match, BallInput(runs=4, event_id="race-3"))
            await record_ball_event(db, match, BallInput(runs=6, event_id="race-4"))

        allow_replay_finish.set()
        await _wait_until(lambda: len(fake_ws.ball_events()) == 4)

    # Also test duplicate broadcast injection is suppressed
    await ws_manager.broadcast_match(demo_id, {"type": "ball", "seq": 3, "match_id": demo_id})
    await asyncio.sleep(0.05)

    assert [m["seq"] for m in fake_ws.ball_events()] == [1, 2, 3, 4]
    fake_ws.disconnect()
    await stream
    assert ws_manager.get_connection_count(demo_id) == 0


async def test_multiple_subscribers_reconnect_and_match_isolation(ws_env):
    sf, ids = ws_env
    demo_id = ids["demo_id"]
    other_id = ids["other_id"]

    ws_a1, ws_a2, ws_other = _FakeWebSocket(), _FakeWebSocket(), _FakeWebSocket()
    t1 = asyncio.create_task(_serve_match_stream(ws_a1, demo_id, since=0, session_factory=sf))
    t2 = asyncio.create_task(_serve_match_stream(ws_a2, demo_id, since=0, session_factory=sf))
    t_other = asyncio.create_task(_serve_match_stream(ws_other, other_id, since=0, session_factory=sf))
    await _wait_until(lambda: ws_manager.get_connection_count(demo_id) == 2)

    async with sf() as db:
        match = (await db.execute(select(Match).where(Match.id == demo_id))).scalar_one()
        await record_ball_event(db, match, BallInput(runs=1, event_id="multi-1"))

    await _wait_until(lambda: len(ws_a1.ball_events()) == 1 and len(ws_a2.ball_events()) == 1)
    assert ws_other.parsed_json() == []  # Isolated!

    # Disconnect ws_a2 at seq=1, record balls #2 and #3
    ws_a2.disconnect()
    await t2
    async with sf() as db:
        match = (await db.execute(select(Match).where(Match.id == demo_id))).scalar_one()
        await record_ball_event(db, match, BallInput(runs=4, event_id="multi-2"))
        await record_ball_event(db, match, BallInput(runs=6, event_id="multi-3"))

    await _wait_until(lambda: len(ws_a1.ball_events()) == 3)

    # Reconnect ws_a2 from last received seq=1 -> receives exact missed [2, 3]
    ws_a2_re = _FakeWebSocket()
    t2_re = asyncio.create_task(_serve_match_stream(ws_a2_re, demo_id, since=1, session_factory=sf))
    await _wait_until(lambda: len(ws_a2_re.ball_events()) == 2)
    assert [m["seq"] for m in ws_a2_re.ball_events()] == [2, 3]

    ws_a1.disconnect()
    ws_a2_re.disconnect()
    ws_other.disconnect()
    await asyncio.gather(t1, t2_re, t_other)
    assert ws_manager.get_connection_count(demo_id) == 0


async def test_uncommitted_rollback_never_broadcasts(ws_env):
    sf, ids = ws_env
    demo_id = ids["demo_id"]

    ws = _FakeWebSocket()
    t = asyncio.create_task(_serve_match_stream(ws, demo_id, since=0, session_factory=sf))
    await _wait_until(lambda: ws_manager.get_connection_count(demo_id) == 1)

    async with sf() as db:
        match = (await db.execute(select(Match).where(Match.id == demo_id))).scalar_one()
        with patch.object(db, "commit", side_effect=RuntimeError("db down")):
            with pytest.raises(RuntimeError):
                await record_ball_event(db, match, BallInput(runs=6, event_id="rb-ws-1"))

    await asyncio.sleep(0.05)
    assert ws.parsed_json() == []
    ws.disconnect()
    await t


async def test_queue_overflow_evicts_slow_client_without_blocking_healthy():
    mgr = MatchWebSocketManager(max_queue_size=2)
    slow_ws, fast_ws = _FakeWebSocket(), _FakeWebSocket()
    slow_sub = mgr.subscribe(99, slow_ws, since=0)
    fast_sub = mgr.subscribe(99, fast_ws, since=0)

    # Fill slow queue (2 items) while draining fast queue
    await mgr.broadcast_match(99, {"type": "ball", "seq": 1})
    assert fast_sub.queue.get_nowait()["seq"] == 1
    await mgr.broadcast_match(99, {"type": "ball", "seq": 2})
    assert fast_sub.queue.get_nowait()["seq"] == 2

    # 3rd event overflows slow client -> evicted with 1013; fast client unaffected
    await mgr.broadcast_match(99, {"type": "ball", "seq": 3})
    assert slow_sub.overflowed is True
    assert slow_ws.closed_code == 1013
    assert fast_sub.queue.get_nowait()["seq"] == 3
    assert mgr.get_connection_count(99) == 1
    mgr.unsubscribe(99, fast_sub)


def test_ws_endpoint_validation_and_demo_slug(ws_env):
    """Verify actual FastAPI `/ws` route closes bad params/unknown match with 1008 and accepts demo."""
    from main import app

    client = TestClient(app)

    # Missing matchId -> 1008
    with client.websocket_connect("/ws") as ws:
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_text()
        assert exc.value.code == 1008

    # Negative since -> 1008
    with client.websocket_connect("/ws?matchId=demo&since=-1") as ws:
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_text()
        assert exc.value.code == 1008

    # Unknown match -> 1008
    with client.websocket_connect("/ws?matchId=no-such-match&since=0") as ws:
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_text()
        assert exc.value.code == 1008

    # Valid demo slug connects and handles ping/pong
    with client.websocket_connect("/ws?matchId=demo&since=0") as ws:
        ws.send_text("ping")
        assert ws.receive_text() == "pong"
