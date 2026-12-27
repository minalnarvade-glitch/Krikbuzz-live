"""Persistence & quota-tracking service for CricketData (CricAPI) external matches.

Stores provider matches strictly in additive cache tables (`external_matches`,
`external_match_scorecards`, `provider_usage_logs`) — never touches internal
demo/scoring tables (`matches`, `ball_events`, `predictions`, `chat_messages`).
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import ExternalMatch, ExternalMatchScorecard, ProviderUsageLog
from services.cricketdata_client import strip_apikey_recursive

PROVIDER_CRICKETDATA = "cricketdata"

_COMPLETED_STATUS_RE = re.compile(
    r"(\bwon\b(?!\s+(?:the\s+)?toss\b)|\bmatch\s+(?:tied|drawn|abandoned|cancelled|canceled|over|ended)\b"
    r"|\bno\s+result\b|\bcalled\s+off\b|\bwalkover\b|\babandoned\s+due\s+to\b|\bresult\s*:)",
    re.IGNORECASE,
)
_UPCOMING_STATUS_RE = re.compile(
    r"(\bmatch\s+not\s+started\b|\bnot\s+started\b|\bstarts?\s+(?:at|in|on)\b|\bscheduled\b|\bupcoming\b)",
    re.IGNORECASE,
)
_BRACKET_SHORT_RE = re.compile(r"\s*\[([A-Za-z0-9._ -]{0,12})\]\s*$")
_SCORE_PART_RE = re.compile(
    r"^\s*(?P<runs>\d+)\s*(?:/\s*(?P<wkts>\d+)|\s+all\s+out)?\s*(?:\(\s*(?P<overs>\d+(?:\.\d+)?)\s*(?:ov(?:ers?)?)?\s*\))?\s*$",
    re.IGNORECASE,
)
_RICHER_SOURCE_KEYS = frozenset({"score", "teams", "venue", "series_id", "fantasyEnabled", "bbbEnabled"})


def normalize_match_status(
    match_started: bool,
    match_ended: bool,
    status_text: Optional[str] = None,
) -> str:
    """Classify match status using `match_ended`, provider `status_text`, and `match_started`.

    Never blindly marks a match as LIVE when `match_ended` is True or when the
    provider's status text clearly indicates a completed or not-started match.
    """
    if match_ended:
        return "completed"
    text = (status_text or "").strip()
    if text:
        if _COMPLETED_STATUS_RE.search(text):
            return "completed"
        if _UPCOMING_STATUS_RE.search(text):
            return "upcoming"
    if match_started:
        return "live"
    return "upcoming"


def _parse_gmt_timestamp(raw: Any) -> Optional[datetime]:
    if not raw or not isinstance(raw, str):
        return None
    cleaned = raw.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(cleaned)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _as_bool(value: Any) -> bool:
    return bool(value) if isinstance(value, bool) else str(value).strip().lower() in ("1", "true", "yes")


def _safe_str(value: Any, max_len: int) -> Optional[str]:
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    return s[:max_len]


def normalize_match_type(raw: Any) -> Optional[str]:
    """Normalize known CricketData formats (`odi`, `t20`, `test`); empty stays None."""
    cleaned = _safe_str(raw, 32)
    if not cleaned:
        return None
    low = cleaned.lower()
    if low in ("odi", "one day", "one-day", "odis"):
        return "odi"
    if low in ("t20", "t20i", "twenty20", "t20s"):
        return "t20"
    if low in ("test", "tests"):
        return "test"
    return low


def parse_bracketed_team(raw: Any) -> tuple[Optional[str], Optional[str]]:
    """Split `'Australia [AUS]'` -> `('Australia', 'AUS')` safely without corrupting odd strings."""
    text = _safe_str(raw, 120)
    if not text:
        return None, None
    match = _BRACKET_SHORT_RE.search(text)
    if not match:
        return text, None
    name = text[: match.start()].strip()
    short = match.group(1).strip().upper() or None
    if not name:
        return text, None
    return name, short


def parse_cricscore_score_text(team_name: Optional[str], score_text: Any) -> list[dict[str, Any]]:
    """Parse `cricScore` text scores like `'214/7 (68.1)'` or multi-innings `'a & b'`.

    Empty/unparseable scores return `[]` (not yet batted), never fabricated `0/0`.
    """
    text = _safe_str(score_text, 160)
    if not text:
        return []
    parts = [p.strip() for p in text.split("&") if p.strip()]
    parsed: list[dict[str, Any]] = []
    for idx, part in enumerate(parts, start=1):
        m = _SCORE_PART_RE.match(part)
        if not m:
            continue
        entry: dict[str, Any] = {
            "r": int(m.group("runs")),
            "inning": f"{team_name} Inning {idx}" if team_name else f"Inning {idx}",
        }
        if m.group("wkts") is not None:
            entry["w"] = int(m.group("wkts"))
        elif "all out" in part.lower():
            entry["w"] = 10
        if m.group("overs") is not None:
            entry["o"] = float(m.group("overs"))
        parsed.append(entry)
    return parsed


def normalize_cricscore_status(
    ms: Any,
    status_text: Optional[str] = None,
) -> tuple[str, bool, bool]:
    """Map `cricScore.ms` (`live`/`fixture`/`result`) with Phase F `status_text` safeguards."""
    ms_low = str(ms or "").strip().lower()
    text = (status_text or "").strip()

    if ms_low == "result":
        return "completed", True, True
    if ms_low == "live":
        if text and _COMPLETED_STATUS_RE.search(text):
            return "completed", True, True
        return "live", True, False
    if ms_low == "fixture":
        if text and _COMPLETED_STATUS_RE.search(text):
            return "completed", True, True
        return "upcoming", False, False

    norm = normalize_match_status(False, False, text)
    if norm == "completed":
        return "completed", True, True
    if norm == "live":
        return "live", True, False
    return "upcoming", False, False


def _build_cricscore_match_name(
    team1: Optional[str],
    team2: Optional[str],
    series: Optional[str],
    external_id: str,
) -> str:
    if team1 and team2:
        if team1.lower() == team2.lower():
            base = team1
        else:
            base = f"{team1} vs {team2}"
    else:
        base = team1 or team2 or f"Match {external_id}"

    if series:
        s_low = series.lower()
        if s_low != base.lower() and base.lower() not in s_low:
            return f"{base}, {series}"[:255]
    return base[:255]


def _is_richer_raw_payload(payload: Optional[dict[str, Any]]) -> bool:
    if not isinstance(payload, dict):
        return False
    if payload.get("_source") == "cricScore":
        return False
    return any(k in payload for k in _RICHER_SOURCE_KEYS)


def _merge_team_info(
    existing: Optional[list[Any]],
    incoming: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not existing:
        return incoming
    merged: list[dict[str, Any]] = [
        dict(e) if isinstance(e, dict) else e for e in existing
    ]
    by_name = {
        str(e.get("name", "")).strip().lower(): e
        for e in merged
        if isinstance(e, dict) and e.get("name")
    }
    for inc in incoming:
        key = str(inc.get("name", "")).strip().lower()
        if not key:
            continue
        if key in by_name:
            target = by_name[key]
            if not target.get("shortname") and inc.get("shortname"):
                target["shortname"] = inc["shortname"]
            if not target.get("img") and inc.get("img"):
                target["img"] = inc["img"]
        else:
            merged.append(inc)
            by_name[key] = inc
    return merged


def parse_cricscore_item(raw_item: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Parse & sanitize one `GET /v1/cricScore` item into normalized `ExternalMatch` fields."""
    if not isinstance(raw_item, dict):
        return None
    clean_item = strip_apikey_recursive(raw_item)
    external_id = _safe_str(clean_item.get("id"), 80)
    if not external_id:
        return None

    team1, short1 = parse_bracketed_team(clean_item.get("t1"))
    team2, short2 = parse_bracketed_team(clean_item.get("t2"))
    series = _safe_str(clean_item.get("series"), 180)
    status_text = _safe_str(clean_item.get("status"), 255)
    match_type = normalize_match_type(clean_item.get("matchType"))
    normalized_status, match_started, match_ended = normalize_cricscore_status(
        clean_item.get("ms"), status_text
    )

    teams: list[str] = [t for t in (team1, team2) if t]
    team_info: list[dict[str, Any]] = []
    for t_name, t_short, img_key in ((team1, short1, "t1img"), (team2, short2, "t2img")):
        if not t_name:
            continue
        info_entry: dict[str, Any] = {"name": t_name}
        if t_short:
            info_entry["shortname"] = t_short
        img = _safe_str(clean_item.get(img_key), 500)
        if img:
            info_entry["img"] = img
        team_info.append(info_entry)

    score_entries = (
        parse_cricscore_score_text(team1, clean_item.get("t1s"))
        + parse_cricscore_score_text(team2, clean_item.get("t2s"))
    )

    return {
        "external_id": external_id,
        "name": _build_cricscore_match_name(team1, team2, series, external_id),
        "match_type": match_type,
        "status_text": status_text,
        "normalized_status": normalized_status,
        "start_time_gmt": _parse_gmt_timestamp(
            clean_item.get("dateTimeGMT") or clean_item.get("date")
        ),
        "teams_json": teams,
        "team_info_json": team_info,
        "score_json": score_entries,
        "match_started": match_started,
        "match_ended": match_ended,
        "clean_item": clean_item,
    }


async def upsert_external_match(
    db: AsyncSession,
    raw_item: dict[str, Any],
    *,
    provider: str = PROVIDER_CRICKETDATA,
    commit: bool = True,
) -> Optional[ExternalMatch]:
    """Idempotently insert or update a single provider match keyed by (provider, external_id)."""
    if not isinstance(raw_item, dict):
        return None

    clean_item = strip_apikey_recursive(raw_item)
    external_id = _safe_str(clean_item.get("id"), 80)
    if not external_id:
        return None

    name = _safe_str(clean_item.get("name"), 255) or f"Match {external_id}"
    status_text = _safe_str(clean_item.get("status"), 255)
    match_started = _as_bool(clean_item.get("matchStarted"))
    match_ended = _as_bool(clean_item.get("matchEnded"))
    normalized_status = normalize_match_status(match_started, match_ended, status_text)
    now = datetime.now(timezone.utc)

    res = await db.execute(
        select(ExternalMatch).where(
            ExternalMatch.provider == provider,
            ExternalMatch.external_id == external_id,
        )
    )
    row = res.scalar_one_or_none()

    fields = {
        "series_id": _safe_str(clean_item.get("series_id"), 80),
        "name": name,
        "match_type": _safe_str(clean_item.get("matchType"), 32),
        "status_text": status_text,
        "normalized_status": normalized_status,
        "venue": _safe_str(clean_item.get("venue"), 255),
        "start_time_gmt": _parse_gmt_timestamp(
            clean_item.get("dateTimeGMT") or clean_item.get("date")
        ),
        "teams_json": clean_item.get("teams") if isinstance(clean_item.get("teams"), list) else None,
        "team_info_json": clean_item.get("teamInfo") if isinstance(clean_item.get("teamInfo"), list) else None,
        "score_json": clean_item.get("score") if isinstance(clean_item.get("score"), list) else None,
        "toss_winner": _safe_str(clean_item.get("tossWinner"), 120),
        "toss_choice": _safe_str(clean_item.get("tossChoice"), 40),
        "match_winner": _safe_str(clean_item.get("matchWinner"), 120),
        "fantasy_enabled": _as_bool(clean_item.get("fantasyEnabled")),
        "bbb_enabled": _as_bool(clean_item.get("bbbEnabled")),
        "has_squad": _as_bool(clean_item.get("hasSquad")),
        "match_started": match_started,
        "match_ended": match_ended,
        "raw_payload": clean_item,
        "last_synced_at": now,
    }

    if row is None:
        row = ExternalMatch(provider=provider, external_id=external_id, **fields)
        db.add(row)
    else:
        for k, v in fields.items():
            # Preserve valid cached metadata & scores when incoming payload omits keys or sends empty score arrays
            if v is None and k in (
                "toss_winner",
                "toss_choice",
                "match_winner",
                "score_json",
                "series_id",
                "match_type",
                "status_text",
                "venue",
                "start_time_gmt",
                "teams_json",
                "team_info_json",
            ):
                continue
            if k == "score_json" and isinstance(v, list) and len(v) == 0 and row.score_json:
                continue
            if k == "teams_json" and isinstance(v, list) and len(v) == 0 and row.teams_json:
                continue
            # Never revert a known completed match back to live/upcoming
            if row.match_ended and k in ("match_ended", "normalized_status"):
                if k == "match_ended" and not v:
                    continue
                if k == "normalized_status" and v != "completed":
                    continue
            setattr(row, k, v)
        row.updated_at = now

    if commit:
        await db.commit()
        await db.refresh(row)
    else:
        await db.flush()
    return row


async def upsert_external_matches(
    db: AsyncSession,
    raw_items: list[dict[str, Any]],
    *,
    provider: str = PROVIDER_CRICKETDATA,
) -> list[ExternalMatch]:
    """Idempotently upsert a batch of provider matches in a single transaction."""
    saved: list[ExternalMatch] = []
    seen_ids: set[str] = set()
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        ext_id = _safe_str(item.get("id"), 80)
        if not ext_id or ext_id in seen_ids:
            continue
        seen_ids.add(ext_id)
        row = await upsert_external_match(db, item, provider=provider, commit=False)
        if row is not None:
            saved.append(row)

    await db.commit()
    for row in saved:
        await db.refresh(row)
    return saved


async def upsert_cricscore_match(
    db: AsyncSession,
    raw_item: dict[str, Any],
    *,
    provider: str = PROVIDER_CRICKETDATA,
    commit: bool = True,
) -> Optional[ExternalMatch]:
    """Idempotently upsert one `cricScore` fixture WITHOUT clobbering richer provider records."""
    parsed = parse_cricscore_item(raw_item)
    if parsed is None:
        return None

    external_id = parsed["external_id"]
    clean_item = parsed["clean_item"]
    now = datetime.now(timezone.utc)

    res = await db.execute(
        select(ExternalMatch).where(
            ExternalMatch.provider == provider,
            ExternalMatch.external_id == external_id,
        )
    )
    row = res.scalar_one_or_none()

    if row is None:
        row = ExternalMatch(
            provider=provider,
            external_id=external_id,
            name=parsed["name"],
            match_type=parsed["match_type"],
            status_text=parsed["status_text"],
            normalized_status=parsed["normalized_status"],
            start_time_gmt=parsed["start_time_gmt"],
            teams_json=parsed["teams_json"] or None,
            team_info_json=parsed["team_info_json"] or None,
            score_json=parsed["score_json"] or None,
            match_started=parsed["match_started"],
            match_ended=parsed["match_ended"],
            raw_payload={"_source": "cricScore", "cricscore_snapshot": clean_item, **clean_item},
            last_synced_at=now,
        )
        db.add(row)
    else:
        existing_richer = _is_richer_raw_payload(row.raw_payload)
        # Never overwrite richer match names, structured scores, or metadata with cricScore defaults
        if not existing_richer or not row.name:
            row.name = parsed["name"]
        if parsed["match_type"] is not None:
            row.match_type = parsed["match_type"]
        if parsed["start_time_gmt"] is not None and not existing_richer:
            row.start_time_gmt = parsed["start_time_gmt"]
        elif row.start_time_gmt is None and parsed["start_time_gmt"] is not None:
            row.start_time_gmt = parsed["start_time_gmt"]

        if parsed["teams_json"] and (not existing_richer or not row.teams_json):
            row.teams_json = parsed["teams_json"]
        if parsed["team_info_json"]:
            row.team_info_json = _merge_team_info(row.team_info_json, parsed["team_info_json"])

        if parsed["score_json"] and (not existing_richer or not row.score_json):
            row.score_json = parsed["score_json"]

        # Update status/live progress without reverting a known completed match
        if not row.match_ended:
            if parsed["status_text"] is not None:
                row.status_text = parsed["status_text"]
            row.normalized_status = parsed["normalized_status"]
            row.match_started = bool(row.match_started or parsed["match_started"])
            row.match_ended = bool(parsed["match_ended"])
        elif row.normalized_status != "completed":
            row.normalized_status = "completed"

        if existing_richer:
            merged_raw = dict(row.raw_payload or {})
            merged_raw["cricscore_snapshot"] = clean_item
            row.raw_payload = strip_apikey_recursive(merged_raw)
        else:
            row.raw_payload = {"_source": "cricScore", "cricscore_snapshot": clean_item, **clean_item}

        row.last_synced_at = now
        row.updated_at = now

    if commit:
        await db.commit()
        await db.refresh(row)
    else:
        await db.flush()
    return row


async def upsert_cricscore_matches(
    db: AsyncSession,
    raw_items: list[dict[str, Any]],
    *,
    provider: str = PROVIDER_CRICKETDATA,
) -> list[ExternalMatch]:
    """Idempotently upsert a batch of `cricScore` matches in a single transaction."""
    saved: list[ExternalMatch] = []
    seen_ids: set[str] = set()
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        ext_id = _safe_str(item.get("id"), 80)
        if not ext_id or ext_id in seen_ids:
            continue
        seen_ids.add(ext_id)
        row = await upsert_cricscore_match(db, item, provider=provider, commit=False)
        if row is not None:
            saved.append(row)

    await db.commit()
    for row in saved:
        await db.refresh(row)
    return saved


async def fetch_all_current_matches_pages(
    db: AsyncSession,
    client: Any,
    *,
    max_pages: int = 4,
    provider: str = PROVIDER_CRICKETDATA,
    can_fetch_page: Optional[Any] = None,
    on_page_fetched: Optional[Any] = None,
) -> dict[str, Any]:
    """Bounded, quota-safe paginator for CricketData `currentMatches` (`offset` + `info.totalRows`).

    Does NOT automatically run on list reads — callers must opt in explicitly so Free-tier
    quota is never consumed unintentionally. Stops immediately when `offset >= totalRows`,
    an empty page returns, `max_pages` is reached, or `can_fetch_page()` returns False.
    """
    cap = max(1, int(max_pages))
    offset = 0
    pages_fetched = 0
    total_rows_reported: Optional[int] = None
    seen_ids: set[str] = set()
    upserted_count = 0
    truncated_by_limit = False

    while pages_fetched < cap:
        if can_fetch_page is not None:
            allowed = await can_fetch_page()
            if not allowed:
                truncated_by_limit = True
                break

        payload = await client.current_matches(offset=offset)
        pages_fetched += 1
        if on_page_fetched is not None:
            await on_page_fetched(payload)

        info = payload.get("info")
        if isinstance(info, dict):
            raw_total = info.get("totalRows")
            if isinstance(raw_total, int) and not isinstance(raw_total, bool) and raw_total >= 0:
                total_rows_reported = raw_total

        items = payload.get("data") or []
        if not isinstance(items, list) or len(items) == 0:
            break

        unique_batch: list[dict[str, Any]] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            ext_id = _safe_str(item.get("id"), 80)
            if not ext_id or ext_id in seen_ids:
                continue
            seen_ids.add(ext_id)
            unique_batch.append(item)

        if unique_batch:
            saved = await upsert_external_matches(db, unique_batch, provider=provider)
            upserted_count += len(saved)

        offset += len(items)
        if total_rows_reported is not None and offset >= total_rows_reported:
            break
        if total_rows_reported is None and len(items) < 25:
            break
    else:
        if total_rows_reported is not None and offset < total_rows_reported:
            truncated_by_limit = True

    return {
        "pages_fetched": pages_fetched,
        "unique_items": len(seen_ids),
        "upserted_count": upserted_count,
        "total_rows_reported": total_rows_reported,
        "truncated_by_limit": truncated_by_limit,
    }


async def upsert_external_scorecard(
    db: AsyncSession,
    external_match: ExternalMatch,
    raw_data: dict[str, Any],
) -> ExternalMatchScorecard:
    """Persist sanitized scorecard JSON; flags `has_scorecard=True` only if non-empty."""
    clean_data = strip_apikey_recursive(raw_data)
    sc_list = clean_data.get("scorecard") if isinstance(clean_data, dict) else None
    has_non_empty = isinstance(sc_list, list) and len(sc_list) > 0
    now = datetime.now(timezone.utc)

    res = await db.execute(
        select(ExternalMatchScorecard).where(
            ExternalMatchScorecard.external_match_id == external_match.id
        )
    )
    row = res.scalar_one_or_none()
    if row is None:
        row = ExternalMatchScorecard(
            external_match_id=external_match.id,
            scorecard_json=clean_data,
            fetched_at=now,
        )
        db.add(row)
        external_match.has_scorecard = has_non_empty
    else:
        existing_sc = row.scorecard_json.get("scorecard") if isinstance(row.scorecard_json, dict) else None
        existing_has_data = isinstance(existing_sc, list) and len(existing_sc) > 0
        # Never overwrite a valid cached scorecard with an empty/degraded payload
        if has_non_empty or not existing_has_data:
            row.scorecard_json = clean_data
            row.fetched_at = now
            external_match.has_scorecard = has_non_empty

    external_match.updated_at = now
    await db.commit()
    await db.refresh(row)
    return row


async def get_daily_usage(
    db: AsyncSession,
    *,
    provider: str = PROVIDER_CRICKETDATA,
    usage_date: Optional[date] = None,
) -> int:
    target_date = usage_date or datetime.now(timezone.utc).date()
    res = await db.execute(
        select(ProviderUsageLog.hits_count).where(
            ProviderUsageLog.provider == provider,
            ProviderUsageLog.usage_date == target_date,
        )
    )
    return int(res.scalar_one_or_none() or 0)


async def increment_daily_usage(
    db: AsyncSession,
    *,
    provider: str = PROVIDER_CRICKETDATA,
    usage_date: Optional[date] = None,
) -> int:
    target_date = usage_date or datetime.now(timezone.utc).date()
    res = await db.execute(
        select(ProviderUsageLog).where(
            ProviderUsageLog.provider == provider,
            ProviderUsageLog.usage_date == target_date,
        )
    )
    row = res.scalar_one_or_none()
    if row is None:
        row = ProviderUsageLog(provider=provider, usage_date=target_date, hits_count=1)
        db.add(row)
    else:
        row.hits_count += 1
    await db.commit()
    return int(row.hits_count)
