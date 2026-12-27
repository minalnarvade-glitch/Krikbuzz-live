"""Fan chat persistence, cursor pagination & async-safe 5-msg/10s sliding-window rate limiter."""

from __future__ import annotations

import asyncio
import math
import time
from collections import deque
from typing import Any, Deque, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import ChatMessage, Match, User
from services.moderation import moderate_chat_message

CHAT_MAX_LENGTH = 500
CHAT_RATE_LIMIT_MAX_MESSAGES = 5
CHAT_RATE_LIMIT_WINDOW_SECONDS = 10.0


class SlidingWindowRateLimiter:
    """Async-safe per-user sliding-window rate limiter (global across matches)."""

    def __init__(
        self,
        max_requests: int = CHAT_RATE_LIMIT_MAX_MESSAGES,
        window_seconds: float = CHAT_RATE_LIMIT_WINDOW_SECONDS,
    ):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._lock = asyncio.Lock()
        self._hits: Dict[int, Deque[float]] = {}

    async def check_and_record(self, user_id: int) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        async with self._lock:
            dq = self._hits.setdefault(user_id, deque())
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= self.max_requests:
                retry_after = max(1, math.ceil(self.window_seconds - (now - dq[0])))
                return False, retry_after
            dq.append(now)
            return True, 0

    def reset(self) -> None:
        self._hits.clear()


chat_rate_limiter = SlidingWindowRateLimiter()


def serialize_chat_message(msg: ChatMessage, user_name: str) -> Dict[str, Any]:
    return {
        "id": msg.id,
        "match_id": msg.match_id,
        "user_id": msg.user_id,
        "user_name": user_name,
        "name": user_name,
        "text": msg.text,
        "created_at": msg.created_at.isoformat() if msg.created_at else None,
    }


async def post_chat_message(
    db: AsyncSession,
    match: Match,
    user: User,
    raw_text: str,
) -> Dict[str, Any]:
    """Validate, rate-limit, moderate, persist approved message ONLY, and return serialized payload."""
    cleaned = (raw_text or "").strip()
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Message cannot be empty or whitespace only.",
        )
    if len(cleaned) > CHAT_MAX_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Message exceeds maximum length of {CHAT_MAX_LENGTH} characters.",
        )

    allowed, retry_after = await chat_rate_limiter.check_and_record(user.id)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded. Maximum {CHAT_RATE_LIMIT_MAX_MESSAGES} messages per {int(CHAT_RATE_LIMIT_WINDOW_SECONDS)} seconds.",
            headers={"Retry-After": str(retry_after)},
        )

    mod = await moderate_chat_message(cleaned)
    if not mod.allowed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Message rejected by moderation ({mod.category}): {mod.reason}",
        )

    msg = ChatMessage(
        match_id=match.id,
        user_id=user.id,
        text=cleaned,
        moderation_status="approved",
    )
    db.add(msg)
    await db.commit()
    await db.refresh(msg)
    return serialize_chat_message(msg, user.name)


async def get_chat_history(
    db: AsyncSession,
    match_id: int,
    limit: int = 50,
    before: Optional[int] = None,
) -> Dict[str, Any]:
    """Return latest approved chat messages in chronological ASC order with cursor pagination."""
    query = (
        select(ChatMessage, User.name)
        .join(User, User.id == ChatMessage.user_id)
        .where(
            ChatMessage.match_id == match_id,
            ChatMessage.moderation_status == "approved",
        )
    )
    if before is not None:
        query = query.where(ChatMessage.id < before)

    rows = (await db.execute(query.order_by(ChatMessage.id.desc()).limit(limit + 1))).all()
    has_more = len(rows) > limit
    page = list(reversed(rows[:limit]))

    messages: List[Dict[str, Any]] = [
        {
            "id": m.id,
            "user_name": uname,
            "name": uname,
            "text": m.text,
            "created_at": m.created_at.isoformat() if m.created_at else None,
        }
        for m, uname in page
    ]
    return {
        "messages": messages,
        "has_more": has_more,
        "next_before": messages[0]["id"] if has_more and messages else None,
    }
