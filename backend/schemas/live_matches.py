"""Pydantic v2 response schemas for real CricketData (CricAPI) REST endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict


class LiveMatchCapabilities(BaseModel):
    scorecard_supported: bool = False
    ball_by_ball: bool = False
    predictions: bool = False
    ai_ball_commentary: bool = False
    over_by_over_analytics: bool = False


class LiveMatchItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    source: Literal["real"] = "real"
    provider: str
    external_id: str
    series_id: Optional[str] = None
    name: str
    match_type: Optional[str] = None
    status_text: Optional[str] = None
    normalized_status: str
    venue: Optional[str] = None
    start_time_gmt: Optional[datetime] = None
    teams: list[Any] = []
    team_info: list[Any] = []
    score: list[Any] = []
    toss_winner: Optional[str] = None
    toss_choice: Optional[str] = None
    match_winner: Optional[str] = None
    fantasy_enabled: bool = False
    bbb_enabled: bool = False
    has_squad: bool = False
    has_scorecard: bool = False
    match_started: bool = False
    match_ended: bool = False
    last_synced_at: Optional[datetime] = None


class LiveMatchesListResponse(BaseModel):
    source: Literal["real"] = "real"
    matches: list[LiveMatchItem]
    total: int
    offset: int
    limit: int
    status_filter: str
    stale: bool = False
    quota_exhausted: bool = False
    provider_status: str = "ok"
    provider_enabled: bool = True
    last_successful_refresh: Optional[datetime] = None
    retry_after_seconds: Optional[int] = None
    message: Optional[str] = None


class LiveMatchDetailResponse(BaseModel):
    source: Literal["real"] = "real"
    match: LiveMatchItem
    stale: bool = False
    quota_exhausted: bool = False
    provider_status: str = "ok"
    provider_enabled: bool = True
    from_cache: bool = True
    retry_after_seconds: Optional[int] = None
    capabilities: LiveMatchCapabilities
    message: Optional[str] = None


class LiveMatchScorecardResponse(BaseModel):
    source: Literal["real"] = "real"
    external_id: str
    available: bool
    scorecard: Optional[dict[str, Any]] = None
    fetched_at: Optional[datetime] = None
    stale: bool = False
    quota_exhausted: bool = False
    provider_status: str = "ok"
    provider_enabled: bool = True
    from_cache: bool = True
    retry_after_seconds: Optional[int] = None
    message: Optional[str] = None


class LiveProviderStatusResponse(BaseModel):
    provider: str = "cricketdata"
    plan_assumption: str = "lifetime_free_100_per_day"
    enabled: bool
    configured: bool
    daily_hits_used: int
    daily_soft_limit: int
    remaining_soft_quota: int
    cached_matches_count: int
    last_successful_refresh: Optional[datetime] = None
    cache_fresh: bool
    list_ttl_seconds: int
    match_ttl_seconds: int
    scorecard_ttl_seconds: int
    timeout_cooldown_active: bool = False
    retry_after_seconds: Optional[int] = None
    last_error_code: Optional[str] = None
