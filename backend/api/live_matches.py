"""Read-only REST API for real CricketData (CricAPI) matches (`/api/live/*`).

Strictly separate from internal demo/simulator routes (`/api/matches/*`).
Uses Phase A `CricketDataClient` and `external_matches_service` with:
- Single-flight asyncio locks preventing concurrent duplicate provider calls.
- Persistent UTC daily soft-limit guard (default 85/100 for Lifetime Free).
- Stale-while-revalidate DB caching; never fabricates matches, scores, or ball-by-ball data.
- Recursive `apikey` stripping on every returned payload.
"""

from __future__ import annotations

import asyncio
import math
import time
import weakref
from datetime import datetime, timezone
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status as http_status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.deps import get_current_fan, get_current_user, get_optional_user
from api.ws import real_match_room_key

from core.config import (
    get_cricketdata_account_quota_reserve,
    get_cricketdata_api_key,
    get_cricketdata_cooldown_base_seconds,
    get_cricketdata_cooldown_max_seconds,
    get_cricketdata_daily_soft_limit,
    get_cricketdata_list_ttl_seconds,
    get_cricketdata_match_ttl_seconds,
    get_cricketdata_scorecard_ttl_seconds,
    is_cricketdata_enabled,
)
from db.models import ExternalMatch, ExternalMatchScorecard, User
from db.session import get_db
from schemas.live_matches import (
    LiveMatchCapabilities,
    LiveMatchDetailResponse,
    LiveMatchesListResponse,
    LiveMatchItem,
    LiveMatchScorecardResponse,
    LiveProviderStatusResponse,
)
from services.cricketdata_client import (
    CricketDataClient,
    CricketDataError,
    strip_apikey_recursive,
)
from services.external_matches_service import (
    PROVIDER_CRICKETDATA,
    get_daily_usage,
    increment_daily_usage,
    normalize_match_status,
    upsert_cricscore_matches,
    upsert_external_match,
    upsert_external_scorecard,
)
from services.real_match_centre import (
    answer_real_match_question,
    build_real_match_summary,
    get_overall_real_leaderboard,
    get_overall_real_pending_predictions_count,
    get_real_chat_history,
    get_real_match_analytics,
    get_real_match_commentary,
    get_real_match_leaderboard,
    get_real_match_pending_predictions_count,
    get_real_prediction_state,
    get_real_vote_summary,
    post_real_chat_message,
    score_real_match_predictions,
    submit_real_prediction,
    submit_real_vote,
)
from services.ws_manager import ws_manager

router = APIRouter(prefix="/api/live", tags=["live-matches"])

# Single-flight locks prevent thundering-herd duplicate calls to CricketData.
# Scoped per running event loop so tests/reloads never hit cross-loop Lock errors.
_list_locks: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = weakref.WeakKeyDictionary()
_match_locks: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, asyncio.Lock]] = weakref.WeakKeyDictionary()
_scorecard_locks: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, asyncio.Lock]] = weakref.WeakKeyDictionary()

# Global timeout/outage exponential-backoff cooldown registry (in-memory monotonic clock).
_GLOBAL_COOLDOWN_KEY = "__global__"
_GLOBAL_COOLDOWN_CODES = frozenset({"provider_timeout", "provider_unreachable"})
_TRANSIENT_FAILURE_CODES = frozenset({"provider_timeout", "provider_unreachable", "provider_outage"})
_cooldown_state: dict[str, dict[str, Any]] = {}

# Account-wide quota tracker observed from CricketData `info.hitsToday` / `info.hitsLimit`
_account_quota_state: dict[str, Any] = {"date": None, "hits_today": None, "hits_limit": None}

StatusFilter = Literal["live", "upcoming", "completed", "all"]


def reset_account_quota_state() -> None:
    """Reset in-memory account-wide quota observation and cooldown state (used by tests)."""
    _account_quota_state.update({"date": None, "hits_today": None, "hits_limit": None})
    _cooldown_state.clear()


def _format_cached_timestamp(ts: Optional[datetime]) -> str:
    utc_ts = _as_utc(ts)
    if utc_ts is None:
        return ""
    return utc_ts.strftime(" (last updated %Y-%m-%d %H:%M UTC)")


def _active_cooldown(scope: str) -> Optional[tuple[int, str, str]]:
    """Return `(retry_after_seconds, error_code, message)` if scope or global circuit is cooling down."""
    now = time.monotonic()
    best: Optional[tuple[int, str, str]] = None
    for key in (scope, _GLOBAL_COOLDOWN_KEY):
        entry = _cooldown_state.get(key)
        if not entry:
            continue
        rem = float(entry["retry_at"]) - now
        if rem <= 0:
            _cooldown_state.pop(key, None)
            continue
        secs = max(1, int(math.ceil(rem)))
        cand = (secs, str(entry["code"]), str(entry["message"]))
        if best is None or secs > best[0]:
            best = cand
    return best


def _record_provider_failure(scope: str, exc: CricketDataError) -> Optional[int]:
    """Apply exponential-backoff cooldown on timeout/unreachable/outage; returns retry_after_seconds."""
    if exc.code not in _TRANSIENT_FAILURE_CODES:
        return None
    base = get_cricketdata_cooldown_base_seconds()
    cap = get_cricketdata_cooldown_max_seconds()
    now = time.monotonic()

    prev = _cooldown_state.get(scope)
    failures = int(prev["failures"]) + 1 if prev else 1
    delay = min(cap, base * (2 ** min(failures - 1, 6)))
    _cooldown_state[scope] = {
        "failures": failures,
        "retry_at": now + delay,
        "code": exc.code,
        "message": exc.message,
    }

    # Global circuit-breaker protects all real matches & daily quota during provider-wide timeouts/network drops
    if exc.code in _GLOBAL_COOLDOWN_CODES:
        g_prev = _cooldown_state.get(_GLOBAL_COOLDOWN_KEY)
        g_failures = int(g_prev["failures"]) + 1 if g_prev else 1
        g_delay = min(cap, base * (2 ** min(g_failures - 1, 6)))
        _cooldown_state[_GLOBAL_COOLDOWN_KEY] = {
            "failures": g_failures,
            "retry_at": now + g_delay,
            "code": exc.code,
            "message": exc.message,
        }
    return int(delay)


def _clear_provider_failure(scope: str) -> None:
    _cooldown_state.pop(scope, None)
    _cooldown_state.pop(_GLOBAL_COOLDOWN_KEY, None)


def _to_non_neg_int(value: Any) -> Optional[int]:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _record_account_quota(payload: dict[str, Any]) -> None:
    info = payload.get("info")
    if not isinstance(info, dict):
        return
    hits_today = _to_non_neg_int(info.get("hitsToday"))
    hits_limit = _to_non_neg_int(info.get("hitsLimit"))
    if hits_today is None or hits_limit is None or hits_limit <= 0:
        return
    _account_quota_state["date"] = datetime.now(timezone.utc).date()
    _account_quota_state["hits_today"] = hits_today
    _account_quota_state["hits_limit"] = hits_limit


async def _check_quota_allowed(db: AsyncSession, soft_limit: int) -> tuple[bool, Optional[str]]:
    """Enforce both persistent app soft limit and account-wide reserve (min 10 hits)."""
    used = await get_daily_usage(db, provider=PROVIDER_CRICKETDATA)
    if used >= soft_limit:
        return False, "Daily soft request limit reached; serving cached data."

    reserve = get_cricketdata_account_quota_reserve()
    today = datetime.now(timezone.utc).date()
    if (
        _account_quota_state.get("date") == today
        and _account_quota_state.get("hits_today") is not None
        and _account_quota_state.get("hits_limit") is not None
    ):
        hits_today = int(_account_quota_state["hits_today"])
        hits_limit = int(_account_quota_state["hits_limit"])
        safe_account_cap = max(0, hits_limit - reserve)
        if hits_today >= safe_account_cap:
            return (
                False,
                f"Account-wide CricketData quota reserve reached ({hits_today}/{hits_limit}); serving cached data.",
            )
    return True, None


def get_cricketdata_client() -> CricketDataClient:
    """FastAPI dependency so tests can override with mocked httpx transport."""
    return CricketDataClient()


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _is_fresh(ts: Optional[datetime], ttl_seconds: int) -> bool:
    utc_ts = _as_utc(ts)
    if utc_ts is None:
        return False
    return (datetime.now(timezone.utc) - utc_ts).total_seconds() < ttl_seconds


def _serialize_match(row: ExternalMatch) -> LiveMatchItem:
    # Re-evaluate normalized status safely at read time without mutating stored provider data
    effective_status = normalize_match_status(
        bool(row.match_started), bool(row.match_ended), row.status_text
    )
    return LiveMatchItem(
        provider=row.provider,
        external_id=row.external_id,
        series_id=row.series_id,
        name=row.name,
        match_type=row.match_type,
        status_text=row.status_text,
        normalized_status=effective_status,
        venue=row.venue,
        start_time_gmt=_as_utc(row.start_time_gmt),
        teams=strip_apikey_recursive(row.teams_json or []),
        team_info=strip_apikey_recursive(row.team_info_json or []),
        score=strip_apikey_recursive(row.score_json or []),
        toss_winner=row.toss_winner,
        toss_choice=row.toss_choice,
        match_winner=row.match_winner,
        fantasy_enabled=bool(row.fantasy_enabled),
        bbb_enabled=bool(row.bbb_enabled),
        has_squad=bool(row.has_squad),
        has_scorecard=bool(row.has_scorecard),
        match_started=bool(row.match_started),
        match_ended=bool(row.match_ended),
        last_synced_at=_as_utc(row.last_synced_at),
    )


def _capabilities_for(row: ExternalMatch) -> LiveMatchCapabilities:
    return LiveMatchCapabilities(
        scorecard_supported=bool(row.has_scorecard or row.match_started),
        # Lifetime Free plan does not guarantee ball-by-ball feeds or instant delivery
        ball_by_ball=False,
        predictions=False,
        ai_ball_commentary=False,
        over_by_over_analytics=False,
    )


def _get_list_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    lock = _list_locks.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        _list_locks[loop] = lock
    return lock


def _get_lock(
    registry_by_loop: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, asyncio.Lock]],
    key: str,
) -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    reg = registry_by_loop.get(loop)
    if reg is None:
        reg = {}
        registry_by_loop[loop] = reg
    lock = reg.get(key)
    if lock is None:
        lock = asyncio.Lock()
        reg[key] = lock
    return lock


async def _query_cached_matches(
    db: AsyncSession,
    status_filter: StatusFilter,
    offset: int,
    limit: int,
) -> tuple[list[ExternalMatch], int]:
    base = select(ExternalMatch).where(ExternalMatch.provider == PROVIDER_CRICKETDATA)
    count_q = select(func.count(ExternalMatch.id)).where(
        ExternalMatch.provider == PROVIDER_CRICKETDATA
    )
    if status_filter != "all":
        base = base.where(ExternalMatch.normalized_status == status_filter)
        count_q = count_q.where(ExternalMatch.normalized_status == status_filter)

    total = int((await db.execute(count_q)).scalar_one() or 0)
    status_rank = case(
        (ExternalMatch.normalized_status == "live", 0),
        (ExternalMatch.normalized_status == "upcoming", 1),
        (ExternalMatch.normalized_status == "completed", 2),
        else_=3,
    )
    null_time_rank = case(
        (ExternalMatch.start_time_gmt.is_(None), 1),
        else_=0,
    )
    rows = list(
        (
            await db.execute(
                base.order_by(
                    status_rank.asc(),
                    null_time_rank.asc(),
                    ExternalMatch.start_time_gmt.desc(),
                    ExternalMatch.id.desc(),
                )
                .offset(offset)
                .limit(limit)
            )
        ).scalars().all()
    )
    return rows, total


async def _latest_list_sync(db: AsyncSession) -> Optional[datetime]:
    res = await db.execute(
        select(func.max(ExternalMatch.last_synced_at)).where(
            ExternalMatch.provider == PROVIDER_CRICKETDATA
        )
    )
    return _as_utc(res.scalar_one_or_none())


@router.get("/status", response_model=LiveProviderStatusResponse)
async def get_live_provider_status(
    db: AsyncSession = Depends(get_db),
) -> LiveProviderStatusResponse:
    """Report provider readiness, cache freshness, and remaining soft quota (no secrets)."""
    enabled = is_cricketdata_enabled()
    configured = bool(get_cricketdata_api_key())
    soft_limit = get_cricketdata_daily_soft_limit()
    used = await get_daily_usage(db, provider=PROVIDER_CRICKETDATA)
    list_ttl = get_cricketdata_list_ttl_seconds()
    count_res = await db.execute(
        select(func.count(ExternalMatch.id)).where(ExternalMatch.provider == PROVIDER_CRICKETDATA)
    )
    cached_count = int(count_res.scalar_one() or 0)
    last_sync = await _latest_list_sync(db)
    cd = _active_cooldown(_GLOBAL_COOLDOWN_KEY)

    return LiveProviderStatusResponse(
        enabled=enabled,
        configured=configured,
        daily_hits_used=used,
        daily_soft_limit=soft_limit,
        remaining_soft_quota=max(0, soft_limit - used),
        cached_matches_count=cached_count,
        last_successful_refresh=last_sync,
        cache_fresh=_is_fresh(last_sync, list_ttl),
        list_ttl_seconds=list_ttl,
        match_ttl_seconds=get_cricketdata_match_ttl_seconds(),
        scorecard_ttl_seconds=get_cricketdata_scorecard_ttl_seconds(),
        timeout_cooldown_active=cd is not None,
        retry_after_seconds=cd[0] if cd else None,
        last_error_code=cd[1] if cd else None,
    )


@router.get("/matches", response_model=LiveMatchesListResponse)
async def list_live_matches(
    status: StatusFilter = Query("all"),
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
    client: CricketDataClient = Depends(get_cricketdata_client),
) -> LiveMatchesListResponse:
    """Return real CricketData matches from cache, refreshing on TTL expiry within soft quota."""
    list_ttl = get_cricketdata_list_ttl_seconds()
    soft_limit = get_cricketdata_daily_soft_limit()
    provider_enabled = is_cricketdata_enabled()

    stale = False
    quota_exhausted = False
    retry_after_seconds: Optional[int] = None
    provider_status = "ok" if provider_enabled else "provider_disabled"
    message: Optional[str] = (
        None
        if provider_enabled
        else "Live provider refresh is disabled (CRICKETDATA_ENABLED=false); showing cached real matches."
    )

    last_sync = await _latest_list_sync(db)
    if not _is_fresh(last_sync, list_ttl):
        async with _get_list_lock():
            # Re-check freshness after acquiring lock (single-flight)
            last_sync = await _latest_list_sync(db)
            if not _is_fresh(last_sync, list_ttl):
                if not provider_enabled:
                    if last_sync is None:
                        raise HTTPException(
                            status_code=503,
                            detail="CricketData provider is disabled (CRICKETDATA_ENABLED=false) and no cached matches are available.",
                        )
                    stale = True
                    provider_status = "provider_disabled"
                    message = f"Live provider refresh is disabled (CRICKETDATA_ENABLED=false); showing cached data{_format_cached_timestamp(last_sync)}."
                else:
                    cd = _active_cooldown("list")
                    if cd is not None:
                        cd_secs, cd_code, cd_msg = cd
                        retry_after_seconds = cd_secs
                        if last_sync is None:
                            raise HTTPException(
                                status_code=504 if cd_code == "provider_timeout" else 502,
                                detail=f"{cd_msg} No cached matches are available yet. Please retry in {cd_secs}s.",
                            )
                        stale = True
                        provider_status = cd_code
                        message = f"{cd_msg} Showing cached data{_format_cached_timestamp(last_sync)}. Retrying after {cd_secs}s cooldown."
                    else:
                        allowed, quota_msg = await _check_quota_allowed(db, soft_limit)
                        if not allowed:
                            stale = last_sync is not None
                            quota_exhausted = True
                            provider_status = "quota_exhausted"
                            message = quota_msg
                        else:
                            try:
                                payload = await client.cric_score()
                                _clear_provider_failure("list")
                                _record_account_quota(payload)
                                await increment_daily_usage(db, provider=PROVIDER_CRICKETDATA)
                                items = payload.get("data") or []
                                if isinstance(items, list) and items:
                                    upserted = await upsert_cricscore_matches(db, items, provider=PROVIDER_CRICKETDATA)
                                    for m in upserted:
                                        if m.match_ended or m.normalized_status == "completed":
                                            try:
                                                await score_real_match_predictions(db, m)
                                            except Exception:
                                                pass
                                last_sync = await _latest_list_sync(db)
                            except CricketDataError as exc:
                                retry_after_seconds = _record_provider_failure("list", exc)
                                cached_exists = last_sync is not None
                                if not cached_exists:
                                    suffix = f" Retry in {retry_after_seconds}s." if retry_after_seconds else ""
                                    raise HTTPException(
                                        status_code=exc.status_code,
                                        detail=f"{exc.message} No cached matches are available.{suffix}",
                                    ) from None
                                stale = True
                                provider_status = exc.code
                                cd_note = f" Cooling down for {retry_after_seconds}s." if retry_after_seconds else ""
                                message = f"{exc.message} Showing cached data{_format_cached_timestamp(last_sync)}.{cd_note}"

    rows, total = await _query_cached_matches(db, status, offset, limit)
    return LiveMatchesListResponse(
        matches=[_serialize_match(r) for r in rows],
        total=total,
        offset=offset,
        limit=limit,
        status_filter=status,
        stale=stale,
        quota_exhausted=quota_exhausted,
        provider_status=provider_status,
        provider_enabled=provider_enabled,
        last_successful_refresh=last_sync,
        retry_after_seconds=retry_after_seconds,
        message=message,
    )


@router.get("/matches/{external_id}", response_model=LiveMatchDetailResponse)
async def get_live_match_detail(
    external_id: str,
    db: AsyncSession = Depends(get_db),
    client: CricketDataClient = Depends(get_cricketdata_client),
) -> LiveMatchDetailResponse:
    """Return details for a real CricketData match, refreshing match_info when stale & allowed."""
    ext_id = (external_id or "").strip()
    if not ext_id:
        raise HTTPException(status_code=400, detail="external_id is required.")

    match_ttl = get_cricketdata_match_ttl_seconds()
    soft_limit = get_cricketdata_daily_soft_limit()
    provider_enabled = is_cricketdata_enabled()
    stale = False
    quota_exhausted = False
    retry_after_seconds: Optional[int] = None
    provider_status = "ok" if provider_enabled else "provider_disabled"
    from_cache = True
    message: Optional[str] = (
        None
        if provider_enabled
        else "Live provider refresh is disabled (CRICKETDATA_ENABLED=false); showing cached match details."
    )

    row = (
        await db.execute(
            select(ExternalMatch).where(
                ExternalMatch.provider == PROVIDER_CRICKETDATA,
                ExternalMatch.external_id == ext_id,
            )
        )
    ).scalar_one_or_none()

    needs_refresh = row is None or (
        not row.match_ended and not _is_fresh(row.last_synced_at, match_ttl)
    )
    if needs_refresh:
        scope = f"match:{ext_id}"
        lock = _get_lock(_match_locks, ext_id)
        async with lock:
            row = (
                await db.execute(
                    select(ExternalMatch).where(
                        ExternalMatch.provider == PROVIDER_CRICKETDATA,
                        ExternalMatch.external_id == ext_id,
                    )
                )
            ).scalar_one_or_none()
            still_needs = row is None or (
                not row.match_ended and not _is_fresh(row.last_synced_at, match_ttl)
            )
            if still_needs:
                if not provider_enabled:
                    if row is None:
                        raise HTTPException(
                            status_code=503,
                            detail="CricketData provider is disabled (CRICKETDATA_ENABLED=false) and this match is not cached.",
                        )
                    stale = True
                    provider_status = "provider_disabled"
                    message = f"Live provider refresh is disabled (CRICKETDATA_ENABLED=false); showing cached data{_format_cached_timestamp(row.last_synced_at)}."
                else:
                    cd = _active_cooldown(scope)
                    if cd is not None:
                        cd_secs, cd_code, cd_msg = cd
                        retry_after_seconds = cd_secs
                        if row is None:
                            raise HTTPException(
                                status_code=504 if cd_code == "provider_timeout" else 502,
                                detail=f"{cd_msg} No cached data exists for this match. Please retry in {cd_secs}s.",
                            )
                        stale = True
                        provider_status = cd_code
                        message = f"{cd_msg} Showing cached data{_format_cached_timestamp(row.last_synced_at)}. Cooling down for {cd_secs}s."
                    else:
                        allowed, quota_msg = await _check_quota_allowed(db, soft_limit)
                        if not allowed:
                            if row is None:
                                raise HTTPException(
                                    status_code=429,
                                    detail=quota_msg or "Daily soft request limit reached and match is not cached.",
                                )
                            stale = True
                            quota_exhausted = True
                            provider_status = "quota_exhausted"
                            message = f"{quota_msg} Showing cached data{_format_cached_timestamp(row.last_synced_at)}."
                        else:
                            try:
                                payload = await client.match_info(ext_id)
                                _clear_provider_failure(scope)
                                _record_account_quota(payload)
                                await increment_daily_usage(db, provider=PROVIDER_CRICKETDATA)
                                data = payload.get("data")
                                if not isinstance(data, dict):
                                    if row is None:
                                        raise HTTPException(
                                            status_code=404,
                                            detail="Real match not found or unavailable.",
                                        )
                                    stale = True
                                    provider_status = "data_unavailable"
                                    message = f"Provider returned no updated match details. Showing cached data{_format_cached_timestamp(row.last_synced_at)}."
                                else:
                                    row = await upsert_external_match(
                                        db, data, provider=PROVIDER_CRICKETDATA
                                    )
                                    from_cache = False
                                    if row.match_ended or row.normalized_status == "completed":
                                        try:
                                            await score_real_match_predictions(db, row)
                                        except Exception:
                                            pass
                            except CricketDataError as exc:
                                retry_after_seconds = _record_provider_failure(scope, exc)
                                if row is None:
                                    suffix = f" Retry in {retry_after_seconds}s." if retry_after_seconds else ""
                                    raise HTTPException(
                                        status_code=exc.status_code,
                                        detail=f"{exc.message} No cached data exists for this match.{suffix}",
                                    ) from None
                                stale = True
                                provider_status = exc.code
                                cd_note = f" Cooling down for {retry_after_seconds}s." if retry_after_seconds else ""
                                message = f"{exc.message} Showing cached data{_format_cached_timestamp(row.last_synced_at)}.{cd_note}"

    if row is None:
        raise HTTPException(status_code=404, detail="Real match not found.")

    return LiveMatchDetailResponse(
        match=_serialize_match(row),
        stale=stale,
        quota_exhausted=quota_exhausted,
        provider_status=provider_status,
        provider_enabled=provider_enabled,
        from_cache=from_cache,
        retry_after_seconds=retry_after_seconds,
        capabilities=_capabilities_for(row),
        message=message,
    )


@router.get("/matches/{external_id}/scorecard", response_model=LiveMatchScorecardResponse)
async def get_live_match_scorecard(
    external_id: str,
    db: AsyncSession = Depends(get_db),
    client: CricketDataClient = Depends(get_cricketdata_client),
) -> LiveMatchScorecardResponse:
    """Return cached scorecard for a real match; refresh only if permitted by TTL & soft quota."""
    ext_id = (external_id or "").strip()
    if not ext_id:
        raise HTTPException(status_code=400, detail="external_id is required.")

    match_row = (
        await db.execute(
            select(ExternalMatch).where(
                ExternalMatch.provider == PROVIDER_CRICKETDATA,
                ExternalMatch.external_id == ext_id,
            )
        )
    ).scalar_one_or_none()
    if match_row is None:
        raise HTTPException(status_code=404, detail="Real match not found in cache.")

    sc_ttl = get_cricketdata_scorecard_ttl_seconds()
    soft_limit = get_cricketdata_daily_soft_limit()
    provider_enabled = is_cricketdata_enabled()
    stale = False
    quota_exhausted = False
    retry_after_seconds: Optional[int] = None
    provider_status = "ok" if provider_enabled else "provider_disabled"
    from_cache = True
    message: Optional[str] = None

    sc_row = (
        await db.execute(
            select(ExternalMatchScorecard).where(
                ExternalMatchScorecard.external_match_id == match_row.id
            )
        )
    ).scalar_one_or_none()

    needs_refresh = sc_row is None or (
        not match_row.match_ended and not _is_fresh(sc_row.fetched_at, sc_ttl)
    )
    if needs_refresh:
        scope = f"scorecard:{ext_id}"
        lock = _get_lock(_scorecard_locks, ext_id)
        async with lock:
            sc_row = (
                await db.execute(
                    select(ExternalMatchScorecard).where(
                        ExternalMatchScorecard.external_match_id == match_row.id
                    )
                )
            ).scalar_one_or_none()
            still_needs = sc_row is None or (
                not match_row.match_ended and not _is_fresh(sc_row.fetched_at, sc_ttl)
            )
            if still_needs:
                if not provider_enabled:
                    stale = sc_row is not None
                    provider_status = "provider_disabled"
                    message = (
                        f"Showing cached scorecard{_format_cached_timestamp(sc_row.fetched_at)} — live refresh is disabled (CRICKETDATA_ENABLED=false)."
                        if sc_row is not None
                        else "Scorecard is not cached for this match and live refresh is disabled (CRICKETDATA_ENABLED=false)."
                    )
                else:
                    cd = _active_cooldown(scope)
                    if cd is not None:
                        cd_secs, cd_code, cd_msg = cd
                        retry_after_seconds = cd_secs
                        stale = sc_row is not None
                        provider_status = cd_code
                        message = (
                            f"{cd_msg} Showing cached scorecard{_format_cached_timestamp(sc_row.fetched_at)}. Cooling down for {cd_secs}s."
                            if sc_row is not None
                            else f"{cd_msg} No cached scorecard exists for this match yet. Please retry in {cd_secs}s."
                        )
                    else:
                        allowed, quota_msg = await _check_quota_allowed(db, soft_limit)
                        if not allowed:
                            stale = sc_row is not None
                            quota_exhausted = True
                            provider_status = "quota_exhausted"
                            message = (
                                f"{quota_msg} Showing cached scorecard{_format_cached_timestamp(sc_row.fetched_at)}."
                                if sc_row is not None
                                else (quota_msg or "Daily soft request limit reached; cannot refresh scorecard.")
                            )
                        else:
                            try:
                                payload = await client.match_scorecard(ext_id)
                                _clear_provider_failure(scope)
                                _record_account_quota(payload)
                                await increment_daily_usage(db, provider=PROVIDER_CRICKETDATA)
                                data = payload.get("data")
                                if isinstance(data, dict):
                                    sc_row = await upsert_external_scorecard(db, match_row, data)
                                    from_cache = False
                                else:
                                    stale = sc_row is not None
                                    provider_status = "data_unavailable"
                                    message = (
                                        f"Scorecard update unavailable. Showing cached scorecard{_format_cached_timestamp(sc_row.fetched_at)}."
                                        if sc_row is not None
                                        else "Scorecard is unavailable for this match."
                                    )
                            except CricketDataError as exc:
                                retry_after_seconds = _record_provider_failure(scope, exc)
                                cd_note = f" Cooling down for {retry_after_seconds}s." if retry_after_seconds else ""
                                if sc_row is None:
                                    return LiveMatchScorecardResponse(
                                        external_id=ext_id,
                                        available=False,
                                        scorecard=None,
                                        fetched_at=None,
                                        stale=False,
                                        quota_exhausted=exc.code == "quota_exhausted",
                                        provider_status=exc.code,
                                        provider_enabled=provider_enabled,
                                        from_cache=True,
                                        retry_after_seconds=retry_after_seconds,
                                        message=f"{exc.message} No cached scorecard exists for this match.{cd_note}",
                                    )
                                stale = True
                                quota_exhausted = exc.code == "quota_exhausted"
                                provider_status = exc.code
                                message = f"{exc.message} Showing cached scorecard{_format_cached_timestamp(sc_row.fetched_at)}.{cd_note}"

    if sc_row is None or not isinstance(sc_row.scorecard_json, dict):
        return LiveMatchScorecardResponse(
            external_id=ext_id,
            available=False,
            scorecard=None,
            fetched_at=None,
            stale=stale,
            quota_exhausted=quota_exhausted,
            provider_status=provider_status,
            provider_enabled=provider_enabled,
            from_cache=True,
            retry_after_seconds=retry_after_seconds,
            message=message or "Scorecard is not available for this match on the current plan.",
        )

    sanitized_sc: dict[str, Any] = strip_apikey_recursive(sc_row.scorecard_json)
    sc_innings = sanitized_sc.get("scorecard")
    available = isinstance(sc_innings, list) and len(sc_innings) > 0
    return LiveMatchScorecardResponse(
        external_id=ext_id,
        available=available,
        scorecard=sanitized_sc if available else None,
        fetched_at=_as_utc(sc_row.fetched_at),
        stale=stale,
        quota_exhausted=quota_exhausted,
        provider_status=provider_status,
        provider_enabled=provider_enabled,
        from_cache=from_cache,
        retry_after_seconds=retry_after_seconds,
        message=message or (None if available else "Scorecard data is empty for this match."),
    )


# ─── Interactive Real Match Centre Endpoints (ZERO outbound provider calls) ───

async def _resolve_cached_external_match(db: AsyncSession, external_id: str) -> ExternalMatch:
    ext_id = (external_id or "").strip()
    if not ext_id:
        raise HTTPException(status_code=400, detail="external_id is required.")
    row = (
        await db.execute(
            select(ExternalMatch).where(
                ExternalMatch.provider == PROVIDER_CRICKETDATA,
                ExternalMatch.external_id == ext_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Real match not found in cache.")
    return row


class RealChatPostRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    text: str


class RealPredictionPostRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    predicted_winner: str


class RealVotePostRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    team_choice: str


class RealAskRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    question: str


@router.get("/leaderboard")
async def get_real_global_leaderboard(db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Overall leaderboard across scored real CricketData match winner predictions."""
    board = await get_overall_real_leaderboard(db)
    pending = await get_overall_real_pending_predictions_count(db)
    return {"source": "real", "leaderboard": board, "pending_predictions": pending}


@router.get("/matches/{external_id}/chat")
async def list_real_match_chat(
    external_id: str,
    limit: int = Query(50, ge=1, le=100),
    before: Optional[int] = Query(None, gt=0),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    match_row = await _resolve_cached_external_match(db, external_id)
    return await get_real_chat_history(db, match_row, limit=limit, before=before)


@router.post("/matches/{external_id}/chat", status_code=http_status.HTTP_201_CREATED)
async def post_real_match_chat(
    external_id: str,
    request: RealChatPostRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    match_row = await _resolve_cached_external_match(db, external_id)
    saved = await post_real_chat_message(db, match_row, current_user, request.text)
    room_key = real_match_room_key(match_row.provider, match_row.external_id)
    try:
        await ws_manager.broadcast_room(
            room_key,
            {"type": "chat_message", "external_id": match_row.external_id, "message": saved},
        )
    except Exception:
        pass
    return saved


@router.get("/matches/{external_id}/predictions")
async def get_real_match_predictions(
    external_id: str,
    current_user: Optional[User] = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    match_row = await _resolve_cached_external_match(db, external_id)
    return await get_real_prediction_state(db, match_row, user_id=current_user.id if current_user else None)


@router.post("/matches/{external_id}/predictions", status_code=http_status.HTTP_201_CREATED)
async def create_real_match_prediction(
    external_id: str,
    request: RealPredictionPostRequest,
    current_fan: User = Depends(get_current_fan),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    match_row = await _resolve_cached_external_match(db, external_id)
    return await submit_real_prediction(db, match_row, current_fan, request.predicted_winner)


@router.get("/matches/{external_id}/leaderboard")
async def get_real_match_lb(
    external_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    match_row = await _resolve_cached_external_match(db, external_id)
    board = await get_real_match_leaderboard(db, match_row)
    pending = await get_real_match_pending_predictions_count(db, match_row)
    return {
        "source": "real",
        "external_id": match_row.external_id,
        "leaderboard": board,
        "pending_predictions": pending,
    }


@router.get("/matches/{external_id}/commentary")
async def get_real_match_commentary_route(
    external_id: str,
    limit: int = Query(20, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Snapshot-grounded AI / match-state commentary (ZERO outbound CricketData calls)."""
    match_row = await _resolve_cached_external_match(db, external_id)
    payload, new_entry = await get_real_match_commentary(db, match_row, limit=limit)
    if new_entry is not None:
        room_key = real_match_room_key(match_row.provider, match_row.external_id)
        try:
            await ws_manager.broadcast_room(
                room_key,
                {
                    "type": "commentary_update",
                    "external_id": match_row.external_id,
                    "entry": new_entry,
                },
            )
        except Exception:
            pass
    return payload


@router.get("/matches/{external_id}/votes")
async def get_real_match_votes(
    external_id: str,
    current_user: Optional[User] = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    match_row = await _resolve_cached_external_match(db, external_id)
    return await get_real_vote_summary(db, match_row, user_id=current_user.id if current_user else None)


@router.post("/matches/{external_id}/votes")
async def cast_real_match_vote(
    external_id: str,
    request: RealVotePostRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    match_row = await _resolve_cached_external_match(db, external_id)
    summary = await submit_real_vote(db, match_row, current_user, request.team_choice)
    room_key = real_match_room_key(match_row.provider, match_row.external_id)
    try:
        await ws_manager.broadcast_room(
            room_key,
            {"type": "vote_update", "external_id": match_row.external_id, "votes": summary},
        )
    except Exception:
        pass
    return summary


@router.get("/matches/{external_id}/analytics")
async def get_real_match_analytics_route(
    external_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    match_row = await _resolve_cached_external_match(db, external_id)
    return await get_real_match_analytics(db, match_row)


@router.get("/matches/{external_id}/summary")
async def get_real_match_summary_route(
    external_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    match_row = await _resolve_cached_external_match(db, external_id)
    return await build_real_match_summary(db, match_row)


@router.post("/matches/{external_id}/ask")
async def ask_real_match_route(
    external_id: str,
    request: RealAskRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    match_row = await _resolve_cached_external_match(db, external_id)
    return await answer_real_match_question(db, match_row, request.question)
