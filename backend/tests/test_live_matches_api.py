"""Phase B mocked API tests for `/api/live/*` real cricket match endpoints.

Strictly mocked httpx transport — NEVER calls the real CricketData API or invents live data.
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

os.environ["SECRET_KEY"] = "test-only-krikbuzz-phaseb-secret-at-least-32-chars!"
os.environ["ENVIRONMENT"] = "development"
os.environ["DEMO_SIMULATOR_ENABLED"] = "false"

from api import live_matches as live_api
from api.live_matches import get_cricketdata_client
from db.models import Base, ExternalMatch, ProviderUsageLog
from db.session import get_db
from main import app
from services.cricketdata_client import CricketDataClient
from services.simulator import ensure_demo_match

FAKE_KEY = "phaseb-secret-apikey-NEVER-EXPOSE"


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
async def live_env(monkeypatch):
    monkeypatch.setenv("CRICKETDATA_ENABLED", "true")
    monkeypatch.setenv("CRICKETDATA_API_KEY", FAKE_KEY)
    monkeypatch.setenv("CRICKETDATA_LIST_TTL_SECONDS", "300")
    monkeypatch.setenv("CRICKETDATA_MATCH_TTL_SECONDS", "120")
    monkeypatch.setenv("CRICKETDATA_SCORECARD_TTL_SECONDS", "180")
    monkeypatch.setenv("CRICKETDATA_DAILY_SOFT_LIMIT", "85")

    live_api.reset_account_quota_state()
    live_api._match_locks.clear()
    live_api._scorecard_locks.clear()

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def sf():
        return _AsyncSessionShim(SessionLocal())

    # Seed internal demo match to prove /api/live/matches NEVER mixes demo matches
    async with sf() as db:
        await ensure_demo_match(db, overs=5)

    async def override_db():
        async with sf() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client, sf

    app.dependency_overrides.clear()
    live_api.reset_account_quota_state()
    live_api._match_locks.clear()
    live_api._scorecard_locks.clear()
    engine.dispose()


def _sample_provider_matches():
    return [
        {
            "id": "ext-live-1",
            "apikey": FAKE_KEY,
            "ms": "live",
            "matchType": "odi",
            "status": "India opt to bat",
            "dateTimeGMT": "2026-12-26T04:00:00",
            "t1": "India [IND]",
            "t2": "Australia [AUS]",
            "t1s": "120/2 (18.4)",
            "t2s": "",
            "series": "Australia tour of India, 2026",
        },
        {
            "id": "ext-up-1",
            "ms": "fixture",
            "matchType": "t20",
            "status": "Match not started",
            "dateTimeGMT": "2026-12-27T18:00:00",
            "t1": "England [ENG]",
            "t2": "South Africa [RSA]",
            "t1s": "",
            "t2s": "",
            "series": "South Africa tour of England, 2026",
        },
        {
            "id": "ext-done-1",
            "ms": "result",
            "matchType": "odi",
            "status": "New Zealand won by 4 wickets",
            "dateTimeGMT": "2026-12-25T09:00:00",
            "t1": "Pakistan [PAK]",
            "t2": "New Zealand [NZ]",
            "t1s": "240/8 (50)",
            "t2s": "241/6 (48.2)",
            "series": "New Zealand tour of Pakistan, 2026",
        },
    ]


async def test_live_matches_filters_pagination_cache_and_demo_isolation(live_env):
    client, _ = live_env
    calls = 0

    def handler(req: httpx.Request):
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"apikey": FAKE_KEY, "status": "success", "data": _sample_provider_matches()})

    app.dependency_overrides[get_cricketdata_client] = lambda: CricketDataClient(
        api_key=FAKE_KEY, enabled=True, transport=httpx.MockTransport(handler)
    )

    # Unauthenticated read-only access works & never exposes apikey or demo match
    r_all = await client.get("/api/live/matches?status=all&offset=0&limit=2")
    assert r_all.status_code == 200
    body = r_all.json()
    assert FAKE_KEY not in str(body)
    assert body["source"] == "real"
    assert body["total"] == 3
    assert len(body["matches"]) == 2
    assert all(m["external_id"] != "demo" for m in body["matches"])
    assert calls == 1

    # Second call hits cache (0 extra provider calls)
    r_live = await client.get("/api/live/matches?status=live")
    assert r_live.status_code == 200
    assert r_live.json()["total"] == 1
    assert r_live.json()["matches"][0]["external_id"] == "ext-live-1"
    assert calls == 1

    # Upcoming & completed filters
    assert (await client.get("/api/live/matches?status=upcoming")).json()["total"] == 1
    assert (await client.get("/api/live/matches?status=completed")).json()["total"] == 1

    # Invalid filter rejected with 422
    assert (await client.get("/api/live/matches?status=invalid")).status_code == 422

    # Status endpoint reports usage & never leaks key
    st = await client.get("/api/live/status")
    assert st.status_code == 200
    sb = st.json()
    assert FAKE_KEY not in str(sb)
    assert sb["daily_hits_used"] == 1
    assert sb["remaining_soft_quota"] == 84
    assert sb["cached_matches_count"] == 3
    assert sb["cache_fresh"] is True


async def test_concurrent_single_flight_and_cache_expiry_and_quota_limit(live_env):
    client, sf = live_env
    calls = 0

    async def slow_handler(req: httpx.Request):
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.05)
        return httpx.Response(200, json={"apikey": FAKE_KEY, "status": "success", "data": _sample_provider_matches()})

    app.dependency_overrides[get_cricketdata_client] = lambda: CricketDataClient(
        api_key=FAKE_KEY, enabled=True, transport=httpx.MockTransport(slow_handler)
    )

    # 5 concurrent requests trigger exactly 1 upstream provider call
    results = await asyncio.gather(*[client.get("/api/live/matches") for _ in range(5)])
    assert all(r.status_code == 200 for r in results)
    assert calls == 1

    # Force cache expiry -> triggers exactly 1 refresh
    async with sf() as db:
        rows = (await db.execute(select(ExternalMatch))).scalars().all()
        old = datetime.now(timezone.utc) - timedelta(minutes=15)
        for row in rows:
            row.last_synced_at = old
        await db.commit()

    r_ref = await client.get("/api/live/matches")
    assert r_ref.status_code == 200
    assert calls == 2

    # Exhaust daily soft quota (85) -> serves stale cache with 0 outbound calls
    async with sf() as db:
        rows = (await db.execute(select(ExternalMatch))).scalars().all()
        old = datetime.now(timezone.utc) - timedelta(minutes=15)
        for row in rows:
            row.last_synced_at = old
        log = (await db.execute(select(ProviderUsageLog))).scalar_one()
        log.hits_count = 85
        await db.commit()

    r_q = await client.get("/api/live/matches")
    assert r_q.status_code == 200
    assert r_q.json()["stale"] is True
    assert r_q.json()["quota_exhausted"] is True
    assert calls == 2


async def test_match_detail_scorecard_unavailable_and_provider_failures(live_env):
    client, _ = live_env

    def handler(req: httpx.Request):
        if req.url.path.endswith("/match_info"):
            if req.url.params.get("id") == "missing-id":
                return httpx.Response(200, json={"status": "failure", "reason": "Match not found"})
            return httpx.Response(
                200,
                json={
                    "apikey": FAKE_KEY,
                    "status": "success",
                    "data": {
                        "id": "ext-1",
                        "apikey": FAKE_KEY,
                        "name": "India vs England",
                        "matchType": "t20",
                        "teams": ["India", "England"],
                        "matchStarted": True,
                        "matchEnded": False,
                        "tossWinner": "India",
                    },
                },
            )
        if req.url.path.endswith("/match_scorecard"):
            return httpx.Response(200, json={"apikey": FAKE_KEY, "status": "success", "data": {"scorecard": []}})
        return httpx.Response(503, json={"status": "failure"})

    app.dependency_overrides[get_cricketdata_client] = lambda: CricketDataClient(
        api_key=FAKE_KEY, enabled=True, transport=httpx.MockTransport(handler)
    )

    # Empty cache + provider 503 -> 502 (never fabricates matches)
    r_err = await client.get("/api/live/matches")
    assert r_err.status_code == 502

    # Missing external ID -> 404
    assert (await client.get("/api/live/matches/missing-id")).status_code == 404

    # Detail fetch caches match and exposes honest capabilities (no fake ball-by-ball)
    r_det = await client.get("/api/live/matches/ext-1")
    assert r_det.status_code == 200
    det = r_det.json()
    assert FAKE_KEY not in str(det)
    assert det["match"]["toss_winner"] == "India"
    assert det["capabilities"]["ball_by_ball"] is False
    assert det["capabilities"]["predictions"] is False

    # Empty scorecard returns available=False honestly
    r_sc = await client.get("/api/live/matches/ext-1/scorecard")
    assert r_sc.status_code == 200
    assert r_sc.json()["available"] is False
    assert r_sc.json()["scorecard"] is None
    assert FAKE_KEY not in str(r_sc.json())

    # Scorecard for uncached match -> 404
    assert (await client.get("/api/live/matches/does-not-exist/scorecard")).status_code == 404


async def test_live_matches_ordering_pagination_and_raw_score_preservation(live_env):
    """Phase F/I: LIVE -> UPCOMING -> COMPLETED (newest first) across pagination; raw DB payload intact."""
    client, sf = live_env
    original_score = [
        {"r": 88, "w": 6, "o": 9, "inning": "up kings Inning 1"},
        {"r": 75, "w": 8, "o": 9, "inning": "UP Kings,Real Challengers Bengaluru Inning 1"},
    ]
    from services.external_matches_service import upsert_external_matches

    async with sf() as db:
        await upsert_external_matches(
            db,
            [
                {
                    "id": "done-newer",
                    "name": "Completed Newer",
                    "matchType": "t20",
                    "status": "UP Kings won by 13 runs",
                    "dateTimeGMT": "2026-12-27T12:00:00",
                    "teams": ["UP Kings", "Real Challengers Bengaluru"],
                    "score": original_score,
                    "matchStarted": True,
                    "matchEnded": False,  # Provider delayed matchEnded flag
                }
            ],
        )

    fixtures = [
        {
            "id": "done-newer",
            "ms": "result",
            "matchType": "t20",
            "status": "UP Kings won by 13 runs",
            "dateTimeGMT": "2026-12-27T12:00:00",
            "t1": "UP Kings",
            "t2": "Real Challengers Bengaluru",
            "t1s": "88/6 (9)",
            "t2s": "75/8 (9)",
            "series": "ISCL 2026",
        },
        {
            "id": "done-older",
            "ms": "result",
            "matchType": "t20",
            "status": "Team A won by 5 wkts",
            "dateTimeGMT": "2026-12-25T10:00:00",
            "t1": "Team A",
            "t2": "Team B",
            "series": "Friendly",
        },
        {
            "id": "upcoming-mid",
            "ms": "fixture",
            "matchType": "odi",
            "status": "Match not started",
            "dateTimeGMT": "2026-12-26T08:00:00",
            "t1": "Team C",
            "t2": "Team D",
            "series": "Friendly",
        },
        {
            "id": "live-oldest-start",
            "ms": "live",
            "matchType": "test",
            "status": "Day 3: Tea - Team E lead by 40 runs",
            "dateTimeGMT": "2026-12-24T04:00:00",
            "t1": "Team E",
            "t2": "Team F",
            "series": "Test Series",
        },
        {
            "id": "done-no-date",
            "ms": "result",
            "matchType": "t20",
            "status": "No result",
            "t1": "Team G",
            "t2": "Team H",
            "series": "Friendly",
        },
    ]

    # Expire seeded row so list triggers one mocked cricScore fetch
    async with sf() as db:
        r = (await db.execute(select(ExternalMatch).where(ExternalMatch.external_id == "done-newer"))).scalar_one()
        r.last_synced_at = datetime.now(timezone.utc) - timedelta(hours=1)
        await db.commit()

    def handler(req: httpx.Request):
        return httpx.Response(200, json={"status": "success", "data": fixtures})

    app.dependency_overrides[get_cricketdata_client] = lambda: CricketDataClient(
        api_key=FAKE_KEY, enabled=True, transport=httpx.MockTransport(handler)
    )

    page1 = await client.get("/api/live/matches?status=all&offset=0&limit=2")
    assert page1.status_code == 200
    assert page1.json()["total"] == 5
    assert [m["external_id"] for m in page1.json()["matches"]] == [
        "live-oldest-start",
        "upcoming-mid",
    ]

    page2 = await client.get("/api/live/matches?status=all&offset=2&limit=3")
    assert page2.status_code == 200
    assert [m["external_id"] for m in page2.json()["matches"]] == [
        "done-newer",
        "done-older",
        "done-no-date",
    ]
    assert page2.json()["matches"][0]["normalized_status"] == "completed"
    assert page2.json()["matches"][0]["status_text"] == "UP Kings won by 13 runs"

    # Original provider score labels preserved untouched in PostgreSQL/SQLite cache
    async with sf() as db:
        row = (
            await db.execute(select(ExternalMatch).where(ExternalMatch.external_id == "done-newer"))
        ).scalar_one()
        assert row.score_json == original_score
        assert row.normalized_status == "completed"


async def test_current_matches_bounded_paginator_dedup_and_caps(live_env):
    """Phase K1.5: fetches all pages up to info.totalRows with dedup, max_pages & quota caps."""
    _, sf = live_env
    requested_offsets: list[int] = []

    def handler(req: httpx.Request):
        off = int(req.url.params.get("offset", "0"))
        requested_offsets.append(off)
        if off == 0:
            return httpx.Response(
                200,
                json={
                    "status": "success",
                    "info": {"totalRows": 55},
                    "data": [{"id": f"m-{i}", "name": f"Match {i}", "matchStarted": False, "matchEnded": False} for i in range(25)],
                },
            )
        if off == 25:
            # Include overlapping ID m-24 to prove deduplication across pages
            return httpx.Response(
                200,
                json={
                    "status": "success",
                    "info": {"totalRows": 55},
                    "data": [{"id": f"m-{i}", "name": f"Match {i}", "matchStarted": False, "matchEnded": False} for i in range(24, 49)],
                },
            )
        return httpx.Response(
            200,
            json={
                "status": "success",
                "info": {"totalRows": 55},
                "data": [{"id": f"m-{i}", "name": f"Match {i}", "matchStarted": True, "matchEnded": True} for i in range(49, 55)],
            },
        )

    from services.external_matches_service import fetch_all_current_matches_pages

    client = CricketDataClient(api_key=FAKE_KEY, enabled=True, transport=httpx.MockTransport(handler))
    async with sf() as db:
        summary = await fetch_all_current_matches_pages(db, client, max_pages=5)
        assert summary["pages_fetched"] == 3
        assert summary["unique_items"] == 55
        assert summary["total_rows_reported"] == 55
        assert summary["truncated_by_limit"] is False
        assert requested_offsets == [0, 25, 50]
        count = len((await db.execute(select(ExternalMatch))).scalars().all())
        assert count == 55

        # max_pages cap stops early safely
        summary_cap = await fetch_all_current_matches_pages(db, client, max_pages=1)
        assert summary_cap["pages_fetched"] == 1
        assert summary_cap["truncated_by_limit"] is True


async def test_scorecard_isolation_and_consistent_provider_disabled_status(live_env, monkeypatch):
    """Phase K1.5: scorecards isolated per external_id; provider_disabled reported consistently."""
    client, sf = live_env
    from services.external_matches_service import upsert_external_matches, upsert_external_scorecard

    async with sf() as db:
        saved = await upsert_external_matches(
            db,
            [
                {
                    "id": "match-a",
                    "name": "Team A vs Team B",
                    "matchType": "test",
                    "matchStarted": True,
                    "matchEnded": False,
                    "status": "Day 2",
                },
                {
                    "id": "match-b",
                    "name": "Team C vs Team D",
                    "matchType": "t20",
                    "matchStarted": True,
                    "matchEnded": True,
                    "status": "Team C won by 10 runs",
                },
            ],
        )
        await upsert_external_scorecard(
            db,
            saved[0],
            {"scorecard": [{"inning": "Team A Inning 1", "batting": [{"batsman": {"name": "Batter A"}, "r": 50}]}]},
        )

    # Disable provider (simulates runtime CRICKETDATA_ENABLED=false)
    monkeypatch.setenv("CRICKETDATA_ENABLED", "false")
    app.dependency_overrides[get_cricketdata_client] = lambda: CricketDataClient(
        api_key=FAKE_KEY, enabled=False
    )

    r_list = await client.get("/api/live/matches?status=all")
    assert r_list.status_code == 200
    assert r_list.json()["provider_status"] == "provider_disabled"
    assert r_list.json()["provider_enabled"] is False
    assert r_list.json()["total"] == 2

    # Match A returns its OWN cached scorecard + consistent provider_disabled status
    r_det_a = await client.get("/api/live/matches/match-a")
    assert r_det_a.status_code == 200
    assert r_det_a.json()["provider_status"] == "provider_disabled"
    assert r_det_a.json()["provider_enabled"] is False
    r_sc_a = await client.get("/api/live/matches/match-a/scorecard")
    assert r_sc_a.status_code == 200
    assert r_sc_a.json()["available"] is True
    assert r_sc_a.json()["external_id"] == "match-a"
    assert r_sc_a.json()["provider_status"] == "provider_disabled"
    assert "Batter A" in str(r_sc_a.json()["scorecard"])

    # Match B (ended, no scorecard) NEVER receives Match A's scorecard AND reports provider_disabled consistently
    r_det_b = await client.get("/api/live/matches/match-b")
    assert r_det_b.status_code == 200
    assert r_det_b.json()["provider_status"] == "provider_disabled"
    assert r_det_b.json()["provider_enabled"] is False
    r_sc_b = await client.get("/api/live/matches/match-b/scorecard")
    assert r_sc_b.status_code == 200
    assert r_sc_b.json()["available"] is False
    assert r_sc_b.json()["scorecard"] is None
    assert r_sc_b.json()["external_id"] == "match-b"
    assert r_sc_b.json()["provider_status"] == "provider_disabled"
