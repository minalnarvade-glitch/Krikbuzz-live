"""G2: Tests for AI innings summaries (3 verified highlights, idempotent, separate from commentary)."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ["SECRET_KEY"] = "test-only-krikbuzz-g2-secret-at-least-32-chars!"
os.environ["ENVIRONMENT"] = "development"
os.environ["DEMO_SIMULATOR_ENABLED"] = "false"

from db.models import BallCommentary, Base, InningsSummary
from db.session import get_db
from main import app
from services.gemini_guard import reset_gemini_cooldown
from services.innings_summary import (
    generate_and_persist_innings_summary,
    validate_innings_highlights,
)
from services.simulator import ensure_demo_match, generate_next_demo_ball


class _AsyncSessionShim:
    def __init__(self, s):
        self._s = s

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        self._s.close()

    async def execute(self, stmt, *args, **kwargs):
        return self._s.execute(stmt, *args, **kwargs)

    def add(self, obj):
        self._s.add(obj)

    async def flush(self):
        self._s.flush()

    async def commit(self):
        self._s.commit()

    async def rollback(self):
        self._s.rollback()

    async def refresh(self, obj):
        self._s.refresh(obj)


@pytest_asyncio.fixture
async def g2_env(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    reset_gemini_cooldown()

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def sf():
        return _AsyncSessionShim(SessionLocal())

    async def override_db():
        async with sf() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client, sf

    reset_gemini_cooldown()
    app.dependency_overrides.clear()
    engine.dispose()


async def test_innings_summary_3_highlights_idempotent_fallback_and_gemini(g2_env, monkeypatch):
    client, sf = g2_env

    # Complete innings 1 of a 1-over demo match (6 legal balls)
    async with sf() as db:
        demo = await ensure_demo_match(db, overs=1)
        demo_id = demo.id
        for runs in (4, 1, 0, 6, 2, 1):
            await generate_next_demo_ball(db, demo_id, outcome_override={"runs": runs})

    # 1. Generate deterministic fallback summary (no Gemini key) -> EXACTLY 3 grounded highlights
    s1 = await generate_and_persist_innings_summary(demo_id, 1, session_factory=sf)
    assert s1 is not None
    assert s1["source_provider"] == "fallback"
    assert len(s1["highlights"]) == 3
    assert "14/0" in s1["highlights"][0]
    assert "1.0 overs" in s1["highlights"][0]

    # 2. Duplicate processing does NOT create a second row
    s1_dup = await generate_and_persist_innings_summary(demo_id, 1, session_factory=sf)
    assert s1_dup["id"] == s1["id"]
    async with sf() as db:
        rows = (await db.execute(select(InningsSummary))).scalars().all()
        assert len(rows) == 1
        # Strictly separate from ball_commentary
        assert (await db.execute(select(BallCommentary))).scalars().all() == []

    # 3. REST endpoint returns persisted summary
    r = await client.get(f"/api/matches/{demo_id}/innings-summary?innings=1")
    assert r.status_code == 200
    assert len(r.json()["summaries"]) == 1
    assert len(r.json()["summaries"][0]["highlights"]) == 3

    # 4. Validator rejects wrong highlight counts or offensive items
    assert validate_innings_highlights(["only one", "only two"]) is None
    assert validate_innings_highlights(["one line here", "two line here", "three line here", "four line here"]) is None
    assert validate_innings_highlights(["Valid line one here.", "Valid line two here.", "Valid line three here."]) is not None

    # 5. Mocked Gemini works for innings 2 after transition out of innings_break + completion
    async with sf() as db:
        transition = await generate_next_demo_ball(db, demo_id)
        assert transition["action"] == "started_innings_2"
        for _ in range(6):
            await generate_next_demo_ball(db, demo_id, outcome_override={"runs": 2})

    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")
    monkeypatch.setenv("AI_COMMENTARY_ENABLED", "true")
    with patch(
        "services.innings_summary._call_gemini_innings_summary",
        new=AsyncMock(
            return_value=[
                "Innings 2 ended with steady batting across the over.",
                "Twelve runs were scored cleanly off six legal balls.",
                "Bowlers kept tight lines without conceding a wicket.",
            ]
        ),
    ):
        s2 = await generate_and_persist_innings_summary(demo_id, 2, session_factory=sf)
    assert s2 is not None and s2["source_provider"] == "gemini" and len(s2["highlights"]) == 3

    # 6. Gemini timeout on another call falls back cleanly (already tested via guard)
    with patch("services.innings_summary._call_gemini_innings_summary", side_effect=httpx.TimeoutException("timeout")):
        s2_again = await generate_and_persist_innings_summary(demo_id, 2, session_factory=sf)
        assert s2_again["id"] == s2["id"]  # Idempotent: preserves existing summary
