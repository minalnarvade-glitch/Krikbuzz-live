"""Phase A unit tests — CricketData (CricAPI v1) client & additive cache schema.

Strictly mocked httpx transport — NEVER makes live provider calls or fabricates real data.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from db.models import Base, ExternalMatch, ExternalMatchScorecard, ProviderUsageLog
from services.cricketdata_client import (
    CricketDataAuthError,
    CricketDataClient,
    CricketDataDisabledError,
    CricketDataError,
    CricketDataInvalidResponseError,
    CricketDataMissingKeyError,
    CricketDataQuotaError,
    CricketDataTimeoutError,
    CricketDataUnavailableError,
    strip_apikey_recursive,
)
from services.external_matches_service import (
    get_daily_usage,
    increment_daily_usage,
    normalize_match_status,
    upsert_external_matches,
    upsert_external_scorecard,
)

FAKE_TEST_KEY = "unit-test-secret-key-MUST-NOT-LEAK"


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
async def ext_db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    async with _AsyncSessionShim(SessionLocal()) as db:
        yield db
    engine.dispose()


def _mock_transport(handler):
    return httpx.MockTransport(handler)


async def test_disabled_and_missing_key_never_call_provider():
    called = False

    def fail_if_called(request: httpx.Request):
        nonlocal called
        called = True
        return httpx.Response(200, json={"status": "success", "data": []})

    disabled = CricketDataClient(
        api_key=FAKE_TEST_KEY, enabled=False, transport=_mock_transport(fail_if_called)
    )
    with pytest.raises(CricketDataDisabledError):
        await disabled.current_matches()

    missing = CricketDataClient(
        api_key="", enabled=True, transport=_mock_transport(fail_if_called)
    )
    with pytest.raises(CricketDataMissingKeyError):
        await missing.current_matches()

    assert called is False


async def test_endpoints_success_and_recursive_apikey_stripping():
    def handler(request: httpx.Request):
        assert request.url.params["apikey"] == FAKE_TEST_KEY
        path = request.url.path
        if path.endswith("/currentMatches"):
            return httpx.Response(
                200,
                json={
                    "apikey": FAKE_TEST_KEY,
                    "status": "success",
                    "data": [
                        {
                            "id": "match-uuid-1",
                            "apikey": FAKE_TEST_KEY,
                            "name": "India vs Australia, 1st ODI",
                            "matchType": "odi",
                            "status": "India opt to bat",
                            "venue": "MCG, Melbourne",
                            "dateTimeGMT": "2026-12-26T04:00:00",
                            "teams": ["India", "Australia"],
                            "teamInfo": [
                                {"name": "India", "shortname": "IND", "img": "https://example.com/ind.png"},
                                {"name": "Australia", "shortname": "AUS", "img": "https://example.com/aus.png"},
                            ],
                            "score": [{"r": 120, "w": 2, "o": 18.4, "inning": "India Inning 1"}],
                            "fantasyEnabled": True,
                            "bbbEnabled": False,
                            "hasSquad": True,
                            "matchStarted": True,
                            "matchEnded": False,
                        }
                    ],
                },
            )
        if path.endswith("/matches"):
            return httpx.Response(200, json={"apikey": FAKE_TEST_KEY, "status": "success", "data": []})
        if path.endswith("/match_info"):
            return httpx.Response(
                200,
                json={
                    "apikey": FAKE_TEST_KEY,
                    "status": "success",
                    "data": {"id": "match-uuid-1", "name": "India vs Australia", "tossWinner": "India"},
                },
            )
        if path.endswith("/match_scorecard"):
            return httpx.Response(
                200,
                json={
                    "apikey": FAKE_TEST_KEY,
                    "status": "success",
                    "data": {"id": "match-uuid-1", "scorecard": [{"inning": "India Inning 1", "batting": []}]},
                },
            )
        return httpx.Response(404)

    client = CricketDataClient(api_key=FAKE_TEST_KEY, enabled=True, transport=_mock_transport(handler))

    cm = await client.current_matches()
    assert FAKE_TEST_KEY not in str(cm)
    assert "apikey" not in cm
    assert "apikey" not in cm["data"][0]
    assert cm["data"][0]["id"] == "match-uuid-1"

    ml = await client.matches()
    assert ml["data"] == []

    info = await client.match_info("match-uuid-1")
    assert info["data"]["tossWinner"] == "India"
    assert FAKE_TEST_KEY not in str(info)

    sc = await client.match_scorecard("match-uuid-1")
    assert len(sc["data"]["scorecard"]) == 1
    assert FAKE_TEST_KEY not in str(sc)

    # Utility handles mixed-case keys too
    cleaned = strip_apikey_recursive({"apiKey": "x", "nested": [{"APIKEY": "y", "ok": 1}]})
    assert cleaned == {"nested": [{"ok": 1}]}


async def test_errors_never_leak_api_key_in_logs_or_exceptions(caplog):
    caplog.set_level(logging.DEBUG, logger="krikbuzz.cricketdata")

    cases = [
        (lambda req: httpx.Response(200, json={"apikey": FAKE_TEST_KEY, "status": "failure", "reason": "Invalid apikey"}), CricketDataAuthError),
        (lambda req: httpx.Response(200, json={"apikey": FAKE_TEST_KEY, "status": "failure", "reason": "Hits today exceeded limit"}), CricketDataQuotaError),
        (lambda req: httpx.Response(429, json={"status": "failure"}), CricketDataQuotaError),
        (lambda req: httpx.Response(401, json={"status": "failure"}), CricketDataAuthError),
        (lambda req: httpx.Response(503, json={"status": "failure"}), CricketDataError),
        (lambda req: httpx.Response(200, text="<html>not json</html>"), CricketDataInvalidResponseError),
        (lambda req: httpx.Response(200, json=["unexpected-list"]), CricketDataInvalidResponseError),
        (lambda req: httpx.Response(200, json={"status": "success", "data": None}), CricketDataUnavailableError),
    ]

    for fn, exc_cls in cases:
        c = CricketDataClient(api_key=FAKE_TEST_KEY, enabled=True, transport=_mock_transport(fn))
        with pytest.raises(exc_cls) as ei:
            if exc_cls is CricketDataUnavailableError:
                await c.match_scorecard("unknown-id")
            else:
                await c.current_matches()
        assert FAKE_TEST_KEY not in str(ei.value)

    def raise_timeout(req: httpx.Request):
        raise httpx.ReadTimeout("timeout", request=req)

    tc = CricketDataClient(api_key=FAKE_TEST_KEY, enabled=True, transport=_mock_transport(raise_timeout))
    with pytest.raises(CricketDataTimeoutError) as ti:
        await tc.current_matches()
    assert FAKE_TEST_KEY not in str(ti.value)
    assert FAKE_TEST_KEY not in caplog.text


async def test_upsert_dedup_missing_fields_scorecard_and_usage(ext_db):
    assert normalize_match_status(False, False) == "upcoming"
    assert normalize_match_status(True, False) == "live"
    assert normalize_match_status(True, True) == "completed"
    # Phase F: never infer LIVE solely from matchStarted when status text proves otherwise
    assert normalize_match_status(True, False, "India won by 4 wkts") == "completed"
    assert normalize_match_status(True, False, "Match abandoned due to rain") == "completed"
    assert normalize_match_status(True, False, "No result") == "completed"
    assert normalize_match_status(True, False, "Match tied") == "completed"
    assert normalize_match_status(True, False, "Match not started") == "upcoming"
    assert normalize_match_status(True, False, "Starts in 2 hrs") == "upcoming"
    assert normalize_match_status(False, True, "") == "completed"
    assert normalize_match_status(True, False, "India need 12 runs to win") == "live"
    assert normalize_match_status(True, False, "India opt to bat") == "live"

    # Insert batch containing duplicate ID + missing optional fields + leaked apikey
    items = [
        {"id": "ext-1", "apikey": FAKE_TEST_KEY, "matchStarted": True, "matchEnded": False, "name": "Test Match"},
        {"id": "ext-1", "matchStarted": True, "matchEnded": False, "name": "Test Match Duplicate"},
        {"name": "Missing ID ignored"},
    ]
    saved = await upsert_external_matches(ext_db, items)
    assert len(saved) == 1
    assert saved[0].normalized_status == "live"
    assert FAKE_TEST_KEY not in str(saved[0].raw_payload)

    # Re-upsert same external_id updates in place (no duplicate row)
    await upsert_external_matches(ext_db, [{"id": "ext-1", "matchStarted": True, "matchEnded": True, "matchWinner": "Team X"}])
    all_rows = (await ext_db.execute(select(ExternalMatch))).scalars().all()
    assert len(all_rows) == 1
    assert all_rows[0].normalized_status == "completed"
    assert all_rows[0].match_winner == "Team X"

    # Scorecard caching (empty vs non-empty)
    await upsert_external_scorecard(ext_db, all_rows[0], {"apikey": FAKE_TEST_KEY, "scorecard": []})
    assert all_rows[0].has_scorecard is False

    sc = await upsert_external_scorecard(
        ext_db, all_rows[0], {"apikey": FAKE_TEST_KEY, "scorecard": [{"inning": "Inn 1", "batting": []}]}
    )
    assert all_rows[0].has_scorecard is True
    assert FAKE_TEST_KEY not in str(sc.scorecard_json)

    # DB unique constraint enforcement on duplicate (provider, external_id)
    ext_db.add(ExternalMatch(provider="cricketdata", external_id="ext-1", name="Illegal Dup", normalized_status="upcoming"))
    with pytest.raises(IntegrityError):
        await ext_db.commit()
    await ext_db.rollback()

    # Daily usage counter
    assert await get_daily_usage(ext_db) == 0
    assert await increment_daily_usage(ext_db) == 1
    assert await increment_daily_usage(ext_db) == 2
    assert await get_daily_usage(ext_db) == 2
    assert len((await ext_db.execute(select(ProviderUsageLog))).scalars().all()) == 1
