"""Opt-in PostgreSQL 16 integration test suite.

Run against a REAL PostgreSQL database ONLY when `TEST_DATABASE_URL` is explicitly set
(e.g. `postgresql://krikbuzz:<pass>@localhost:5432/krikbuzz_test`).
NEVER silently reports PostgreSQL verification as passed when `TEST_DATABASE_URL` is unset.
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import inspect, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

TEST_PG_URL = (os.getenv("TEST_DATABASE_URL") or "").strip()
EXPECTED_TEST_DB = "krikbuzz_test"

pytestmark = pytest.mark.skipif(
    not TEST_PG_URL.startswith(("postgresql://", "postgres://", "postgresql+asyncpg://")),
    reason="TEST_DATABASE_URL (PostgreSQL) is not set — skipping live PostgreSQL integration tests.",
)


def _assert_safe_test_database(url: str) -> None:
    """Hard safety guard: refuse to run integration tests against krikbuzz_demo or any non-test DB."""
    db_name = (urlparse(url).path or "").lstrip("/")
    if not db_name or db_name == "krikbuzz_demo" or db_name != EXPECTED_TEST_DB:
        raise RuntimeError(
            f"Refusing to run PostgreSQL integration tests against database '{db_name}'. "
            f"TEST_DATABASE_URL must target '{EXPECTED_TEST_DB}' exclusively."
        )


def _sync_url(url: str) -> str:
    return url.replace("postgresql+asyncpg://", "postgresql://", 1).replace("postgres://", "postgresql://", 1)


def _async_url(url: str) -> str:
    return _sync_url(url).replace("postgresql://", "postgresql+asyncpg://", 1)


@pytest_asyncio.fixture
async def pg_client(monkeypatch):
    _assert_safe_test_database(TEST_PG_URL)

    from db.session import dispose_engine

    # Ensure any previously cached app engine (e.g. pointing to krikbuzz_demo) is torn down first.
    await dispose_engine()

    monkeypatch.setenv("DATABASE_URL", _sync_url(TEST_PG_URL))
    monkeypatch.setenv("ASYNC_DATABASE_URL", _async_url(TEST_PG_URL))
    monkeypatch.setenv("SECRET_KEY", "pg-integration-test-secret-minimum-32-chars!!")
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("DEMO_SIMULATOR_ENABLED", "false")

    # Verify Alembic upgrade head strictly against krikbuzz_test.
    # Intentionally do NOT call set_main_option("sqlalchemy.url", ...): configparser
    # rejects percent-encoded chars (e.g. %40) and leaks URLs in tracebacks.
    # alembic/env.py reads DATABASE_URL directly from os.environ (set above).
    alembic_cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.upgrade(alembic_cfg, "head")

    engine = create_async_engine(_async_url(TEST_PG_URL), pool_pre_ping=True)
    SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    # Confirm active engine is connected to krikbuzz_test ONLY
    async with engine.connect() as conn:
        active_db = (await conn.execute(text("SELECT current_database()"))).scalar()
    if active_db != EXPECTED_TEST_DB:
        await engine.dispose()
        raise RuntimeError(f"Expected active DB '{EXPECTED_TEST_DB}', got '{active_db}'.")

    # Route background commentary tasks to the test SessionLocal (never a stale app engine)
    monkeypatch.setattr("services.commentary.get_session_factory", lambda: SessionLocal)

    from db.session import get_db
    from main import app
    from services.commentary import _background_tasks

    async def override_db():
        async with SessionLocal() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client, engine, SessionLocal

    # Drain any pending commentary tasks created on this loop before disposing test engine
    loop = asyncio.get_running_loop()
    pending = [t for t in list(_background_tasks) if t.get_loop() is loop and not t.done()]
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)

    app.dependency_overrides.clear()
    await engine.dispose()
    await dispose_engine()


async def test_pg_health_schema_auth_predictions_chat_and_advisory_lock(pg_client):
    client, engine, SessionLocal = pg_client

    # 1. Health endpoints
    assert (await client.get("/api/health")).json() == {"status": "ok"}
    assert (await client.get("/api/health/db")).status_code == 200

    # 2. Verify all 12 tables exist in PostgreSQL
    async with engine.connect() as conn:
        tables = await conn.run_sync(lambda sc: set(inspect(sc).get_table_names()))
    expected_tables = {
        "users", "teams", "players", "team_players", "matches", "match_players",
        "innings", "match_progress", "ball_events", "predictions", "chat_messages", "ball_commentary",
    }
    assert expected_tables.issubset(tables)

    # 3. Verify PostgreSQL advisory lock acquisition/release works
    async with engine.connect() as conn:
        got = bool((await conn.execute(text("SELECT pg_try_advisory_lock(733142099)"))).scalar())
        assert got is True
        await conn.execute(text("SELECT pg_advisory_unlock(733142099)"))

    # 4. Signup + login + demo match + balls + analytics + leaderboard + chat
    import uuid
    email = f"pgfan-{uuid.uuid4().hex[:8]}@example.com"
    su = await client.post("/api/auth/signup", json={"name": "PG Fan", "email": email, "password": "StrongPassword123!"})
    assert su.status_code == 201
    token = su.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    li = await client.post("/api/auth/login", json={"email": email, "password": "StrongPassword123!"})
    assert li.status_code == 200

    from services.simulator import ensure_demo_match, generate_next_demo_ball
    async with SessionLocal() as db:
        demo = await ensure_demo_match(db, overs=2)
        await generate_next_demo_ball(db, demo.id, outcome_override={"runs": 4})

    matches = await client.get("/api/matches")
    assert matches.status_code == 200 and any(m["slug"] == "demo" for m in matches.json())

    balls = await client.get("/api/matches/demo/balls?since=0")
    assert balls.status_code == 200 and len(balls.json()["balls"]) >= 1

    # Concurrent duplicate prediction check -> exactly one 201, one 409
    # Pick an actually OPEN target (innings, over) because krikbuzz_test persists across runs.
    pred_innings, pred_over = None, None
    for cand_inn, cand_ov in ((2, 0), (2, 1), (1, 1)):
        st_res = await client.get(
            f"/api/matches/{demo.id}/predictions/status?innings={cand_inn}&over={cand_ov}",
            headers=headers,
        )
        if st_res.status_code == 200 and st_res.json().get("is_open"):
            pred_innings, pred_over = cand_inn, cand_ov
            break
    if pred_innings is None:
        # Demo match in krikbuzz_test reached its final over across repeated runs; start a fresh match row
        from db.models import Match, MatchState, MatchStatus
        async with SessionLocal() as db:
            m = await db.get(Match, demo.id)
            if m is not None:
                m.status = MatchStatus.completed
                m.state = MatchState.completed
                m.slug = f"demo-archived-{uuid.uuid4().hex[:6]}"
                await db.commit()
            demo = await ensure_demo_match(db, overs=2)
            await generate_next_demo_ball(db, demo.id, outcome_override={"runs": 4})
        pred_innings, pred_over = 2, 0

    r1, r2 = await asyncio.gather(
        client.post(f"/api/matches/{demo.id}/predictions", json={"innings": pred_innings, "over": pred_over, "bucket": "6-10"}, headers=headers),
        client.post(f"/api/matches/{demo.id}/predictions", json={"innings": pred_innings, "over": pred_over, "bucket": "6-10"}, headers=headers),
    )
    assert sorted([r1.status_code, r2.status_code]) == [201, 409]

    # Chat persistence & moderation non-persistence on PostgreSQL (krikbuzz_test only)
    chat = await client.post("/api/matches/demo/chat", json={"text": "Great four on PostgreSQL!"}, headers=headers)
    assert chat.status_code == 201

    bad1 = await client.post("/api/matches/demo/chat", json={"text": "you are a stupid idiot"}, headers=headers)
    assert bad1.status_code == 422
    bad2 = await client.post("/api/matches/demo/chat", json={"text": "you are a fucking idiot"}, headers=headers)
    assert bad2.status_code == 422

    from db.models import ChatMessage
    async with SessionLocal() as db:
        bad_rows = (
            await db.execute(
                select(ChatMessage).where(
                    ChatMessage.text.in_(["you are a stupid idiot", "you are a fucking idiot"])
                )
            )
        ).scalars().all()
        assert bad_rows == []

    # Analytics & stats endpoints
    assert (await client.get("/api/matches/demo/analytics")).status_code == 200
    assert (await client.get("/api/matches/demo/players/stats?innings=1")).status_code == 200
    assert (await client.get("/api/matches/demo/win-probability")).status_code == 200
    assert (await client.get("/api/matches/demo/commentary")).status_code == 200
    assert (await client.get("/api/matches/demo/leaderboard")).status_code == 200

    # Real-match global leaderboard on PostgreSQL (guards against SELECT DISTINCT on JSON columns)
    rlb = await client.get("/api/live/leaderboard")
    assert rlb.status_code == 200 and rlb.json()["source"] == "real"
    assert isinstance(rlb.json()["leaderboard"], list)

    # Verify demo match exists directly in PostgreSQL
    from db.models import Match
    async with SessionLocal() as db:
        assert (await db.execute(select(Match).where(Match.slug == "demo"))).scalar_one_or_none() is not None
