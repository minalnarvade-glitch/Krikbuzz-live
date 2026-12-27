"""Phase 6.5 Automated Tests — Player Stats, Match Analytics, Win Probability & WS."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ["SECRET_KEY"] = "test-only-krikbuzz-phase65-secret-at-least-32-chars-long!"
os.environ["ENVIRONMENT"] = "development"
os.environ["DEMO_SIMULATOR_ENABLED"] = "false"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["ASYNC_DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"

from db import session as db_session
from db.models import Base, Match, MatchProgress
from db.session import get_db
from main import app
from services.commentary import _background_tasks
from services.scoring_engine import BallInput, record_ball_event
from services.simulator import ensure_demo_match, generate_next_demo_ball
from services.ws_manager import ws_manager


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
        self.sent: list[dict] = []

    async def send_text(self, text: str):
        self.sent.append(json.loads(text))

    async def close(self, code: int = 1000, reason: str = ""):
        pass


@pytest_asyncio.fixture
async def analytics_env(monkeypatch):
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

    monkeypatch.setattr("services.commentary.get_session_factory", lambda: sf)
    monkeypatch.setattr(db_session, "get_session_factory", lambda: sf)

    async def override_get_db():
        async with sf() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db

    async with sf() as db:
        demo = await ensure_demo_match(db, overs=2)
        prog = (await db.execute(select(MatchProgress).where(MatchProgress.match_id == demo.id))).scalar_one()
        ids = {"demo_id": demo.id, "s1": prog.striker_id, "s2": prog.non_striker_id, "b1": prog.current_bowler_id}

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client, sf, ids

    loop = asyncio.get_running_loop()
    pending = [t for t in list(_background_tasks) if t.get_loop() is loop and not t.done()]
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)
    ws_manager._subscriptions.clear()
    app.dependency_overrides.clear()
    engine.dispose()


async def test_empty_match_analytics_stats_and_win_prob(analytics_env):
    client, _, _ = analytics_env

    st = await client.get("/api/matches/demo/players/stats?innings=1")
    assert st.status_code == 200
    assert st.json()["batsmen"] == [] and st.json()["bowlers"] == []

    an = await client.get("/api/matches/demo/analytics")
    assert an.status_code == 200
    inn1 = an.json()["innings"]["inning_1"]
    assert inn1["total_runs"] == 0 and inn1["overs_breakdown"] == []

    wp = await client.get("/api/matches/demo/win-probability")
    assert wp.status_code == 200
    assert wp.json()["available"] is False
    assert wp.json()["team_a_probability"] is None
    assert wp.json()["is_estimate"] is True


async def test_player_stats_analytics_extras_runout_and_ws(analytics_env):
    client, sf, ids = analytics_env
    sub = ws_manager.subscribe(ids["demo_id"], _FakeWebSocket(), since=0)

    # Record Over 0: 4, 6, wide(1), no-ball(0+1), bye(1), leg-bye(1), 0, run_out(non-striker)
    async with sf() as db:
        match = (await db.execute(select(Match).where(Match.id == ids["demo_id"]))).scalar_one()
        await record_ball_event(db, match, BallInput(runs=4, event_id="an-1"))
        # Duplicate event MUST NOT emit a duplicate analytics_update
        dup = await record_ball_event(db, match, BallInput(runs=4, event_id="an-1"))
        assert dup["duplicate"] is True
        await record_ball_event(db, match, BallInput(runs=6, event_id="an-2"))
        await record_ball_event(db, match, BallInput(runs=0, is_wide=True, extra_runs=1, event_id="an-wd"))
        await record_ball_event(db, match, BallInput(runs=0, is_no_ball=True, extra_runs=1, event_id="an-nb"))
        await record_ball_event(db, match, BallInput(runs=1, is_bye=True, event_id="an-b"))       # rotates to s2
        await record_ball_event(db, match, BallInput(runs=1, is_leg_bye=True, event_id="an-lb"))  # rotates to s1
        await record_ball_event(db, match, BallInput(runs=0, event_id="an-d"))
        await record_ball_event(
            db,
            match,
            BallInput(runs=0, is_wicket=True, dismissal_type="run_out", dismissed_player_id=ids["s2"], event_id="an-ro"),
        )

    # Check WS emitted exactly 8 analytics_update events (1 per unique ball, 0 for duplicate)
    ws_events = []
    while not sub.queue.empty():
        ws_events.append(sub.queue.get_nowait())
    an_ws = [e for e in ws_events if e.get("type") == "analytics_update"]
    assert len(an_ws) == 8
    assert an_ws[-1]["summary"]["total_runs"] == 14
    assert an_ws[-1]["summary"]["boundaries"] == {"fours": 1, "sixes": 1, "total": 2}
    assert an_ws[-1]["win_probability"]["available"] is False  # still innings 1

    # Player stats checks
    st = (await client.get("/api/matches/demo/players/stats?innings=1")).json()
    s1 = next(b for b in st["batsmen"] if b["player_id"] == ids["s1"])
    s2 = next(b for b in st["batsmen"] if b["player_id"] == ids["s2"])
    b1 = st["bowlers"][0]

    # s1 faced: 4, 6, nb(not counted as ball faced), bye(legal), 0, run_out(legal) => 5 balls, 10 runs (1x4, 1x6), SR=200.0
    assert s1["runs"] == 10 and s1["balls"] == 5 and s1["fours"] == 1 and s1["sixes"] == 1 and s1["strike_rate"] == 200.0
    # s2 dismissed by run-out
    assert s2["dismissed"] is True and s2["dismissal_type"] == "run_out"
    # Bowler: NOT credited wicket for run-out; NOT charged bye/leg-bye runs => 10+1(wd)+1(nb)=12 conceded, 6 legal balls
    assert b1["wickets"] == 0 and b1["runs_conceded"] == 12 and b1["legal_balls"] == 6 and b1["overs"] == "1.0" and b1["economy"] == 12.0

    # Match analytics checks
    an = (await client.get("/api/matches/demo/analytics")).json()
    inn1 = an["innings"]["inning_1"]
    assert inn1["total_runs"] == 14 and inn1["wickets"] == 1 and inn1["overs"] == "1.0"
    assert inn1["current_run_rate"] == 14.0
    assert inn1["extras"] == {"total": 4, "wides": 1, "no_balls": 1, "byes": 1, "leg_byes": 1}
    assert inn1["boundaries"] == {"fours": 1, "sixes": 1, "total": 2}
    assert len(inn1["overs_breakdown"]) == 1 and inn1["overs_breakdown"][0]["cumulative_runs"] == 14
    assert len(inn1["fall_of_wickets"]) == 1

    # Analytics error MUST NEVER break scoring
    with patch("services.analytics.build_compact_analytics_update", side_effect=RuntimeError("boom")):
        async with sf() as db:
            match = (await db.execute(select(Match).where(Match.id == ids["demo_id"]))).scalar_one()
            r = await record_ball_event(
                db,
                match,
                BallInput(runs=2, striker_id=ids["s1"], non_striker_id=ids["s2"], bowler_id=ids["b1"], event_id="an-safe"),
            )
            assert r["sequence_number"] == 9

    ws_manager.unsubscribe(ids["demo_id"], sub)


async def test_win_probability_chase_and_completed_match(analytics_env):
    client, sf, ids = analytics_env
    async with sf() as db:
        # Finish 2-over innings 1 (12 x 2 = 24 runs -> target 25)
        for _ in range(12):
            await generate_next_demo_ball(db, ids["demo_id"], outcome_override={"runs": 2})

        # Still innings_break -> unavailable
        wp_break = (await client.get("/api/matches/demo/win-probability")).json()
        assert wp_break["available"] is False

        # Start innings 2 & bowl 1 ball (4 runs)
        await generate_next_demo_ball(db, ids["demo_id"])
        await generate_next_demo_ball(db, ids["demo_id"], outcome_override={"runs": 4})

    wp_live = (await client.get("/api/matches/demo/win-probability")).json()
    assert wp_live["available"] is True
    assert wp_live["method"] == "heuristic" and wp_live["is_estimate"] is True
    assert 0.0 <= wp_live["team_a_probability"] <= 100.0
    assert 0.0 <= wp_live["team_b_probability"] <= 100.0
    assert round(wp_live["team_a_probability"] + wp_live["team_b_probability"], 1) == 100.0

    # Complete the chase with 4 sixes (total 28 >= 25)
    async with sf() as db:
        for _ in range(4):
            await generate_next_demo_ball(db, ids["demo_id"], outcome_override={"runs": 6})

    wp_done = (await client.get("/api/matches/demo/win-probability")).json()
    assert wp_done["available"] is True
    assert wp_done["reason"] == "match_completed"
    assert round(wp_done["team_a_probability"] + wp_done["team_b_probability"], 1) == 100.0
    assert wp_done["team_b_probability"] == 100.0  # team_b chased in innings 2!
