"""Typed environment configuration for Krikbuzz Live (no hardcoded secrets)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import List
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from dotenv import load_dotenv

_BACKEND_DIR = Path(__file__).resolve().parent.parent
_PROJECT_ROOT = _BACKEND_DIR.parent

load_dotenv(_PROJECT_ROOT / ".env")
load_dotenv(_BACKEND_DIR / ".env")

MIN_PRODUCTION_SECRET_LENGTH = 32
_KNOWN_PLACEHOLDERS = {
    "",
    "replace-with-a-strong-random-secret-min-32-chars",
    "your-super-secret-jwt-key-change-in-production-min-32-chars",
    "changeme",
    "secret",
}


def get_environment() -> str:
    return (os.getenv("ENVIRONMENT") or "development").strip().lower()


def get_log_level() -> str:
    return (os.getenv("LOG_LEVEL") or "INFO").strip().upper()


def get_database_url() -> str:
    """Return sync database URL (used by Alembic)."""
    url = (os.getenv("DATABASE_URL") or "").strip()
    if url:
        return url
    async_url = (os.getenv("ASYNC_DATABASE_URL") or "").strip()
    if async_url:
        return (
            async_url.replace("postgresql+asyncpg://", "postgresql://", 1)
            .replace("sqlite+aiosqlite://", "sqlite://", 1)
        )
    raise RuntimeError(
        "DATABASE_URL (or ASYNC_DATABASE_URL) environment variable is required."
    )


def _normalize_async_database_url(raw_url: str) -> str:
    """Normalize URL scheme and asyncpg-incompatible SSL query params without logging values."""
    url = raw_url.strip()
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
    elif url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+asyncpg://", 1)
    elif url.startswith("sqlite://"):
        url = url.replace("sqlite://", "sqlite+aiosqlite://", 1)

    if not url.startswith("postgresql+asyncpg://"):
        return url

    parts = urlsplit(url)
    if not parts.query:
        return url

    raw_params = parse_qsl(parts.query, keep_blank_values=True)
    has_ssl = any(k.lower() == "ssl" for k, _ in raw_params)
    cleaned_params: list[tuple[str, str]] = []
    for key, value in raw_params:
        key_low = key.lower()
        if key_low == "channel_binding":
            continue
        if key_low == "sslmode":
            if not has_ssl:
                cleaned_params.append(("ssl", value))
                has_ssl = True
            continue
        cleaned_params.append((key, value))

    new_query = urlencode(cleaned_params, doseq=True)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, new_query, parts.fragment))


def get_async_database_url() -> str:
    """Return async database URL (used by FastAPI SQLAlchemy async engine)."""
    async_url = (os.getenv("ASYNC_DATABASE_URL") or "").strip()
    if async_url:
        return _normalize_async_database_url(async_url)
    sync_url = (os.getenv("DATABASE_URL") or "").strip()
    if sync_url:
        return _normalize_async_database_url(sync_url)
    raise RuntimeError(
        "ASYNC_DATABASE_URL (or DATABASE_URL) environment variable is required."
    )


def get_secret_key() -> str:
    """Fetch JWT SECRET_KEY from environment. Never falls back to a hardcoded secret."""
    secret = (os.getenv("SECRET_KEY") or "").strip()
    if not secret:
        raise RuntimeError("SECRET_KEY environment variable is required and cannot be empty.")

    if get_environment() == "production":
        if secret.lower() in _KNOWN_PLACEHOLDERS or len(secret) < MIN_PRODUCTION_SECRET_LENGTH:
            raise RuntimeError(
                f"SECRET_KEY must be a non-placeholder secret of at least "
                f"{MIN_PRODUCTION_SECRET_LENGTH} characters in production."
            )
    return secret


def get_jwt_algorithm() -> str:
    return (os.getenv("ALGORITHM") or "HS256").strip()


def get_access_token_expire_minutes() -> int:
    raw = (os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES") or "10080").strip()
    return int(raw)


def get_allowed_origins() -> List[str]:
    raw = (os.getenv("ALLOWED_ORIGINS") or "").strip()
    if raw:
        return [o.strip() for o in raw.split(",") if o.strip()]
    return [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]


def validate_security_config() -> None:
    """Fail fast at startup if required security configuration is invalid."""
    get_secret_key()


# ─── Gemini AI Configuration (backend-only) ──────────────────────────────────

DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"


def get_gemini_model() -> str:
    """Return configured Gemini model name, defaulting to `DEFAULT_GEMINI_MODEL`."""
    return (os.getenv("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL


# ─── CricketData (CricAPI) Provider Configuration (backend-only) ─────────────

def get_cricketdata_api_key() -> str:
    """Return CRICKETDATA_API_KEY from environment (never expose or log this value)."""
    return (os.getenv("CRICKETDATA_API_KEY") or "").strip()


def get_cricketdata_base_url() -> str:
    raw = (os.getenv("CRICKETDATA_BASE_URL") or "https://api.cricapi.com/v1").strip()
    return raw.rstrip("/")


def is_cricketdata_enabled() -> bool:
    raw = (os.getenv("CRICKETDATA_ENABLED") or "false").strip().lower()
    return raw in ("1", "true", "yes")


def get_cricketdata_timeout_seconds() -> float:
    try:
        return max(1.0, float(os.getenv("CRICKETDATA_TIMEOUT_SECONDS", "8.0")))
    except ValueError:
        return 8.0


def get_cricketdata_list_ttl_seconds() -> int:
    """Conservative default TTL (600s = 10 min) for Free-tier cricScore discovery."""
    try:
        return max(30, int(os.getenv("CRICKETDATA_LIST_TTL_SECONDS", "600")))
    except ValueError:
        return 600


def get_cricketdata_match_ttl_seconds() -> int:
    try:
        return max(30, int(os.getenv("CRICKETDATA_MATCH_TTL_SECONDS", "120")))
    except ValueError:
        return 120


def get_cricketdata_scorecard_ttl_seconds() -> int:
    try:
        return max(60, int(os.getenv("CRICKETDATA_SCORECARD_TTL_SECONDS", "180")))
    except ValueError:
        return 180


def get_cricketdata_daily_soft_limit() -> int:
    """Conservative default for Lifetime Free (100 hits/day)."""
    try:
        return max(1, int(os.getenv("CRICKETDATA_DAILY_SOFT_LIMIT", "85")))
    except ValueError:
        return 85


def get_cricketdata_account_quota_reserve() -> int:
    """Reserve at least this many account-wide provider hits for manual/authorized use."""
    try:
        return max(0, int(os.getenv("CRICKETDATA_ACCOUNT_QUOTA_RESERVE", "10")))
    except ValueError:
        return 10


def get_cricketdata_cooldown_base_seconds() -> int:
    """Base cooldown after a provider timeout/outage before retrying upstream."""
    try:
        return max(5, int(os.getenv("CRICKETDATA_COOLDOWN_BASE_SECONDS", "30")))
    except ValueError:
        return 30


def get_cricketdata_cooldown_max_seconds() -> int:
    """Maximum exponential-backoff cooldown after repeated provider timeouts/outages."""
    try:
        base = get_cricketdata_cooldown_base_seconds()
        return max(base, int(os.getenv("CRICKETDATA_COOLDOWN_MAX_SECONDS", "300")))
    except ValueError:
        return max(30, get_cricketdata_cooldown_base_seconds())
