"""Phase 4 Automated Tests — Fan Predictions, Locking, Idempotent Scoring, Leaderboard & WS."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ["SECRET_KEY"] = "test-only-krikbuzz-phase4-secret-at-least-32-chars-long!"
os.environ["ENVIRONMENT"] = "development"
os.environ["DEMO_SIMULATOR_ENABLED"] = "false"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["ASYNC_DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"

from core.security import get_password_hash
from db.models import Base, Match, Prediction, User, UserRole
from db.session import get_db
from main import app
from services.predictions import calculate_points, score_over_predictions
from services.scoring_engine import BallInput, record_ball_event
from services.simulator import ensure_demo_match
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
async def pred_env():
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

    async def override_get_db():
        async with sf() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db

    async with sf() as db:
        for name, email, role in (
            ("Fan Alpha", "alpha@krikbuzz.live", UserRole.fan),
            ("Fan Beta", "beta@krikbuzz.live", UserRole.fan),
            ("Fan Gamma", "gamma@krikbuzz.live", UserRole.fan),
            ("Admin User", "admin@krikbuzz.live", UserRole.admin),
        ):
            db.add(
                User(
                    name=name,
                    email=email,
                    hashed_password=get_password_hash("StrongPass123!"),
                    role=role,
                    is_active=True,
                )
            )
        await db.commit()
        demo = await ensure_demo_match(db, overs=3)
        demo_id = demo.id

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        tokens = {}
        for key, email in (
            ("alpha", "alpha@krikbuzz.live"),
            ("beta", "beta@krikbuzz.live"),
            ("gamma", "gamma@krikbuzz.live"),
            ("admin", "admin@krikbuzz.live"),
        ):
            res = await client.post("/api/auth/login", json={"email": email, "password": "StrongPass123!"})
            tokens[key] = res.json()["token"]
        yield client, sf, demo_id, tokens

    ws_manager._subscriptions.clear()
    app.dependency_overrides.clear()
    engine.dispose()


def test_scoring_rules_exact_adjacent_and_wrong():
    assert calculate_points("0-5", 0) == 10
    assert calculate_points("0-5", 5) == 10
    assert calculate_points("0-5", 6) == 3
    assert calculate_points("0-5", 11) == 0
    assert calculate_points("6-10", 8) == 10
    assert calculate_points("6-10", 3) == 3
    assert calculate_points("6-10", 14) == 3
    assert calculate_points("11+", 11) == 10
    assert calculate_points("11+", 9) == 3
    assert calculate_points("11+", 2) == 0


async def test_auth_rbac_validation_duplicate_and_concurrent(pred_env):
    client, sf, demo_id, tokens = pred_env
    h_alpha = {"Authorization": f"Bearer {tokens['alpha']}"}
    h_admin = {"Authorization": f"Bearer {tokens['admin']}"}

    # Unauthenticated -> 401; admin -> 403
    assert (await client.post("/api/matches/demo/predictions", json={"innings": 1, "over": 0, "bucket": "0-5"})).status_code == 401
    assert (await client.post("/api/matches/demo/predictions", json={"innings": 1, "over": 0, "bucket": "0-5"}, headers=h_admin)).status_code == 403

    # Invalid bucket, innings, over -> 422
    assert (await client.post("/api/matches/demo/predictions", json={"innings": 1, "over": 0, "bucket": "99+"}, headers=h_alpha)).status_code == 422
    assert (await client.post("/api/matches/demo/predictions", json={"innings": 3, "over": 0, "bucket": "0-5"}, headers=h_alpha)).status_code == 422
    assert (await client.post("/api/matches/demo/predictions", json={"innings": 1, "over": 5, "bucket": "0-5"}, headers=h_alpha)).status_code == 422

    # Valid prediction -> 201
    ok = await client.post("/api/matches/demo/predictions", json={"innings": 1, "over": 0, "bucket": "6-10"}, headers=h_alpha)
    assert ok.status_code == 201
    assert ok.json()["bucket"] == "6-10"
    assert ok.json()["status"] == "pending"

    # Duplicate submission -> 409
    dup = await client.post("/api/matches/demo/predictions", json={"innings": 1, "over": 0, "bucket": "11+"}, headers=h_alpha)
    assert dup.status_code == 409

    # Concurrent duplicate submissions for over 1 -> exactly one 201 and one 409
    r1, r2 = await asyncio.gather(
        client.post("/api/matches/demo/predictions", json={"innings": 1, "over": 1, "bucket": "0-5"}, headers=h_alpha),
        client.post("/api/matches/demo/predictions", json={"innings": 1, "over": 1, "bucket": "11+"}, headers=h_alpha),
    )
    assert sorted([r1.status_code, r2.status_code]) == [201, 409]
    async with sf() as db:
        rows = (await db.execute(select(Prediction).where(Prediction.match_id == demo_id, Prediction.over_number == 1))).scalars().all()
        assert len(rows) == 1

    # Empty leaderboard returns []
    assert (await client.get("/api/matches/demo/leaderboard")).json() == {"leaderboard": []}


async def test_locking_extras_autoscoring_idempotency_leaderboard_and_ws(pred_env):
    client, sf, demo_id, tokens = pred_env
    h_alpha = {"Authorization": f"Bearer {tokens['alpha']}"}
    h_beta = {"Authorization": f"Bearer {tokens['beta']}"}
    h_gamma = {"Authorization": f"Bearer {tokens['gamma']}"}

    # Three fans predict Over 0:
    # Alpha: 6-10 (exact -> 10 pts)
    # Beta:  0-5  (adjacent -> 3 pts)
    # Gamma: 11+  (adjacent -> 3 pts)  -> deterministic tie-break: Alpha (10), Beta (3, name B < G), Gamma (3)
    assert (await client.post("/api/matches/demo/predictions", json={"innings": 1, "over": 0, "bucket": "6-10"}, headers=h_alpha)).status_code == 201
    assert (await client.post("/api/matches/demo/predictions", json={"innings": 1, "over": 0, "bucket": "0-5"}, headers=h_beta)).status_code == 201
    assert (await client.post("/api/matches/demo/predictions", json={"innings": 1, "over": 0, "bucket": "11+"}, headers=h_gamma)).status_code == 201

    # Privacy check: Beta cannot see Alpha's prediction
    st_beta = (await client.get("/api/matches/demo/predictions/status?innings=1&over=0", headers=h_beta)).json()
    assert st_beta["is_open"] is True
    assert st_beta["user_prediction"]["bucket"] == "0-5"

    # Subscribe fake WS to capture post-commit leaderboard_update
    sub = ws_manager.subscribe(demo_id, _FakeWebSocket(), since=0)

    # First delivery is a WIDE (+1) -> MUST immediately lock Over 0 predictions!
    async with sf() as db:
        match = (await db.execute(select(Match).where(Match.id == demo_id))).scalar_one()
        await record_ball_event(db, match, BallInput(runs=0, is_wide=True, extra_runs=1, event_id="p4-wd"))

    late = await client.post("/api/matches/demo/predictions", json={"innings": 1, "over": 0, "bucket": "0-5"}, headers=h_alpha)
    assert late.status_code == 409

    # Finish Over 0 with 6 legal deliveries:
    # wide(1) + 2 + no_ball(1+1=2) + 1(bye) + 1(leg_bye) + 0 + 0 + 1 = 8 team runs (bucket "6-10"!)
    async with sf() as db:
        match = (await db.execute(select(Match).where(Match.id == demo_id))).scalar_one()
        await record_ball_event(db, match, BallInput(runs=2, event_id="p4-b1"))
        await record_ball_event(db, match, BallInput(runs=1, is_no_ball=True, extra_runs=1, event_id="p4-nb"))
        await record_ball_event(db, match, BallInput(runs=1, is_bye=True, event_id="p4-b2"))
        await record_ball_event(db, match, BallInput(runs=1, is_leg_bye=True, event_id="p4-b3"))
        await record_ball_event(db, match, BallInput(runs=0, event_id="p4-b4"))
        await record_ball_event(db, match, BallInput(runs=0, event_id="p4-b5"))
        # Premature manual call before 6th legal ball MUST return 0
        assert await score_over_predictions(db, demo_id, 1, 0, innings_ended=False) == 0
        await record_ball_event(db, match, BallInput(runs=1, event_id="p4-b6"))
        # Re-scoring MUST be idempotent (0 rows updated)
        assert await score_over_predictions(db, demo_id, 1, 0, innings_ended=False) == 0

    # Check leaderboard ordering, fields, tie-breaking, and NO email leakage
    lb_resp = await client.get("/api/matches/demo/leaderboard")
    assert lb_resp.status_code == 200
    lb = lb_resp.json()["leaderboard"]
    assert [e["name"] for e in lb] == ["Fan Alpha", "Fan Beta", "Fan Gamma"]
    assert [e["points"] for e in lb] == [10, 3, 3]
    assert [e["rank"] for e in lb] == [1, 2, 3]
    assert lb[0]["correct"] == 1 and lb[0]["total_predictions"] == 1
    assert all("email" not in e and "hashed_password" not in e for e in lb)

    # Check WS received exactly ONE leaderboard_update with updated leaderboard payload
    ws_events = []
    while not sub.queue.empty():
        ws_events.append(sub.queue.get_nowait())
    lb_updates = [e for e in ws_events if e.get("type") == "leaderboard_update"]
    assert len(lb_updates) == 1
    assert lb_updates[0]["over"] == 0
    assert lb_updates[0]["leaderboard"][0]["name"] == "Fan Alpha"
    assert lb_updates[0]["leaderboard"][0]["points"] == 10
    ws_manager.unsubscribe(demo_id, sub)
