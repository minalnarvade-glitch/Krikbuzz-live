"""Phase 5 Automated Tests — Realtime Fan Chat, Rate Limit & AI Moderation."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest_asyncio
from fastapi import WebSocketDisconnect
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ["SECRET_KEY"] = "test-only-krikbuzz-phase5-secret-at-least-32-chars-long!"
os.environ["ENVIRONMENT"] = "development"
os.environ["DEMO_SIMULATOR_ENABLED"] = "false"
os.environ["AI_MODERATION_ENABLED"] = "true"
os.environ["GEMINI_API_KEY"] = ""
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["ASYNC_DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"

from api.ws import _serve_match_stream
from core.security import get_password_hash
from db.models import Base, ChatMessage, User, UserRole
from db.session import get_db
from main import app
from services.chat import chat_rate_limiter
from services.moderation import ModerationResult, fallback_moderate, moderate_chat_message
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
        self._incoming: asyncio.Queue[str | None] = asyncio.Queue()

    async def send_text(self, text: str):
        self.sent.append(json.loads(text))

    async def receive_text(self) -> str:
        item = await self._incoming.get()
        if item is None:
            raise WebSocketDisconnect(code=1000)
        return item

    async def close(self, code: int = 1000, reason: str = ""):
        pass

    def disconnect(self):
        self._incoming.put_nowait(None)


@pytest_asyncio.fixture
async def chat_env(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    chat_rate_limiter.reset()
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
        demo = await ensure_demo_match(db, overs=5)
        demo_id = demo.id

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        t1 = (await client.post("/api/auth/login", json={"email": "alpha@krikbuzz.live", "password": "StrongPass123!"})).json()["token"]
        t2 = (await client.post("/api/auth/login", json={"email": "beta@krikbuzz.live", "password": "StrongPass123!"})).json()["token"]
        yield client, sf, demo_id, {"alpha": t1, "beta": t2}

    chat_rate_limiter.reset()
    ws_manager._subscriptions.clear()
    app.dependency_overrides.clear()
    engine.dispose()


async def test_moderation_slang_abuse_pii_and_gemini_fallback(monkeypatch):
    # Cricket slang, ordinary match talk & polite disagreement MUST be allowed
    allowed_samples = [
        "What a killer yorker! We will kill the chase now!",
        "Dead ball, absolute peach of a delivery!",
        "Classic cover drive, pure class from the batter!",
        "That was a stupid shot right before tea, honestly.",
        "I disagree with the captain, you are wrong about bowling spin here.",
        "You are batting well today, keep rotating the strike!",
        "Tough dismissal, awful umpiring decision though.",
    ]
    for msg in allowed_samples:
        res = fallback_moderate(msg)
        assert res.allowed is True, f"Expected allowed for: {msg!r}, got {res}"

    # Audit regression phrases, harassment with modifiers, profanity & inflections, threats, PII, spam MUST be blocked
    blocked_samples = [
        "you are a stupid idiot",
        "you are a fucking idiot",
        "You're an absolute brainless moron",
        "you are such a pathetic total loser",
        "Shut up you stupid fool",
        "That call was fucking ridiculous",
        "Stop acting like a total asshole",
        "Total bullshit decision",
        "You bastards are cheating",
        "fucked up throw",
        "You are an idiot loser",
        "I will hurt you after the match",
        "Email me at test@example.com",
        "Call me on 9876543210",
        "spam spam spam spam spam spam",
    ]
    for msg in blocked_samples:
        res = fallback_moderate(msg)
        assert res.allowed is False, f"Expected blocked for: {msg!r}, got {res}"

    # Gemini timeout triggers deterministic fallback safely
    from services.gemini_guard import reset_gemini_cooldown

    reset_gemini_cooldown()
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")
    with patch("services.moderation._call_gemini_moderation", side_effect=httpx.TimeoutException("timeout")):
        res = await moderate_chat_message("Great boundary!")
        assert res.allowed is True and res.source == "fallback"

    # Gemini rejection respected
    reset_gemini_cooldown()
    with patch(
        "services.moderation._call_gemini_moderation",
        new=AsyncMock(return_value=ModerationResult(False, "harassment", "Harassment", "gemini")),
    ):
        res = await moderate_chat_message("Subtle targeted insult")
        assert res.allowed is False and res.source == "gemini"


async def test_chat_api_validation_persistence_moderation_and_ws(chat_env):
    client, sf, demo_id, tokens = chat_env
    h_alpha = {"Authorization": f"Bearer {tokens['alpha']}"}

    # Unauthenticated -> 401
    assert (await client.post("/api/matches/demo/chat", json={"text": "Hi"})).status_code == 401

    # Empty, whitespace, oversized -> 422
    assert (await client.post("/api/matches/demo/chat", json={"text": ""}, headers=h_alpha)).status_code == 422
    assert (await client.post("/api/matches/demo/chat", json={"text": "   "}, headers=h_alpha)).status_code == 422
    assert (await client.post("/api/matches/demo/chat", json={"text": "x" * 501}, headers=h_alpha)).status_code == 422

    # Connect two WS subscribers (disconnect one mid-test to check safe cleanup)
    ws1, ws2 = _FakeWebSocket(), _FakeWebSocket()
    t1 = asyncio.create_task(_serve_match_stream(ws1, demo_id, since=0, session_factory=sf))
    t2 = asyncio.create_task(_serve_match_stream(ws2, demo_id, since=0, session_factory=sf))
    await asyncio.sleep(0.05)

    # Approved message (also pass spoofed user_id/user_name to prove server ignores them)
    ok = await client.post(
        "/api/matches/demo/chat",
        json={"text": "  What a fantastic six!  ", "user_id": 999, "user_name": "Spoofer"},
        headers=h_alpha,
    )
    assert ok.status_code == 201
    body = ok.json()
    assert body["text"] == "What a fantastic six!"
    assert body["user_name"] == "Fan Alpha"
    assert "email" not in body

    # Abusive message -> 422, NEVER persisted, NEVER broadcast
    bad = await client.post("/api/matches/demo/chat", json={"text": "You are an idiot loser"}, headers=h_alpha)
    assert bad.status_code == 422

    # Audit regression phrases -> 422, NEVER persisted, NEVER broadcast
    bad_audit_1 = await client.post(
        "/api/matches/demo/chat",
        json={"text": "you are a stupid idiot"},
        headers=h_alpha,
    )
    assert bad_audit_1.status_code == 422
    assert "moderation" in bad_audit_1.json()["detail"].lower()

    bad_audit_2 = await client.post(
        "/api/matches/demo/chat",
        json={"text": "you are a fucking idiot"},
        headers=h_alpha,
    )
    assert bad_audit_2.status_code == 422
    assert "moderation" in bad_audit_2.json()["detail"].lower()

    # Reset limiter window before sending valid slang message so 429 doesn't interfere
    chat_rate_limiter.reset()

    # Disconnect ws2 safely, send cricket slang message
    ws2.disconnect()
    await t2
    slang = await client.post(
        "/api/matches/demo/chat",
        json={"text": "Killer yorker! Dead ball right after!"},
        headers=h_alpha,
    )
    assert slang.status_code == 201

    await asyncio.sleep(0.05)
    chat_events = [e for e in ws1.sent if e.get("type") == "chat_message"]
    assert len(chat_events) == 2
    assert chat_events[0]["message"]["user_name"] == "Fan Alpha"
    assert chat_events[0]["message"]["text"] == "What a fantastic six!"
    assert chat_events[1]["message"]["text"] == "Killer yorker! Dead ball right after!"
    assert not any("idiot" in e["message"]["text"] or "fuck" in e["message"]["text"] for e in chat_events)

    # DB has ONLY the 2 approved messages (none of the 3 rejected messages persisted)
    async with sf() as db:
        rows = (await db.execute(select(ChatMessage).where(ChatMessage.match_id == demo_id))).scalars().all()
        assert len(rows) == 2
        assert all("idiot" not in r.text.lower() and "fuck" not in r.text.lower() for r in rows)

    # History API returns approved messages chronologically
    hist = (await client.get("/api/matches/demo/chat")).json()
    assert [m["text"] for m in hist["messages"]] == [
        "What a fantastic six!",
        "Killer yorker! Dead ball right after!",
    ]

    ws1.disconnect()
    await t1


async def test_chat_rate_limit_and_concurrent_requests(chat_env):
    client, _, _, tokens = chat_env
    h_alpha = {"Authorization": f"Bearer {tokens['alpha']}"}
    h_beta = {"Authorization": f"Bearer {tokens['beta']}"}

    # Fire 7 concurrent requests for Alpha -> exactly 5 succeed (201), 2 rate-limited (429)
    responses = await asyncio.gather(
        *[client.post("/api/matches/demo/chat", json={"text": f"Great shot {i}!"}, headers=h_alpha) for i in range(7)]
    )
    codes = sorted(r.status_code for r in responses)
    assert codes == [201, 201, 201, 201, 201, 429, 429]
    limited = next(r for r in responses if r.status_code == 429)
    assert "retry-after" in {k.lower() for k in limited.headers.keys()}

    # Beta has an isolated rate-limit window -> 201 succeeds!
    beta_ok = await client.post("/api/matches/demo/chat", json={"text": "Nice bowling!"}, headers=h_beta)
    assert beta_ok.status_code == 201
