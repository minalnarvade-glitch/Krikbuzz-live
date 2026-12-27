"""Phase 2 Automated Tests — Scoring Engine, Ball Persistence, Replay API & Demo Simulator."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
import pytest_asyncio
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ["SECRET_KEY"] = "test-only-krikbuzz-phase2-secret-at-least-32-chars-long!"
os.environ["ENVIRONMENT"] = "development"
os.environ["DEMO_SIMULATOR_ENABLED"] = "false"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["ASYNC_DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"

from core.security import get_password_hash
from db.models import BallEvent, Base, Match, MatchProgress, MatchState, MatchStatus, User, UserRole
from db.session import get_db
from main import app
from services.scoring_engine import BallInput, record_ball_event
from services.simulator import DemoSimulatorManager, demo_simulator, ensure_demo_match, generate_next_demo_ball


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


@pytest_asyncio.fixture
async def scoring_env():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def sf():
        return _AsyncSessionShim(SessionLocal())

    async def override_get_db():
        async with sf() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db

    async with sf() as db:
        admin = User(
            name="Admin P2",
            email="admin2@krikbuzz.live",
            hashed_password=get_password_hash("AdminPass123!"),
            role=UserRole.admin,
            is_active=True,
        )
        fan = User(
            name="Fan P2",
            email="fan2@krikbuzz.live",
            hashed_password=get_password_hash("FanPass123!"),
            role=UserRole.fan,
            is_active=True,
        )
        db.add(admin)
        db.add(fan)
        await db.commit()

        demo = await ensure_demo_match(db, overs=2)
        prog = (await db.execute(select(MatchProgress).where(MatchProgress.match_id == demo.id))).scalar_one()
        ids = {
            "demo_id": demo.id,
            "s1": prog.striker_id,
            "s2": prog.non_striker_id,
            "bowler": prog.current_bowler_id,
        }

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        admin_tok = (
            await client.post("/api/auth/login", json={"email": "admin2@krikbuzz.live", "password": "AdminPass123!"})
        ).json()["token"]
        fan_tok = (
            await client.post("/api/auth/login", json={"email": "fan2@krikbuzz.live", "password": "FanPass123!"})
        ).json()["token"]
        ids["admin_token"] = admin_tok
        ids["fan_token"] = fan_tok
        yield client, sf, ids

    await demo_simulator.stop()
    app.dependency_overrides.clear()
    engine.dispose()


async def test_demo_match_idempotent_and_retrievable(scoring_env):
    client, sf, ids = scoring_env
    async with sf() as db:
        m1 = await ensure_demo_match(db)
        m2 = await ensure_demo_match(db)
        assert m1.id == m2.id == ids["demo_id"]

    res_list = await client.get("/api/matches")
    assert res_list.status_code == 200
    assert res_list.json()[0]["public_id"] == "demo"

    res_demo = await client.get("/api/matches/demo")
    assert res_demo.status_code == 200
    assert res_demo.json()["id"] == ids["demo_id"]
    assert res_demo.json()["runs"] == 0


async def test_legal_illegal_runs_extras_rotation_and_over_completion(scoring_env):
    client, sf, ids = scoring_env
    async with sf() as db:
        match = (await db.execute(select(Match).where(Match.id == ids["demo_id"]))).scalar_one()

        # 0, 1 (rotates), 2, 3 (rotates), wide(1, illegal), no-ball(2 bat + 1 extra, illegal), bye(1, legal, rotates)
        r0 = await record_ball_event(db, match, BallInput(runs=0, event_id="e0"))
        assert r0["sequence_number"] == 1
        assert r0["progress"]["striker_id"] == ids["s1"]

        r1 = await record_ball_event(db, match, BallInput(runs=1, event_id="e1"))
        assert r1["progress"]["striker_id"] == ids["s2"]  # strike rotated

        await record_ball_event(db, match, BallInput(runs=4, event_id="e2"))
        await record_ball_event(db, match, BallInput(runs=6, event_id="e3"))

        # Wide: team +1, NOT legal ball, batter still facing
        rw = await record_ball_event(db, match, BallInput(runs=0, is_wide=True, extra_runs=1, event_id="ew"))
        assert rw["scorecard"]["innings"]["inning_1"]["legal_balls"] == 4
        assert rw["scorecard"]["innings"]["inning_1"]["total_runs"] == 12

        # No-ball: +1 extra + 2 bat = +3, NOT legal ball, triggers free hit on next legal ball
        rnb = await record_ball_event(db, match, BallInput(runs=2, is_no_ball=True, extra_runs=1, event_id="enb"))
        assert rnb["scorecard"]["innings"]["inning_1"]["legal_balls"] == 4
        assert rnb["scorecard"]["innings"]["inning_1"]["total_runs"] == 15

        # Free-hit bowled wicket MUST be ignored; counts as 5th legal ball
        rfh = await record_ball_event(
            db, match, BallInput(runs=0, is_wicket=True, dismissal_type="bowled", event_id="efh")
        )
        assert rfh["scorecard"]["innings"]["inning_1"]["wickets"] == 0
        assert rfh["scorecard"]["innings"]["inning_1"]["legal_balls"] == 5

        # 6th legal ball: leg-bye 1 -> over completes, team +1, bowler runs unchanged for leg-bye
        rlb = await record_ball_event(db, match, BallInput(runs=1, is_leg_bye=True, event_id="elb"))
        inn1 = rlb["scorecard"]["innings"]["inning_1"]
        assert inn1["total_runs"] == 16
        assert inn1["overs"] == "1.0"
        assert inn1["legal_balls"] == 6
        assert inn1["current_run_rate"] == 16.0
        assert inn1["extras"] == {"total": 3, "wides": 1, "no_balls": 1, "byes": 0, "leg_byes": 1}
        assert rlb["progress"]["current_over"] == 1
        assert rlb["progress"]["current_ball"] == 0
        assert rlb["progress"]["current_bowler_id"] is None  # prompts new bowler

    # Verify /balls?since= replay API ordering & filtering
    all_balls = (await client.get("/api/matches/demo/balls?since=0")).json()["balls"]
    assert [b["seq"] for b in all_balls] == [1, 2, 3, 4, 5, 6, 7, 8]
    assert all(b["type"] == "ball" and isinstance(b["seq"], int) for b in all_balls)

    partial = (await client.get("/api/matches/demo/balls?since=5")).json()["balls"]
    assert [b["seq"] for b in partial] == [6, 7, 8]
    assert (await client.get("/api/matches/demo/balls?since=99")).json()["balls"] == []
    assert (await client.get("/api/matches/demo/balls?since=-1")).status_code == 422
    assert (await client.get("/api/matches/does-not-exist/balls")).status_code == 404


async def test_duplicate_event_id_and_non_striker_run_out_and_rollback(scoring_env):
    _, sf, ids = scoring_env
    async with sf() as db:
        match = (await db.execute(select(Match).where(Match.id == ids["demo_id"]))).scalar_one()

        first = await record_ball_event(db, match, BallInput(runs=2, event_id="dup-key-1"))
        dup = await record_ball_event(db, match, BallInput(runs=6, event_id="dup-key-1"))
        assert first["duplicate"] is False
        assert dup["duplicate"] is True
        assert dup["sequence_number"] == first["sequence_number"]
        assert dup["scorecard"]["innings"]["inning_1"]["total_runs"] == 2

        # Non-striker run-out MUST clear non-striker, preserving striker s1!
        ro = await record_ball_event(
            db,
            match,
            BallInput(
                runs=0,
                is_wicket=True,
                dismissal_type="run_out",
                dismissed_player_id=ids["s2"],
                event_id="ro-ns-1",
            ),
        )
        assert ro["progress"]["striker_id"] == ids["s1"]
        assert ro["progress"]["non_striker_id"] is None
        assert ro["fall_of_wickets"][0]["batsman_id"] == ids["s2"]
        assert ro["fall_of_wickets"][0]["inning"] == 1

        # Invalid ball raises 400 and rolls back / persists nothing
        with pytest.raises(HTTPException) as exc:
            await record_ball_event(db, match, BallInput(runs=4, is_wide=True, event_id="bad-wide"))
        assert exc.value.status_code == 400

        # Forced DB failure inside commit must rollback cleanly (no half-persisted row)
        with patch.object(db, "commit", side_effect=RuntimeError("simulated DB failure")):
            with pytest.raises(RuntimeError):
                await record_ball_event(
                    db, match, BallInput(runs=1, non_striker_id=ids["s2"], event_id="tx-fail-1")
                )

        rows = (await db.execute(select(BallEvent).where(BallEvent.match_id == ids["demo_id"]))).scalars().all()
        assert len(rows) == 2
        assert all(r.event_id != "tx-fail-1" for r in rows)


async def test_innings_transition_completion_and_demo_rollover(scoring_env):
    _, sf, ids = scoring_env
    async with sf() as db:
        # 2-over match: 12 legal deliveries finish innings 1
        for _ in range(12):
            step = await generate_next_demo_ball(db, ids["demo_id"], outcome_override={"runs": 2})
        m = (await db.execute(select(Match).where(Match.id == ids["demo_id"]))).scalar_one()
        assert m.match_state == MatchState.innings_break
        assert m.current_inning == 2

        # Start innings 2
        s2 = await generate_next_demo_ball(db, ids["demo_id"])
        assert s2["action"] == "started_innings_2"
        assert s2["target"] == 25

        # Chase 25 in 5 balls (5 x 6 = 30) -> match completes
        for _ in range(5):
            await generate_next_demo_ball(db, ids["demo_id"], outcome_override={"runs": 6})
        m = (await db.execute(select(Match).where(Match.id == ids["demo_id"]))).scalar_one()
        assert m.match_state == MatchState.completed
        assert m.status == MatchStatus.completed

        # Next simulator tick archives completed match & starts a fresh live `demo` match
        rolled = await generate_next_demo_ball(db, ids["demo_id"])
        assert rolled["action"] == "restarted_demo_match"
        assert rolled["match_id"] != ids["demo_id"]

        old_m = (await db.execute(select(Match).where(Match.id == ids["demo_id"]))).scalar_one()
        assert old_m.slug.startswith("demo-archive-")
        new_m = (await db.execute(select(Match).where(Match.slug == "demo"))).scalar_one()
        assert new_m.status == MatchStatus.live
        assert new_m.batting_first_id != old_m.batting_first_id


async def test_simulate_endpoint_rbac_and_single_task_lock(scoring_env):
    client, _, ids = scoring_env
    admin_hdr = {"Authorization": f"Bearer {ids['admin_token']}"}
    fan_hdr = {"Authorization": f"Bearer {ids['fan_token']}"}

    assert (await client.post("/api/matches/demo/simulate")).status_code == 401
    assert (await client.post("/api/matches/demo/simulate", headers=fan_hdr)).status_code == 403

    r1 = await client.post("/api/matches/demo/simulate", headers=admin_hdr)
    assert r1.status_code == 200
    assert r1.json()["status"] == "started"

    # Calling simulate again MUST NOT spawn a duplicate task
    r2 = await client.post("/api/matches/demo/simulate", headers=admin_hdr)
    assert r2.status_code == 200
    assert r2.json()["status"] == "already_running"
    await demo_simulator.stop()

    # Standalone lock unit check
    mgr = DemoSimulatorManager(interval_seconds=10.0)
    a = await mgr.start(match_id=ids["demo_id"], slug="demo")
    b = await mgr.start(match_id=ids["demo_id"], slug="demo")
    assert a["status"] == "started" and b["status"] == "already_running"
    await mgr.stop()
