"""WebSocket endpoint `/ws?matchId=<id>&since=<seq>` with zero-gap replay."""

from __future__ import annotations

import asyncio
import logging
from typing import Callable, Optional

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from sqlalchemy import select

from db.models import ExternalMatch
from db.session import get_session_factory
from services.scorecard import get_balls_since
from services.simulator import resolve_match
from services.ws_manager import ws_manager

logger = logging.getLogger("krikbuzz.ws")
router = APIRouter(tags=["websocket"])


async def _serve_match_stream(
    websocket: WebSocket,
    match_id: int,
    since: int,
    session_factory: Callable[[], object],
) -> None:
    """
    Zero-gap replay protocol:
    1. Subscribe bounded queue BEFORE querying DB.
    2. Replay persisted events with sequence_number > since (ASC).
    3. Drain buffered live events, skipping duplicates (seq <= last_sent_seq).
    4. Stream live events while handling ping/pong and clean disconnect.
    """
    sub = ws_manager.subscribe(match_id=match_id, websocket=websocket, since=since)
    sender_task: Optional[asyncio.Task] = None
    receiver_task: Optional[asyncio.Task] = None

    try:
        # Step 2: Query DB AFTER subscription is active
        async with session_factory() as db:  # type: ignore[attr-defined]
            missed = await get_balls_since(db, match_id=match_id, since=since)

        # Step 3: Send historical replay in strict ascending order
        for ball in missed:
            await sub.send_event(ball)

        # Step 4: Drain live events buffered during replay (deduped by last_sent_seq)
        while not sub.queue.empty():
            if sub.overflowed:
                return
            buffered = sub.queue.get_nowait()
            await sub.send_event(buffered)

        # Step 5: Live bidirectional loop (sender + ping/disconnect receiver)
        async def _send_loop() -> None:
            while not sub.overflowed:
                event = await sub.queue.get()
                await sub.send_event(event)

        async def _recv_loop() -> None:
            while True:
                msg = await websocket.receive_text()
                if msg == "ping":
                    async with sub._send_lock:
                        await websocket.send_text("pong")

        sender_task = asyncio.create_task(_send_loop())
        receiver_task = asyncio.create_task(_recv_loop())

        done, pending = await asyncio.wait(
            {sender_task, receiver_task},
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        for task in done:
            exc = task.exception()
            if exc is not None and not isinstance(exc, (WebSocketDisconnect, asyncio.CancelledError)):
                raise exc
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.debug("WS stream ended match_id=%s (%s)", match_id, type(exc).__name__)
    finally:
        for task in (sender_task, receiver_task):
            if task is not None and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        ws_manager.unsubscribe(match_id=match_id, sub=sub)


@router.websocket("/ws")
async def match_websocket(websocket: WebSocket) -> None:
    """Exact Round 2 WebSocket contract: `/ws?matchId=<id>&since=<seq>`."""
    await websocket.accept()

    match_ref = (websocket.query_params.get("matchId") or "").strip()
    raw_since = (websocket.query_params.get("since") or "0").strip()

    if not match_ref:
        await websocket.close(code=1008, reason="Missing matchId query parameter.")
        return

    try:
        since = int(raw_since)
        if since < 0:
            raise ValueError("since must be >= 0")
    except ValueError:
        await websocket.close(code=1008, reason="Invalid since query parameter (must be non-negative integer).")
        return

    session_factory = get_session_factory()
    async with session_factory() as db:
        match = await resolve_match(db, match_ref)
        if match is None:
            await websocket.close(code=1008, reason="Match not found.")
            return
        resolved_match_id = int(match.id)

    await _serve_match_stream(
        websocket=websocket,
        match_id=resolved_match_id,
        since=since,
        session_factory=session_factory,
    )


def real_match_room_key(provider: str, external_id: str) -> str:
    return f"real:{provider.strip().lower()}:{external_id.strip()}"


async def _serve_room_stream(websocket: WebSocket, room_key: str) -> None:
    sub = ws_manager.subscribe_room(room_key=room_key, websocket=websocket)
    sender_task: Optional[asyncio.Task] = None
    receiver_task: Optional[asyncio.Task] = None
    try:
        async def _send_loop() -> None:
            while not sub.overflowed:
                event = await sub.queue.get()
                await sub.send_event(event)

        async def _recv_loop() -> None:
            while True:
                msg = await websocket.receive_text()
                if msg == "ping":
                    async with sub._send_lock:
                        await websocket.send_text("pong")

        sender_task = asyncio.create_task(_send_loop())
        receiver_task = asyncio.create_task(_recv_loop())
        done, pending = await asyncio.wait(
            {sender_task, receiver_task},
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        for task in done:
            exc = task.exception()
            if exc is not None and not isinstance(exc, (WebSocketDisconnect, asyncio.CancelledError)):
                raise exc
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.debug("Real WS stream ended room=%s (%s)", room_key, type(exc).__name__)
    finally:
        for task in (sender_task, receiver_task):
            if task is not None and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        ws_manager.unsubscribe_room(room_key=room_key, sub=sub)


@router.websocket("/ws/live")
async def real_match_websocket(websocket: WebSocket) -> None:
    """Isolated room WebSocket for real matches: `/ws/live?externalId=<uuid>&provider=cricketdata`."""
    await websocket.accept()
    external_id = (websocket.query_params.get("externalId") or "").strip()
    provider = (websocket.query_params.get("provider") or "cricketdata").strip().lower()
    if not external_id:
        await websocket.close(code=1008, reason="Missing externalId query parameter.")
        return

    session_factory = get_session_factory()
    async with session_factory() as db:
        row = (
            await db.execute(
                select(ExternalMatch.id).where(
                    ExternalMatch.provider == provider,
                    ExternalMatch.external_id == external_id,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            await websocket.close(code=1008, reason="Real match not found.")
            return

    await _serve_room_stream(websocket, real_match_room_key(provider, external_id))
