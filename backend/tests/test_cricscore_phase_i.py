"""Phase I mocked unit & API tests for CricketData `cricScore` integration.

Strictly mocked httpx transport — NEVER calls the live CricketData API or consumes quota.
"""

from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ["SECRET_KEY"] = "test-only-krikbuzz-phasei-secret-at-least-32-chars!"
os.environ["ENVIRONMENT"] = "development"
os.environ["DEMO_SIMULATOR_ENABLED"] = "false"

from api import live_matches as live_api
from api.live_matches import get_cricketdata_client
from db.models import Base, ExternalMatch, ProviderUsageLog
from db.session import get_db
from main import app
from services.cricketdata_client import (
    CricketDataClient,
    CricketDataInvalidResponseError,
)
from services.external_matches_service import (
    normalize_cricscore_status,
    normalize_match_type,
    parse_bracketed_team,
    parse_cricscore_item,
    parse_cricscore_score_text,
    upsert_cricscore_matches,
    upsert_external_matches,
)
from services.simulator import ensure_demo_match

FAKE_KEY = "phasei-secret-apikey-MUST-NOT-LEAK"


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
async def phasei_env(monkeypatch):
    monkeypatch.setenv("CRICKETDATA_ENABLED", "true")
    monkeypatch.setenv("CRICKETDATA_API_KEY", FAKE_KEY)
    monkeypatch.setenv("CRICKETDATA_LIST_TTL_SECONDS", "600")
    monkeypatch.setenv("CRICKETDATA_DAILY_SOFT_LIMIT", "85")
    monkeypatch.setenv("CRICKETDATA_ACCOUNT_QUOTA_RESERVE", "10")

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


def test_cricscore_parsing_helpers():
    # Bracketed team names & malformed edges
    assert parse_bracketed_team("Australia [AUS]") == ("Australia", "AUS")
    assert parse_bracketed_team("India Women [INDW]") == ("India Women", "INDW")
    assert parse_bracketed_team("Andhra Warriors") == ("Andhra Warriors", None)
    assert parse_bracketed_team("Malformed [UNCLOSED") == ("Malformed [UNCLOSED", None)
    assert parse_bracketed_team("Team []") == ("Team", None)
    assert parse_bracketed_team("") == (None, None)

    # Match types (empty never fabricated)
    assert normalize_match_type("ODI") == "odi"
    assert normalize_match_type("t20i") == "t20"
    assert normalize_match_type("Test") == "test"
    assert normalize_match_type("") is None
    assert normalize_match_type(None) is None

    # Score text parsing (empty = [], never 0/0; Test multi-innings supported)
    assert parse_cricscore_score_text("Australia", "") == []
    assert parse_cricscore_score_text("Australia", "214/7 (68.1)") == [
        {"r": 214, "w": 7, "o": 68.1, "inning": "Australia Inning 1"}
    ]
    assert parse_cricscore_score_text("South Africa", "247 all out (75.4)") == [
        {"r": 247, "w": 10, "o": 75.4, "inning": "South Africa Inning 1"}
    ]
    assert parse_cricscore_score_text("England", "320/10 (90) & 145/4 (42.2)") == [
        {"r": 320, "w": 10, "o": 90.0, "inning": "England Inning 1"},
        {"r": 145, "w": 4, "o": 42.2, "inning": "England Inning 2"},
    ]
    assert parse_cricscore_score_text("Team X", "TBD") == []

    # Status mapping + live "won the toss" safeguard
    assert normalize_cricscore_status("live", "Day 2: 2nd Session - New Zealand opt to bowl") == ("live", True, False)
    assert normalize_cricscore_status("live", "Australia won the toss and opted to bat") == ("live", True, False)
    assert normalize_cricscore_status("live", "India need 24 runs to win") == ("live", True, False)
    assert normalize_cricscore_status("fixture", "Match starts at Jan 02, 08:15 GMT") == ("upcoming", False, False)
    assert normalize_cricscore_status("result", "New Zealand Women won by 5 wkts") == ("completed", True, True)
    assert normalize_cricscore_status("live", "India won by 5 wkts") == ("completed", True, True)

    parsed = parse_cricscore_item(
        {
            "id": "aus-nz-test",
            "apikey": FAKE_KEY,
            "ms": "live",
            "matchType": "test",
            "dateTimeGMT": "2026-12-26T11:30:00",
            "t1": "Australia [AUS]",
            "t2": "New Zealand [NZ]",
            "t1s": "214/7 (68.1)",
            "t2s": "",
            "status": "Day 2: 2nd Session - New Zealand opt to bowl",
            "series": "New Zealand tour of Australia, 2026-27",
            "t1img": "https://example.com/aus.png",
        }
    )
    assert parsed is not None
    assert parsed["name"] == "Australia vs New Zealand, New Zealand tour of Australia, 2026-27"
    assert parsed["teams_json"] == ["Australia", "New Zealand"]
    assert parsed["team_info_json"][0]["shortname"] == "AUS"
    assert len(parsed["score_json"]) == 1
    assert FAKE_KEY not in str(parsed)


async def test_cricscore_client_and_validation():
    calls = 0

    def handler(req: httpx.Request):
        nonlocal calls
        calls += 1
        assert req.url.path.endswith("/cricScore")
        if calls == 1:
            return httpx.Response(
                200,
                json={"apikey": FAKE_KEY, "status": "success", "data": [{"id": "1", "apikey": FAKE_KEY}]},
            )
        return httpx.Response(200, json={"status": "success", "data": "not-a-list"})

    client = CricketDataClient(api_key=FAKE_KEY, enabled=True, transport=httpx.MockTransport(handler))
    res = await client.cric_score()
    assert FAKE_KEY not in str(res)
    assert res["data"] == [{"id": "1"}]

    with pytest.raises(CricketDataInvalidResponseError):
        await client.cric_score()
    assert calls == 2


async def test_non_destructive_merge_over_richer_current_matches(phasei_env):
    _, sf = phasei_env
    richer_score = [{"r": 88, "w": 6, "o": 9, "inning": "UP Kings Inning 1"}]
    async with sf() as db:
        await upsert_external_matches(
            db,
            [
                {
                    "id": "overlap-1",
                    "name": "UP Kings vs Real Challengers Bengaluru, Qualifier 1",
                    "series_id": "ser-rich-1",
                    "matchType": "t20",
                    "status": "UP Kings won by 13 runs",
                    "venue": "Acharya Stadium, Bengaluru",
                    "dateTimeGMT": "2026-12-26T13:30:00",
                    "teams": ["UP Kings", "Real Challengers Bengaluru"],
                    "teamInfo": [{"name": "UP Kings", "shortname": "UK", "img": "https://img/uk.png"}],
                    "score": richer_score,
                    "fantasyEnabled": True,
                    "bbbEnabled": True,
                    "hasSquad": True,
                    "matchStarted": True,
                    "matchEnded": True,
                }
            ],
        )

        # Merge cricScore snapshot for the same ID (even with missing venue/flags/matchType)
        await upsert_cricscore_matches(
            db,
            [
                {
                    "id": "overlap-1",
                    "apikey": FAKE_KEY,
                    "ms": "live",  # Must NOT downgrade an ended match!
                    "matchType": "",
                    "dateTimeGMT": "2026-12-26T13:30:00",
                    "t1": "UP Kings [UPK]",
                    "t2": "Real Challengers Bengaluru [RCB]",
                    "t1s": "88/6 (9)",
                    "t2s": "75/8 (9)",
                    "status": "Stale status",
                    "series": "ISCL 2026",
                },
                {
                    "id": "overlap-1",  # duplicate inside same batch
                    "ms": "result",
                    "t1": "UP Kings",
                    "t2": "Real Challengers Bengaluru",
                },
            ],
        )

        rows = (await db.execute(select(ExternalMatch))).scalars().all()
        assert len(rows) == 1
        row = rows[0]
        assert row.name == "UP Kings vs Real Challengers Bengaluru, Qualifier 1"
        assert row.series_id == "ser-rich-1"
        assert row.venue == "Acharya Stadium, Bengaluru"
        assert row.match_type == "t20"
        assert row.fantasy_enabled is True
        assert row.bbb_enabled is True
        assert row.has_squad is True
        assert row.match_ended is True
        assert row.normalized_status == "completed"
        assert row.score_json == richer_score
        # Original currentMatches payload preserved + cricscore_snapshot stored safely
        assert row.raw_payload is not None
        assert row.raw_payload["venue"] == "Acharya Stadium, Bengaluru"
        assert row.raw_payload["cricscore_snapshot"]["t2s"] == "75/8 (9)"
        assert FAKE_KEY not in str(row.raw_payload)


async def test_api_cricscore_quota_reserve_single_flight_and_stale_fallback(phasei_env):
    client, sf = phasei_env
    calls = 0
    mode = "ok"

    async def handler(req: httpx.Request):
        nonlocal calls
        calls += 1
        assert req.url.path.endswith("/cricScore")
        await asyncio.sleep(0.03)
        if mode == "fail":
            return httpx.Response(503, json={"status": "failure"})
        return httpx.Response(
            200,
            json={
                "apikey": FAKE_KEY,
                "status": "success",
                "info": {"hitsToday": 90, "hitsLimit": 100},  # At 10-hit reserve!
                "data": [
                    {
                        "id": "aus-nz-1",
                        "ms": "live",
                        "matchType": "test",
                        "dateTimeGMT": "2026-12-26T11:30:00",
                        "t1": "Australia [AUS]",
                        "t2": "New Zealand [NZ]",
                        "t1s": "214/7 (68.1)",
                        "t2s": "",
                        "status": "Australia won the toss and opted to bat",
                        "series": "New Zealand tour of Australia, 2026-27",
                    },
                    {
                        "id": "up-1",
                        "ms": "fixture",
                        "matchType": "t20",
                        "dateTimeGMT": "2027-01-02T08:15:00",
                        "t1": "Perth Scorchers [PRS]",
                        "t2": "Sydney Thunder [SYT]",
                        "t1s": "",
                        "t2s": "",
                        "status": "Match starts at Jan 02, 08:15 GMT",
                        "series": "Big Bash League 2026-27",
                    },
                    {
                        "id": "done-1",
                        "ms": "result",
                        "matchType": "",
                        "dateTimeGMT": "2026-12-25T10:00:00",
                        "t1": "Team A",
                        "t2": "Team B",
                        "t1s": "140/6 (20)",
                        "t2s": "141/3 (18)",
                        "status": "Team B won by 7 wkts",
                        "series": "Friendly Series",
                    },
                ],
            },
        )

    app.dependency_overrides[get_cricketdata_client] = lambda: CricketDataClient(
        api_key=FAKE_KEY, enabled=True, transport=httpx.MockTransport(handler)
    )

    # 5 concurrent requests trigger exactly 1 cricScore call
    results = await asyncio.gather(*[client.get("/api/live/matches?status=all") for _ in range(5)])
    assert all(r.status_code == 200 for r in results)
    assert calls == 1
    body = results[0].json()
    assert FAKE_KEY not in str(body)
    assert [m["external_id"] for m in body["matches"]] == ["aus-nz-1", "up-1", "done-1"]
    assert body["matches"][0]["normalized_status"] == "live"
    assert body["matches"][0]["teams"] == ["Australia", "New Zealand"]
    assert body["matches"][2]["match_type"] is None
    assert all(m["external_id"] != "demo" for m in body["matches"])

    # Expire cache -> account-wide reserve (90/100, reserve=10) blocks outbound refresh!
    async with sf() as db:
        for row in (await db.execute(select(ExternalMatch))).scalars().all():
            row.last_synced_at = datetime.now(timezone.utc) - timedelta(hours=1)
        await db.commit()

    r_res = await client.get("/api/live/matches?status=all")
    assert r_res.status_code == 200
    assert r_res.json()["stale"] is True
    assert r_res.json()["quota_exhausted"] is True
    assert calls == 1

    # Reset account-wide observation & simulate outage -> stale cache served cleanly
    live_api.reset_account_quota_state()
    mode = "fail"
    r_stale = await client.get("/api/live/matches?status=all")
    assert r_stale.status_code == 200
    assert r_stale.json()["stale"] is True
    assert r_stale.json()["total"] == 3
    assert calls == 2

    # App-level soft limit still recorded accurately
    async with sf() as db:
        log = (await db.execute(select(ProviderUsageLog))).scalar_one()
        assert log.hits_count == 1
