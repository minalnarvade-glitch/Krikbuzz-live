"""Krikbuzz Live FastAPI application entrypoint."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.auth import router as auth_router
from api.health import router as health_router
from api.live_matches import router as live_matches_router
from api.matches import router as matches_router
from api.ws import router as ws_router
from core.config import get_allowed_origins, get_log_level, validate_security_config
from db.session import dispose_engine, get_session_factory
from services.redis_pubsub import RedisWebSocketBridge
from services.simulator import DEMO_SLUG, demo_simulator, ensure_demo_match
from services.ws_manager import ws_manager

redis_ws_bridge = RedisWebSocketBridge()

logging.basicConfig(
    level=get_log_level(),
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("krikbuzz.app")


@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_security_config()
    logger.info("Krikbuzz Live API started")

    if os.getenv("REDIS_URL", "").strip():
        started = await redis_ws_bridge.start(ws_manager._dispatch_from_redis)
        if started:
            ws_manager.attach_redis_bridge(redis_ws_bridge)

    sim_enabled = (os.getenv("DEMO_SIMULATOR_ENABLED", "true")).strip().lower() not in (
        "0",
        "false",
        "no",
    )
    if sim_enabled:
        try:
            async with get_session_factory()() as db:
                demo = await ensure_demo_match(db)
            await demo_simulator.start(match_id=demo.id, slug=DEMO_SLUG)
        except Exception as exc:
            logger.warning("Demo simulator deferred at startup (%s)", type(exc).__name__)

    yield

    await demo_simulator.stop()
    try:
        import asyncio
        from services.commentary import _background_tasks
        from services.innings_summary import _summary_tasks

        loop = asyncio.get_running_loop()
        pending = [
            t
            for t in list(_background_tasks) + list(_summary_tasks)
            if t.get_loop() is loop and not t.done()
        ]
        if pending:
            await asyncio.wait(pending, timeout=3.0)
    except Exception:
        pass
    await redis_ws_bridge.stop()
    ws_manager.attach_redis_bridge(None)
    await dispose_engine()
    logger.info("Krikbuzz Live API shut down cleanly")


app = FastAPI(
    title="Krikbuzz Live API",
    description="Every Ball. Every Fan. Every Moment.",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_allowed_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"],
    allow_headers=["Authorization", "Content-Type", "Accept", "Origin"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(self), geolocation=()")
    return response


@app.exception_handler(Exception)
async def safe_unhandled_exception_handler(request: Request, exc: Exception):
    logger.error("Unhandled exception on %s %s: %s", request.method, request.url.path, type(exc).__name__)
    return JSONResponse(status_code=500, content={"detail": "Internal server error."})


app.include_router(health_router)
app.include_router(auth_router)
app.include_router(live_matches_router)
app.include_router(matches_router)
app.include_router(ws_router)


@app.get("/", tags=["root"])
async def root() -> dict[str, str]:
    return {
        "name": "Krikbuzz Live",
        "tagline": "Every Ball. Every Fan. Every Moment.",
        "status": "running",
        "docs": "/docs",
    }
