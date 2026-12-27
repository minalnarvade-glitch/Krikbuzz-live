"""Health and database connectivity endpoints."""

from __future__ import annotations

import logging

from fastapi import APIRouter
from sqlalchemy import text

from db.session import get_async_engine

logger = logging.getLogger("krikbuzz.health")
router = APIRouter(prefix="/api/health", tags=["health"])


@router.get("")
async def health_check() -> dict[str, str]:
    """Exact Round 2 health contract."""
    return {"status": "ok"}


@router.get("/db")
async def database_health_check() -> dict[str, str]:
    """Separate database diagnostic endpoint."""
    try:
        engine = get_async_engine()
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return {"status": "ok", "database": "connected"}
    except Exception as exc:
        logger.warning("Database health check failed (%s)", type(exc).__name__)
        return {"status": "degraded", "database": "unreachable"}
