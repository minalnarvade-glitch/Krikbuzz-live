"""Tests for the interactive Real Match Centre (isolated from demo & zero CricketData calls)."""

from __future__ import annotations

import asyncio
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

os.environ["SECRET_KEY"] = "test-only-krikbuzz-realmc-secret-at-least-32-chars!"
os.environ["ENVIRONMENT"] = "development"
os.environ["DEMO_SIMULATOR_ENABLED"] = "false"

from api import live_matches as live_api
from core.security import get_password_hash
from db.models import Base, ExternalMatch, ExternalMatchChatMessage, ExternalMatchCommentary, Prediction, User, UserRole
from db.session import get_db
from main import app
from services.chat import chat_rate_limiter
from services.external_matches_service import upsert_external_matches, upsert_external_scorecard
from services.real_match_centre import (
    resolve_verified_winner,
    validate_real_match_commentary,
)
from services.simulator import ensure_demo_match
from services.ws_manager import ws_manager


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
async def real_mc_env(monkeypatch):
    monkeypatch.setenv("CRICKETDATA_ENABLED", "false")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    chat_rate_limiter.reset()
    ws_manager._rooms.clear()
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

    async with sf() as db:
        db.add(User(name="Fan One", email="f1@example.com", hashed_password=get_password_hash("StrongPass123!"), role=UserRole.fan, is_active=True))
        db.add(User(name="Admin One", email="a1@example.com", hashed_password=get_password_hash("StrongPass123!"), role=UserRole.admin, is_active=True))
        await db.commit()

        saved = await upsert_external_matches(
            db,
            [
                {
                    "id": "real-upcoming-1",
                    "name": "India vs England, 1st ODI",
                    "matchType": "odi",
                    "status": "Match not started",
                    "venue": "Wankhede Stadium",
                    "teams": ["India", "England"],
                    "matchStarted": False,
                    "matchEnded": False,
                },
                {
                    "id": "real-live-test",
                    "name": "Team X vs Team Y, 2nd Test",
                    "matchType": "test",
                    "status": "Day 2: 2nd Session - Team Y opt to bowl",
                    "venue": "MCG",
                    "teams": ["Team X", "Team Y"],
                    "score": [{"r": 210, "w": 6, "o": 64.2, "inning": "Team X Inning 1"}],
                    "matchStarted": True,
                    "matchEnded": False,
                },
                {
                    "id": "real-live-chase",
                    "name": "Alpha vs Beta, 3rd T20I",
                    "matchType": "t20",
                    "status": "Beta need 40 runs in 30 balls",
                    "teams": ["Alpha", "Beta"],
                    "score": [
                        {"r": 160, "w": 6, "o": 20.0, "inning": "Alpha Inning 1"},
                        {"r": 121, "w": 3, "o": 15.0, "inning": "Beta Inning 1"},
                    ],
                    "matchStarted": True,
                    "matchEnded": False,
                },
                {
                    "id": "real-done-won",
                    "name": "Gamma vs Delta, 1st T20I",
                    "matchType": "t20",
                    "status": "Gamma won by 15 runs",
                    "teams": ["Gamma", "Delta"],
                    "score": [
                        {"r": 180, "w": 5, "o": 20.0, "inning": "Gamma Inning 1"},
                        {"r": 165, "w": 8, "o": 20.0, "inning": "Delta Inning 1"},
                    ],
                    "matchStarted": True,
                    "matchEnded": True,
                },
                {
                    "id": "real-abandoned",
                    "name": "Eco vs Fox, 2nd ODI",
                    "matchType": "odi",
                    "status": "No result",
                    "teams": ["Eco", "Fox"],
                    "matchStarted": True,
                    "matchEnded": True,
                },
            ],
        )
        # Attach a cached scorecard strictly to real-live-test ONLY
        await upsert_external_scorecard(
            db,
            saved[1],
            {
                "scorecard": [
                    {
                        "inning": "Team X Inning 1",
                        "extras": {"total": 8},
                        "batting": [{"batsman": {"name": "Star Batter"}, "r": 95, "b": 110, "4s": 10, "6s": 2, "sr": 86.4}],
                        "bowling": [{"bowler": {"name": "Strike Bowler"}, "o": 16, "r": 48, "w": 3, "eco": 3.0}],
                    }
                ]
            },
        )

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        fan_tok = (await client.post("/api/auth/login", json={"email": "f1@example.com", "password": "StrongPass123!"})).json()["token"]
        adm_tok = (await client.post("/api/auth/login", json={"email": "a1@example.com", "password": "StrongPass123!"})).json()["token"]
        yield client, sf, {"Authorization": f"Bearer {fan_tok}"}, {"Authorization": f"Bearer {adm_tok}"}

    chat_rate_limiter.reset()
    ws_manager._rooms.clear()
    app.dependency_overrides.clear()
    engine.dispose()


async def test_real_chat_isolation_moderation_and_rate_limiting(real_mc_env):
    client, sf, h_fan, _ = real_mc_env

    # Post approved message in room A
    ok = await client.post("/api/live/matches/real-upcoming-1/chat", json={"text": "Excited for India vs England!"}, headers=h_fan)
    assert ok.status_code == 201

    # Room B must NOT see Room A's message
    room_b = await client.get("/api/live/matches/real-live-test/chat")
    assert room_b.status_code == 200 and room_b.json()["messages"] == []

    # Moderation blocks abusive messages (422) and NEVER persists them
    bad1 = await client.post("/api/live/matches/real-upcoming-1/chat", json={"text": "you are a stupid idiot"}, headers=h_fan)
    bad2 = await client.post("/api/live/matches/real-upcoming-1/chat", json={"text": "you are a fucking idiot"}, headers=h_fan)
    assert bad1.status_code == 422 and bad2.status_code == 422
    async with sf() as db:
        rows = (await db.execute(select(ExternalMatchChatMessage))).scalars().all()
        assert len(rows) == 1 and rows[0].text == "Excited for India vs England!"

    # Rate limit enforces 5 msgs / 10s (429 + Retry-After)
    chat_rate_limiter.reset()
    res = await asyncio.gather(
        *[client.post("/api/live/matches/real-upcoming-1/chat", json={"text": f"Great cricket {i}"}, headers=h_fan) for i in range(7)]
    )
    codes = sorted(r.status_code for r in res)
    assert codes == [201, 201, 201, 201, 201, 429, 429]
    limited = next(r for r in res if r.status_code == 429)
    assert "retry-after" in {k.lower() for k in limited.headers.keys()}


async def test_real_predictions_locking_scoring_and_leaderboards(real_mc_env):
    client, sf, h_fan, h_adm = real_mc_env

    # Upcoming match is OPEN for fans (blocked for admin)
    st_up = (await client.get("/api/live/matches/real-upcoming-1/predictions", headers=h_fan)).json()
    assert st_up["status"] == "OPEN" and st_up["is_open"] is True
    assert (await client.post("/api/live/matches/real-upcoming-1/predictions", json={"predicted_winner": "India"}, headers=h_adm)).status_code == 403

    p1 = await client.post("/api/live/matches/real-upcoming-1/predictions", json={"predicted_winner": "India"}, headers=h_fan)
    assert p1.status_code == 201
    # Duplicate rejected with 409
    assert (await client.post("/api/live/matches/real-upcoming-1/predictions", json={"predicted_winner": "England"}, headers=h_fan)).status_code == 409

    # Live & completed matches are LOCKED (409)
    assert (await client.post("/api/live/matches/real-live-test/predictions", json={"predicted_winner": "Team X"}, headers=h_fan)).status_code == 409
    assert (await client.post("/api/live/matches/real-done-won/predictions", json={"predicted_winner": "Gamma"}, headers=h_fan)).status_code == 409

    # Abandoned / no-result match has NO verified winner -> never awards points
    async with sf() as db:
        ab = (await db.execute(select(ExternalMatch).where(ExternalMatch.external_id == "real-abandoned"))).scalar_one()
        assert resolve_verified_winner(ab) is None

        # Simulate verified completion of real-upcoming-1 -> auto-scores +10 pts
        up = (await db.execute(select(ExternalMatch).where(ExternalMatch.external_id == "real-upcoming-1"))).scalar_one()
        up.match_started = True
        up.match_ended = True
        up.normalized_status = "completed"
        up.status_text = "India won by 6 wickets"
        await db.commit()

    ml = (await client.get("/api/live/matches/real-upcoming-1/leaderboard")).json()["leaderboard"]
    assert len(ml) == 1 and ml[0]["name"] == "Fan One" and ml[0]["points"] == 10 and ml[0]["correct"] == 1

    ol = (await client.get("/api/live/leaderboard")).json()["leaderboard"]
    assert len(ol) == 1 and ol[0]["points"] == 10


async def test_votes_analytics_heuristic_summary_and_ask(real_mc_env):
    client, _, h_fan, _ = real_mc_env

    # Votes work on upcoming/live and lock on completed
    v1 = await client.post("/api/live/matches/real-upcoming-1/votes", json={"team_choice": "India"}, headers=h_fan)
    assert v1.status_code == 200 and v1.json()["total_votes"] == 1
    assert (await client.post("/api/live/matches/real-done-won/votes", json={"team_choice": "Gamma"}, headers=h_fan)).status_code == 409

    # Upcoming heuristic unavailable (no fabricated odds)
    an_up = (await client.get("/api/live/matches/real-upcoming-1/analytics")).json()
    assert an_up["over_by_over_available"] is False
    assert an_up["win_probability"]["available"] is False

    # Test match heuristic unavailable (insufficient session context), scorecard stats present ONLY here
    an_test = (await client.get("/api/live/matches/real-live-test/analytics")).json()
    assert an_test["scorecard_available"] is True
    assert an_test["boundaries"]["total"] == 12
    assert an_test["win_probability"]["available"] is False

    # Live T20 2nd-innings chase produces transparent heuristic estimate summing to 100
    an_chase = (await client.get("/api/live/matches/real-live-chase/analytics")).json()
    assert an_chase["scorecard_available"] is False
    wp = an_chase["win_probability"]
    assert wp["available"] is True and wp["method"] == "heuristic" and wp["is_estimate"] is True
    assert abs(sum(t["probability"] for t in wp["teams"]) - 100.0) <= 0.2

    # Summary & grounded Ask the Match (refuses fabricated ball-by-ball)
    sm = (await client.get("/api/live/matches/real-live-test/summary")).json()
    assert sm["ball_by_ball_available"] is False
    assert any("Star Batter" in h for h in sm["highlights"])

    ask_bbb = (await client.post("/api/live/matches/real-live-test/ask", json={"question": "What happened in the last ball?"}, headers=h_fan)).json()
    assert "not available" in ask_bbb["answer"].lower()

    ask_bat = (await client.post("/api/live/matches/real-live-test/ask", json={"question": "Who is the top batter?"}, headers=h_fan)).json()
    assert "Star Batter" in ask_bat["answer"]

    # Match without scorecard must NOT leak Team X's Star Batter
    ask_other = (await client.post("/api/live/matches/real-live-chase/ask", json={"question": "Who is the top batter?"}, headers=h_fan)).json()
    assert "Star Batter" not in ask_other["answer"] and ask_other["sources"]["grounded"] is False


async def test_real_match_commentary_grounded_refresh_isolation_and_unavailable(real_mc_env, monkeypatch):
    client, sf, _, _ = real_mc_env

    # 1. Upcoming match with no score, no toss, no scorecard, "Match not started" -> unavailable
    c_up = await client.get("/api/live/matches/real-upcoming-1/commentary")
    assert c_up.status_code == 200
    b_up = c_up.json()
    assert b_up["available"] is False
    assert b_up["ball_by_ball_available"] is False
    assert b_up["latest"] is None
    assert "insufficient" in b_up["unavailable_reason"].lower()

    # 2. Live Test match WITH scorecard -> grounded fallback commentary (no Gemini key configured)
    c1 = (await client.get("/api/live/matches/real-live-test/commentary")).json()
    assert c1["available"] is True
    assert c1["refreshed"] is True
    assert c1["provider_used"] == "fallback"
    assert c1["source_type"] == "match_state_commentary"
    assert "210/6" in c1["latest"]["text"]
    assert "Star Batter" in c1["latest"]["text"]
    assert "Strike Bowler" in c1["latest"]["text"]
    first_hash = c1["latest"]["snapshot_hash"]

    # Repeated fetch on unchanged snapshot does NOT duplicate rows
    c1_again = (await client.get("/api/live/matches/real-live-test/commentary")).json()
    assert c1_again["refreshed"] is False
    assert len(c1_again["entries"]) == 1

    # 3. Isolation: another real match must NOT see real-live-test's commentary
    c_other = (await client.get("/api/live/matches/real-live-chase/commentary")).json()
    assert c_other["available"] is True
    assert "Star Batter" not in c_other["latest"]["text"]
    assert "160/6" in c_other["latest"]["text"]

    # 4. New verified score snapshot -> generates ONE new entry, keeping history newest-first
    async with sf() as db:
        lt = (await db.execute(select(ExternalMatch).where(ExternalMatch.external_id == "real-live-test"))).scalar_one()
        lt.score_json = [{"r": 245, "w": 7, "o": 72.0, "inning": "Team X Inning 1"}]
        lt.status_text = "Day 2: 3rd Session - Team X 245/7"
        await db.commit()

    c2 = (await client.get("/api/live/matches/real-live-test/commentary")).json()
    assert c2["refreshed"] is True
    assert len(c2["entries"]) == 2
    assert c2["latest"]["snapshot_hash"] != first_hash
    assert "245/7" in c2["latest"]["text"]

    # 5. Grounding validator blocks fabricated delivery language and unverified winner claims
    live_fact = {"verified_winner": None}
    assert validate_real_match_commentary("What a shot, he smashed it over the bowler!", live_fact) is None
    assert validate_real_match_commentary("Team X has won the match convincingly!", live_fact) is None
    assert validate_real_match_commentary("Match state update: Team X are 245/7 in 72 overs.", live_fact) is not None

    # 6. Mocked Gemini integration succeeds and tags source_provider="gemini"
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-gemini-key")
    monkeypatch.setenv("AI_COMMENTARY_ENABLED", "true")

    async def _fake_gemini(fact, api_key, model, timeout_seconds):
        return "Team X move to 260/7 after 76 overs in the latest verified match-state update."

    monkeypatch.setattr("services.real_match_centre._call_gemini_real_commentary", _fake_gemini)
    async with sf() as db:
        lt = (await db.execute(select(ExternalMatch).where(ExternalMatch.external_id == "real-live-test"))).scalar_one()
        lt.score_json = [{"r": 260, "w": 7, "o": 76.0, "inning": "Team X Inning 1"}]
        await db.commit()

    c3 = (await client.get("/api/live/matches/real-live-test/commentary")).json()
    assert c3["refreshed"] is True
    assert c3["provider_used"] == "gemini"
    assert c3["source_type"] == "ai_match_state_commentary"
    assert "260/7" in c3["latest"]["text"]

    async with sf() as db:
        rows = (await db.execute(select(ExternalMatchCommentary))).scalars().all()
        assert len(rows) == 4  # 3 for real-live-test + 1 for real-live-chase


async def test_real_predictions_and_leaderboard_isolated_from_demo_and_pending_counts(real_mc_env):
    client, sf, h_fan, _ = real_mc_env

    # Create a demo match & ensure real endpoints reject invalid team names and keep demo separate
    async with sf() as db:
        await ensure_demo_match(db, overs=5)

    # Reject invalid team name (422) — never accept demo team names
    bad_team = await client.post(
        "/api/live/matches/real-upcoming-1/predictions",
        json={"predicted_winner": "Mumbai Strikers"},
        headers=h_fan,
    )
    assert bad_team.status_code == 422

    # Submit valid real prediction on upcoming match
    ok = await client.post(
        "/api/live/matches/real-upcoming-1/predictions",
        json={"predicted_winner": "India"},
        headers=h_fan,
    )
    assert ok.status_code == 201

    # Pending count exposed while match is not completed; zero scored rows yet
    ml_pending = (await client.get("/api/live/matches/real-upcoming-1/leaderboard")).json()
    assert ml_pending["leaderboard"] == [] and ml_pending["pending_predictions"] == 1
    ol_pending = (await client.get("/api/live/leaderboard")).json()
    assert ol_pending["leaderboard"] == [] and ol_pending["pending_predictions"] == 1

    # Demo prediction table remains completely untouched (0 rows)
    async with sf() as db:
        assert (await db.execute(select(Prediction))).scalars().all() == []

        # Transition upcoming match to completed with verified winner directly in DB
        up = (await db.execute(select(ExternalMatch).where(ExternalMatch.external_id == "real-upcoming-1"))).scalar_one()
        up.match_started = True
        up.match_ended = True
        up.normalized_status = "completed"
        up.status_text = "India won by 4 wickets"
        await db.commit()

    # Calling overall leaderboard directly auto-scores pending completed matches!
    ol_done = (await client.get("/api/live/leaderboard")).json()
    assert ol_done["pending_predictions"] == 0
    assert len(ol_done["leaderboard"]) == 1
    assert ol_done["leaderboard"][0]["points"] == 10
    assert ol_done["leaderboard"][0]["correct"] == 1


async def test_real_analytics_extras_nullability_and_over_data_honesty(real_mc_env):
    client, sf, _, _ = real_mc_env

    # 1. Scorecard with empty extras={} and no over-by-over data must return extras_total=None and over_by_over_available=False
    async with sf() as db:
        m = (await db.execute(select(ExternalMatch).where(ExternalMatch.external_id == "real-live-chase"))).scalar_one()
        from db.models import ExternalMatchScorecard
        db.add(
            ExternalMatchScorecard(
                external_match_id=m.id,
                scorecard_json={
                    "scorecard": [
                        {
                            "inning": "Team B Inning 1",
                            "batting": [{"batsman": {"name": "Batter One"}, "r": 50, "b": 40, "4s": 5, "6s": 1, "sr": 125.0}],
                            "bowling": [{"bowler": {"name": "Bowler One"}, "o": 4, "m": 0, "r": 30, "w": 2, "eco": 7.5}],
                            "extras": {},
                            "totals": {},
                        }
                    ]
                },
            )
        )
        await db.commit()

    an1 = (await client.get("/api/live/matches/real-live-chase/analytics")).json()
    assert an1["extras_total"] is None
    assert an1["over_by_over_available"] is False
    assert an1["overs_by_inning"] == []
    assert an1["ball_by_ball_available"] is False

    # 2. When verified over_by_over and extras.total ARE supplied, parse them accurately with zero fabrication
    async with sf() as db:
        m = (await db.execute(select(ExternalMatch).where(ExternalMatch.external_id == "real-live-chase"))).scalar_one()
        from db.models import ExternalMatchScorecard
        sc = (
            await db.execute(
                select(ExternalMatchScorecard).where(ExternalMatchScorecard.external_match_id == m.id)
            )
        ).scalar_one()
        sc.scorecard_json = {
            "scorecard": [
                {
                    "inning": "Team B Inning 1",
                    "batting": [],
                    "bowling": [],
                    "extras": {"total": 7},
                    "over_by_over": [
                        {"over": 1, "runs": 8, "extras": 1, "is_incomplete": False},
                        {"over": 2, "runs": 5, "extras": 0, "is_incomplete": True},
                    ],
                }
            ]
        }
        await db.commit()

    an2 = (await client.get("/api/live/matches/real-live-chase/analytics")).json()
    assert an2["extras_total"] == 7
    assert an2["over_by_over_available"] is True
    assert len(an2["overs_by_inning"]) == 1
    assert an2["overs_by_inning"][0]["overs"] == [
        {"over": 1, "runs": 8, "extras": 1, "is_incomplete": False, "cumulative_runs": 8},
        {"over": 2, "runs": 5, "extras": 0, "is_incomplete": True, "cumulative_runs": 13},
    ]
