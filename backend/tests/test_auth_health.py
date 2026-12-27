"""Phase 1 Automated Tests — Foundation, Health, Auth, RBAC, Config & Migration."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ["SECRET_KEY"] = "test-only-krikbuzz-phase1-secret-at-least-32-chars-long!"
os.environ["ENVIRONMENT"] = "development"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["ASYNC_DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"

from core.config import get_async_database_url, get_database_url, get_secret_key, validate_security_config
from core.security import create_access_token, decode_access_token, get_password_hash, verify_password
from db.models import Base, User, UserRole
from db.session import get_db
from main import app


class _AsyncSessionShim:
    """Lightweight async wrapper around sync SQLite session (no aiosqlite required)."""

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
async def client_and_db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    async def override_get_db():
        async with _AsyncSessionShim(SessionLocal()) as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db

    # Seed one admin user directly in isolated test DB
    with SessionLocal() as db:
        db.add(
            User(
                name="Test Admin",
                email="admin@krikbuzz.live",
                hashed_password=get_password_hash("AdminPass123!"),
                role=UserRole.admin,
                is_active=True,
            )
        )
        db.commit()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client

    app.dependency_overrides.clear()
    engine.dispose()


async def test_health_exact_contract(client_and_db: AsyncClient):
    res = await client_and_db.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}
    # Security headers present (narrow microphone=(self) for optional Voice Ask; camera/geolocation blocked)
    assert res.headers.get("x-content-type-options") == "nosniff"
    assert res.headers.get("x-frame-options") == "DENY"
    assert res.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert res.headers.get("permissions-policy") == "camera=(), microphone=(self), geolocation=()"


async def test_async_database_url_normalization_and_sync_preserved(monkeypatch):
    raw_sync = (
        "postgresql://user%40name:p%3Ass%21word@ep-test.neon.tech:5432/neondb"
        "?sslmode=require&channel_binding=require&application_name=krikbuzz"
    )
    monkeypatch.delenv("ASYNC_DATABASE_URL", raising=False)
    monkeypatch.setenv("DATABASE_URL", raw_sync)

    # Sync behavior remains completely untouched
    assert get_database_url() == raw_sync
    # Async converts scheme, sslmode->ssl, strips channel_binding, preserves credentials & other params
    assert get_async_database_url() == (
        "postgresql+asyncpg://user%40name:p%3Ass%21word@ep-test.neon.tech:5432/neondb"
        "?ssl=require&application_name=krikbuzz"
    )

    # postgres:// scheme + explicit ASYNC_DATABASE_URL normalization
    monkeypatch.setenv(
        "ASYNC_DATABASE_URL",
        "postgres://u:pw@host.example.com/db?sslmode=require&channel_binding=require",
    )
    assert get_async_database_url() == "postgresql+asyncpg://u:pw@host.example.com/db?ssl=require"

    # Existing valid ssl=require preserved and sslmode ignored if both exist
    monkeypatch.setenv(
        "ASYNC_DATABASE_URL",
        "postgresql+asyncpg://u:pw@host.example.com/db?ssl=require&sslmode=require&channel_binding=prefer",
    )
    assert get_async_database_url() == "postgresql+asyncpg://u:pw@host.example.com/db?ssl=require"

    # SQLite fallback preserved
    monkeypatch.setenv("ASYNC_DATABASE_URL", "sqlite:///:memory:")
    assert get_async_database_url() == "sqlite+aiosqlite:///:memory:"


async def test_health_db_logs_only_exception_class_name(client_and_db: AsyncClient, monkeypatch, caplog):
    import api.health as health_mod

    def _boom():
        raise RuntimeError("sensitive-dsn-must-never-appear-in-logs")

    monkeypatch.setattr(health_mod, "get_async_engine", _boom)
    with caplog.at_level("WARNING", logger="krikbuzz.health"):
        res = await client_and_db.get("/api/health/db")

    assert res.status_code == 200
    assert res.json() == {"status": "degraded", "database": "unreachable"}
    assert "RuntimeError" in caplog.text
    assert "sensitive-dsn-must-never-appear-in-logs" not in caplog.text


async def test_root_identity(client_and_db: AsyncClient):
    res = await client_and_db.get("/")
    assert res.status_code == 200
    body = res.json()
    assert body["name"] == "Krikbuzz Live"
    assert body["tagline"] == "Every Ball. Every Fan. Every Moment."


async def test_fan_signup_exact_contract(client_and_db: AsyncClient):
    res = await client_and_db.post(
        "/api/auth/signup",
        json={
            "email": "FanOne@Example.com",
            "password": "StrongPassword123!",
            "name": "  Fan One  ",
        },
    )
    assert res.status_code == 201
    body = res.json()
    assert isinstance(body["token"], str) and len(body["token"]) > 20
    assert body["user"]["email"] == "fanone@example.com"
    assert body["user"]["name"] == "Fan One"
    assert body["user"]["role"] == "fan"


@pytest.mark.parametrize("attempted_role", ["admin", "superadmin", "scorer", "player"])
async def test_signup_blocks_role_escalation(client_and_db: AsyncClient, attempted_role: str):
    res = await client_and_db.post(
        "/api/auth/signup",
        json={
            "email": f"{attempted_role}@example.com",
            "password": "StrongPassword123!",
            "name": "Sneaky User",
            "role": attempted_role,
        },
    )
    assert res.status_code == 201
    assert res.json()["user"]["role"] == "fan"


async def test_signup_duplicate_email_case_insensitive(client_and_db: AsyncClient):
    payload = {"email": "dup@example.com", "password": "StrongPassword123!", "name": "Fan"}
    assert (await client_and_db.post("/api/auth/signup", json=payload)).status_code == 201
    dup = await client_and_db.post(
        "/api/auth/signup",
        json={**payload, "email": "DUP@EXAMPLE.COM"},
    )
    assert dup.status_code == 409


@pytest.mark.parametrize(
    "bad_payload",
    [
        {"email": "not-an-email", "password": "StrongPassword123!", "name": "Fan"},
        {"email": "a@b.com", "password": "short", "name": "Fan"},
        {"email": "a@b.com", "password": "StrongPassword123!", "name": "   "},
        {"email": "a@b.com", "password": "StrongPassword123!"},
        {"password": "StrongPassword123!", "name": "Fan"},
    ],
)
async def test_signup_validation_rejects_invalid_inputs(client_and_db: AsyncClient, bad_payload: dict):
    res = await client_and_db.post("/api/auth/signup", json=bad_payload)
    assert res.status_code == 422


async def test_login_email_case_insensitive_and_wrong_password(client_and_db: AsyncClient):
    await client_and_db.post(
        "/api/auth/signup",
        json={"email": "login@example.com", "password": "StrongPassword123!", "name": "Login Fan"},
    )

    ok = await client_and_db.post(
        "/api/auth/login",
        json={"email": "LOGIN@EXAMPLE.COM", "password": "StrongPassword123!"},
    )
    assert ok.status_code == 200
    assert ok.json()["user"]["role"] == "fan"
    assert isinstance(ok.json()["token"], str)

    wrong_pw = await client_and_db.post(
        "/api/auth/login",
        json={"email": "login@example.com", "password": "WrongPassword!"},
    )
    assert wrong_pw.status_code == 401

    unknown = await client_and_db.post(
        "/api/auth/login",
        json={"email": "nobody@example.com", "password": "StrongPassword123!"},
    )
    assert unknown.status_code == 401


async def test_authorization_fan_vs_admin_and_invalid_jwt(client_and_db: AsyncClient):
    # Unauthenticated -> 401
    assert (await client_and_db.get("/api/auth/me")).status_code == 401
    assert (await client_and_db.get("/api/auth/admin-check")).status_code == 401
    assert (await client_and_db.get("/api/auth/fan-check")).status_code == 401

    # Invalid token -> 401
    bad_hdr = {"Authorization": "Bearer not.a.valid.jwt"}
    assert (await client_and_db.get("/api/auth/me", headers=bad_hdr)).status_code == 401

    # Fan token: allowed on /me and /fan-check, rejected on /admin-check (403)
    signup_res = await client_and_db.post(
        "/api/auth/signup",
        json={"email": "fan_auth@example.com", "password": "StrongPassword123!", "name": "Fan"},
    )
    fan_hdr = {"Authorization": f"Bearer {signup_res.json()['token']}"}
    assert (await client_and_db.get("/api/auth/me", headers=fan_hdr)).status_code == 200
    assert (await client_and_db.get("/api/auth/fan-check", headers=fan_hdr)).status_code == 200
    assert (await client_and_db.get("/api/auth/admin-check", headers=fan_hdr)).status_code == 403

    # Admin token: allowed on /me and /admin-check, rejected on /fan-check (403)
    admin_login = await client_and_db.post(
        "/api/auth/login",
        json={"email": "admin@krikbuzz.live", "password": "AdminPass123!"},
    )
    assert admin_login.status_code == 200
    admin_hdr = {"Authorization": f"Bearer {admin_login.json()['token']}"}
    assert (await client_and_db.get("/api/auth/me", headers=admin_hdr)).status_code == 200
    assert (await client_and_db.get("/api/auth/admin-check", headers=admin_hdr)).status_code == 200
    assert (await client_and_db.get("/api/auth/fan-check", headers=admin_hdr)).status_code == 403


def test_secret_key_validation_and_utf8_long_password(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError):
        get_secret_key()

    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("SECRET_KEY", "replace-with-a-strong-random-secret-min-32-chars")
    with pytest.raises(RuntimeError):
        validate_security_config()

    monkeypatch.setenv("SECRET_KEY", "short-key")
    with pytest.raises(RuntimeError):
        validate_security_config()

    monkeypatch.setenv("SECRET_KEY", "a-truly-random-strong-production-secret-key-0123456789!")
    validate_security_config()

    # UTF-8 multi-byte password > 72 bytes must hash & verify safely
    long_pw = "🏏cricket-" * 20
    pw_hash = get_password_hash(long_pw)
    assert verify_password(long_pw, pw_hash) is True
    assert verify_password("wrong", pw_hash) is False

    # JWT round-trip
    tok = create_access_token(user_id=7, email="u@e.com", role="fan", name="U")
    parsed = decode_access_token(tok)
    assert parsed is not None and parsed.user_id == 7 and parsed.role == "fan"


def test_alembic_baseline_migration_upgrade_and_downgrade(tmp_path):
    """Verify 0001_initial_schema creates all 12 tables cleanly and downgrades cleanly."""
    db_file = tmp_path / "alembic_test.sqlite"
    db_url = f"sqlite:///{db_file.as_posix()}"

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(cfg, "head")

    engine = create_engine(db_url)
    tables = set(inspect(engine).get_table_names())
    expected_tables = {
        "users",
        "teams",
        "players",
        "team_players",
        "matches",
        "match_players",
        "innings",
        "match_progress",
        "ball_events",
        "predictions",
        "chat_messages",
        "ball_commentary",
    }
    assert expected_tables.issubset(tables)

    command.downgrade(cfg, "base")
    tables_after = set(inspect(engine).get_table_names())
    assert expected_tables.isdisjoint(tables_after)
    engine.dispose()
