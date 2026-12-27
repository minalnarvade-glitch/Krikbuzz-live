"""Global CricketData timeout, cooldown, and cache-preservation tests.

Covers ALL real match states: LIVE, UPCOMING, COMPLETED, and uncached matches.
Strictly mocked httpx transport — ZERO live CricketData API calls.
"""

from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ["SECRET_KEY"] = "test-only-krikbuzz-timeout-secret-min-32-chars!!"
os.environ["ENVIRONMENT"] = "development"
os.environ["DEMO_SIMULATOR_ENABLED"] = "false"

from api import live_matches as live_api
from api.live_matches import get_cricketdata_client
from db.models import Base, ExternalMatch
from db.session import get_db
from main import app
from services.cricketdata_client import CricketDataClient
from services.external_matches_service import upsert_external_matches, upsert_external_scorecard

FAKE_KEY = "timeout-test-key-NEVER-EXPOSE"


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
async def timeout_env(monkeypatch):
    monkeypatch.setenv("CRICKETDATA_ENABLED", "true")
    monkeypatch.setenv("CRICKETDATA_API_KEY", FAKE_KEY)
    monkeypatch.setenv("CRICKETDATA_LIST_TTL_SECONDS", "300")
    monkeypatch.setenv("CRICKETDATA_MATCH_TTL_SECONDS", "120")
    monkeypatch.setenv("CRICKETDATA_SCORECARD_TTL_SECONDS", "180")
    monkeypatch.setenv("CRICKETDATA_DAILY_SOFT_LIMIT", "85")
    monkeypatch.setenv("CRICKETDATA_COOLDOWN_BASE_SECONDS", "30")
    monkeypatch.setenv("CRICKETDATA_COOLDOWN_MAX_SECONDS", "120")

    live_api.reset_account_quota_state()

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

    app.dependency_overrides.clear()
    live_api.reset_account_quota_state()
    engine.dispose()


async def _seed_all_match_types(sf):
    stale_ts = datetime.now(timezone.utc) - timedelta(hours=1)
    async with sf() as db:
        saved = await upsert_external_matches(
            db,
            [
                {
                    "id": "live-match-a",
                    "name": "India vs Australia, 2nd Test",
                    "matchType": "test",
                    "status": "Day 2: India trail by 40 runs",
                    "venue": "MCG",
                    "teams": ["India", "Australia"],
                    "score": [{"r": 180, "w": 4, "o": 52.0, "inning": "India Inning 1"}],
                    "matchStarted": True,
                    "matchEnded": False,
                },
                {
                    "id": "live-match-b",
                    "name": "England vs South Africa, 1st T20I",
                    "matchType": "t20",
                    "status": "England opt to bat",
                    "venue": "Lord's",
                    "teams": ["England", "South Africa"],
                    "score": [{"r": 95, "w": 2, "o": 11.3, "inning": "England Inning 1"}],
                    "matchStarted": True,
                    "matchEnded": False,
                },
                {
                    "id": "upcoming-match-c",
                    "name": "Pakistan vs New Zealand, 3rd ODI",
                    "matchType": "odi",
                    "status": "Match not started",
                    "venue": "Lahore",
                    "teams": ["Pakistan", "New Zealand"],
                    "matchStarted": False,
                    "matchEnded": False,
                },
                {
                    "id": "completed-match-d",
                    "name": "Sri Lanka vs West Indies, 1st ODI",
                    "matchType": "odi",
                    "status": "Sri Lanka won by 5 wickets",
                    "venue": "Colombo",
                    "teams": ["Sri Lanka", "West Indies"],
                    "score": [
                        {"r": 240, "w": 8, "o": 50.0, "inning": "West Indies Inning 1"},
                        {"r": 241, "w": 5, "o": 47.4, "inning": "Sri Lanka Inning 1"},
                    ],
                    "matchStarted": True,
                    "matchEnded": True,
                },
            ],
        )
        # Attach valid scorecard strictly to live-match-a
        sc = await upsert_external_scorecard(
            db,
            saved[0],
            {"scorecard": [{"inning": "India Inning 1", "batting": [{"batsman": {"name": "Test Batter"}, "r": 72, "b": 110}]}]},
        )
        for m in saved:
            m.last_synced_at = stale_ts
        sc.fetched_at = stale_ts
        await db.commit()


async def test_live_upcoming_completed_timeout_preserves_cache_and_triggers_cooldown(timeout_env):
    client, sf = timeout_env
    await _seed_all_match_types(sf)

    calls = 0

    def timeout_handler(req: httpx.Request):
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("Simulated upstream timeout", request=req)

    app.dependency_overrides[get_cricketdata_client] = lambda: CricketDataClient(
        api_key=FAKE_KEY, enabled=True, transport=httpx.MockTransport(timeout_handler)
    )

    # 1. List timeout preserves ALL cached matches (LIVE, UPCOMING, COMPLETED) with timestamp + cooldown
    r_list = await client.get("/api/live/matches?status=all")
    assert r_list.status_code == 200
    b_list = r_list.json()
    assert b_list["total"] == 4
    assert b_list["stale"] is True
    assert b_list["provider_status"] == "provider_timeout"
    assert b_list["retry_after_seconds"] is not None and b_list["retry_after_seconds"] > 0
    assert b_list["last_successful_refresh"] is not None
    assert "showing cached data" in (b_list["message"] or "").lower()
    assert calls == 1

    # 2. Subsequent requests across DIFFERENT matches during cooldown make ZERO extra upstream calls
    r_a = await client.get("/api/live/matches/live-match-a")
    assert r_a.status_code == 200
    assert r_a.json()["provider_status"] == "provider_timeout"
    assert r_a.json()["match"]["normalized_status"] == "live"
    assert r_a.json()["match"]["score"][0]["r"] == 180
    assert calls == 1

    r_up = await client.get("/api/live/matches/upcoming-match-c")
    assert r_up.status_code == 200
    assert r_up.json()["provider_status"] == "provider_timeout"
    assert r_up.json()["match"]["normalized_status"] == "upcoming"
    assert calls == 1

    # 3. Completed match stays completed with intact score & zero upstream call
    r_done = await client.get("/api/live/matches/completed-match-d")
    assert r_done.status_code == 200
    assert r_done.json()["match"]["normalized_status"] == "completed"
    assert r_done.json()["match"]["score"][1]["r"] == 241
    assert calls == 1

    # 4. Scorecard timeout WITH cached scorecard preserves it intact; WITHOUT cached scorecard is honest unavailable
    r_sc_a = await client.get("/api/live/matches/live-match-a/scorecard")
    assert r_sc_a.status_code == 200
    assert r_sc_a.json()["available"] is True
    assert r_sc_a.json()["stale"] is True
    assert r_sc_a.json()["provider_status"] == "provider_timeout"
    assert r_sc_a.json()["scorecard"]["scorecard"][0]["batting"][0]["batsman"]["name"] == "Test Batter"
    assert calls == 1

    r_sc_b = await client.get("/api/live/matches/live-match-b/scorecard")
    assert r_sc_b.status_code == 200
    assert r_sc_b.json()["available"] is False
    assert r_sc_b.json()["provider_status"] == "provider_timeout"
    assert calls == 1

    # 5. Status endpoint reports active timeout cooldown clearly
    st = (await client.get("/api/live/status")).json()
    assert st["timeout_cooldown_active"] is True
    assert st["last_error_code"] == "provider_timeout"
    assert st["retry_after_seconds"] > 0


async def test_timeout_without_cache_returns_clear_unavailable_and_concurrent_dedup(timeout_env):
    client, _ = timeout_env
    calls = 0

    async def slow_timeout(req: httpx.Request):
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.05)
        raise httpx.ReadTimeout("Slow timeout", request=req)

    app.dependency_overrides[get_cricketdata_client] = lambda: CricketDataClient(
        api_key=FAKE_KEY, enabled=True, transport=httpx.MockTransport(slow_timeout)
    )

    # 5 concurrent requests on empty cache -> exactly 1 outbound call, all 504 with clear message
    results = await asyncio.gather(*[client.get("/api/live/matches") for _ in range(5)])
    assert all(r.status_code == 504 for r in results)
    assert all("no cached matches" in r.json()["detail"].lower() for r in results)
    assert calls == 1

    # Uncached match detail during cooldown -> 504 without calling provider again
    r_det = await client.get("/api/live/matches/uncached-xyz")
    assert r_det.status_code == 504
    assert "no cached data" in r_det.json()["detail"].lower()
    assert calls == 1


async def test_recovery_after_timeout_and_empty_payload_never_clobbers_cache(timeout_env):
    client, sf = timeout_env
    await _seed_all_match_types(sf)

    mode = {"fail": True}
    calls = 0

    def flaky_handler(req: httpx.Request):
        nonlocal calls
        calls += 1
        if mode["fail"]:
            raise httpx.ReadTimeout("Transient timeout", request=req)
        if req.url.path.endswith("/match_info"):
            return httpx.Response(
                200,
                json={
                    "status": "success",
                    "data": {
                        "id": "live-match-a",
                        "name": "India vs Australia, 2nd Test",
                        "matchType": "test",
                        "status": "Day 2: Tea",
                        "score": [],  # Empty score array must NEVER wipe cached 180/4!
                        "matchStarted": True,
                        "matchEnded": False,
                    },
                },
            )
        if req.url.path.endswith("/match_scorecard"):
            return httpx.Response(200, json={"status": "success", "data": {"scorecard": []}})
        return httpx.Response(
            200,
            json={
                "status": "success",
                "data": [
                    {
                        "id": "live-match-a",
                        "ms": "live",
                        "matchType": "test",
                        "status": "Day 2: India 210/5",
                        "t1": "India [IND]",
                        "t2": "Australia [AUS]",
                        "t1s": "210/5 (60)",
                    }
                ],
            },
        )

    app.dependency_overrides[get_cricketdata_client] = lambda: CricketDataClient(
        api_key=FAKE_KEY, enabled=True, transport=httpx.MockTransport(flaky_handler)
    )

    # First call times out and enters cooldown
    r_fail = await client.get("/api/live/matches/live-match-a")
    assert r_fail.status_code == 200
    assert r_fail.json()["provider_status"] == "provider_timeout"
    assert r_fail.json()["match"]["score"][0]["r"] == 180
    assert calls == 1

    # Simulate cooldown expiry & upstream recovery with empty score/scorecard payloads
    live_api._cooldown_state.clear()
    mode["fail"] = False

    r_ok = await client.get("/api/live/matches/live-match-a")
    assert r_ok.status_code == 200
    assert r_ok.json()["provider_status"] == "ok"
    assert r_ok.json()["from_cache"] is False
    assert r_ok.json()["match"]["status_text"] == "Day 2: Tea"
    # Valid cached score 180/4 MUST be preserved even though provider sent score: []
    assert r_ok.json()["match"]["score"][0]["r"] == 180
    assert calls == 2

    # Valid cached scorecard MUST be preserved even though provider sent scorecard: []
    r_sc = await client.get("/api/live/matches/live-match-a/scorecard")
    assert r_sc.status_code == 200
    assert r_sc.json()["available"] is True
    assert r_sc.json()["scorecard"]["scorecard"][0]["batting"][0]["batsman"]["name"] == "Test Batter"
    assert calls == 3

    # Cooldown is completely cleared after success
    st = (await client.get("/api/live/status")).json()
    assert st["timeout_cooldown_active"] is False

    # Confirm DB still holds valid score and match status
    async with sf() as db:
        row = (await db.execute(select(ExternalMatch).where(ExternalMatch.external_id == "live-match-a"))).scalar_one()
        assert row.score_json[0]["r"] == 180
        assert row.normalized_status == "live"
        assert row.has_scorecard is True


async def test_concurrent_same_match_requests_and_distinct_states(timeout_env, monkeypatch):
    """Verify concurrent detail/scorecard requests deduplicate to 1 call and states stay distinct."""
    client, sf = timeout_env
    await _seed_all_match_types(sf)

    calls = {"match_info": 0, "scorecard": 0}

    async def slow_timeout(req: httpx.Request):
        if req.url.path.endswith("/match_info"):
            calls["match_info"] += 1
        elif req.url.path.endswith("/match_scorecard"):
            calls["scorecard"] += 1
        await asyncio.sleep(0.05)
        raise httpx.ReadTimeout("Simulated match timeout", request=req)

    app.dependency_overrides[get_cricketdata_client] = lambda: CricketDataClient(
        api_key=FAKE_KEY, enabled=True, transport=httpx.MockTransport(slow_timeout)
    )

    # 1. Five concurrent detail requests for the SAME stale live match -> exactly 1 upstream call
    det_results = await asyncio.gather(*[client.get("/api/live/matches/live-match-a") for _ in range(5)])
    assert all(r.status_code == 200 for r in det_results)
    assert all(r.json()["provider_status"] == "provider_timeout" for r in det_results)
    assert all(r.json()["stale"] is True for r in det_results)
    assert all(r.json()["match"]["score"][0]["r"] == 180 for r in det_results)
    assert all(r.json()["match"]["normalized_status"] == "live" for r in det_results)
    assert calls["match_info"] == 1

    # 2. Five concurrent scorecard requests during global timeout cooldown -> 0 extra calls, cached scorecard intact
    sc_results = await asyncio.gather(*[client.get("/api/live/matches/live-match-a/scorecard") for _ in range(5)])
    assert all(r.status_code == 200 for r in sc_results)
    assert all(r.json()["available"] is True for r in sc_results)
    assert all(r.json()["provider_status"] == "provider_timeout" for r in sc_results)
    assert calls["scorecard"] == 0

    # 3. Clear cooldown and verify provider_disabled is DISTINCT from provider_timeout
    live_api.reset_account_quota_state()
    monkeypatch.setenv("CRICKETDATA_ENABLED", "false")
    r_dis = await client.get("/api/live/matches/live-match-a")
    assert r_dis.status_code == 200
    assert r_dis.json()["provider_status"] == "provider_disabled"
    assert r_dis.json()["provider_enabled"] is False
    assert r_dis.json()["stale"] is True
    assert r_dis.json()["match"]["score"][0]["r"] == 180
    assert calls["match_info"] == 1

    # 4. Re-enable & refresh -> fresh state (`stale=False`, `from_cache=False`, `provider_status="ok"`)
    monkeypatch.setenv("CRICKETDATA_ENABLED", "true")

    def ok_handler(req: httpx.Request):
        return httpx.Response(
            200,
            json={
                "status": "success",
                "data": {
                    "id": "live-match-a",
                    "name": "India vs Australia, 2nd Test",
                    "matchType": "test",
                    "status": "Day 2: India 192/4",
                    "score": [{"r": 192, "w": 4, "o": 56.0, "inning": "India Inning 1"}],
                    "matchStarted": True,
                    "matchEnded": False,
                },
            },
        )

    app.dependency_overrides[get_cricketdata_client] = lambda: CricketDataClient(
        api_key=FAKE_KEY, enabled=True, transport=httpx.MockTransport(ok_handler)
    )
    r_fresh = await client.get("/api/live/matches/live-match-a")
    assert r_fresh.status_code == 200
    assert r_fresh.json()["provider_status"] == "ok"
    assert r_fresh.json()["stale"] is False
    assert r_fresh.json()["from_cache"] is False
    assert r_fresh.json()["match"]["score"][0]["r"] == 192
    assert r_fresh.json()["match"]["last_synced_at"] is not None

    # 5. Subsequent call within TTL returns cached fresh (`from_cache=True`, `stale=False`, `provider_status="ok"`)
    r_cached = await client.get("/api/live/matches/live-match-a")
    assert r_cached.status_code == 200
    assert r_cached.json()["provider_status"] == "ok"
    assert r_cached.json()["stale"] is False
    assert r_cached.json()["from_cache"] is True

