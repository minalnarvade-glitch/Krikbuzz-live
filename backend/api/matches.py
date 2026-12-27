"""Match listing, match centre snapshot, ball replay history, and admin simulator routes."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.deps import get_current_admin, get_current_fan, get_current_user, get_optional_user
from db.models import Match, MatchProgress, MatchState, Team, User
from db.session import get_db
from services.analytics import (
    calculate_win_probability,
    get_match_analytics,
    get_match_player_stats,
)
from services.ask_match import answer_match_question
from services.chat import get_chat_history, post_chat_message
from services.commentary import get_match_commentary
from services.predictions import (
    get_match_leaderboard,
    get_over_prediction_state,
    submit_prediction as create_prediction,
)
from services.ws_manager import ws_manager
from services.scorecard import compute_fall_of_wickets, compute_scorecard, get_balls_since
from services.scoring_engine import build_progress_dict
from services.simulator import DEMO_SLUG, demo_simulator, ensure_demo_match, resolve_match

router = APIRouter(prefix="/api/matches", tags=["matches"])


def _team_summary(team: Optional[Team]) -> Optional[Dict[str, Any]]:
    if team is None:
        return None
    return {"id": team.id, "name": team.name, "short_name": team.short_name, "city": team.city}


@router.get("")
async def list_matches(
    status: Optional[str] = Query(None),
    limit: int = Query(20, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
) -> List[Dict[str, Any]]:
    """List active and non-archived matches (live `demo` match listed first)."""
    query = (
        select(Match)
        .where(Match.slug.is_(None) | (~Match.slug.like("demo-archive-%")))
        .order_by(Match.created_at.desc(), Match.id.desc())
        .limit(limit)
    )
    if status:
        query = query.where(Match.status == status)

    matches = list((await db.execute(query)).scalars().all())
    if not matches:
        return []

    matches.sort(key=lambda m: 0 if m.slug == DEMO_SLUG else 1)

    team_ids = {m.team_a_id for m in matches} | {m.team_b_id for m in matches}
    teams = {t.id: t for t in (await db.execute(select(Team).where(Team.id.in_(team_ids)))).scalars().all()}

    out: List[Dict[str, Any]] = []
    for m in matches:
        sc = await compute_scorecard(db, m.id)
        curr = (sc.get("innings") or {}).get(f"inning_{m.current_inning}") or {}
        out.append(
            {
                "id": m.id,
                "slug": m.slug,
                "public_id": m.slug or str(m.id),
                "team_a": _team_summary(teams.get(m.team_a_id)),
                "team_b": _team_summary(teams.get(m.team_b_id)),
                "overs": m.overs,
                "match_type": m.match_type,
                "venue": m.venue,
                "status": m.status.value,
                "match_state": m.match_state.value,
                "current_inning": m.current_inning,
                "runs": curr.get("total_runs", 0),
                "wickets": curr.get("wickets", 0),
                "current_overs": curr.get("overs", "0.0"),
                "legal_balls": curr.get("legal_balls", 0),
                "run_rate": curr.get("current_run_rate", 0.0),
                "target": curr.get("target"),
                "result": m.result,
            }
        )
    return out


@router.get("/{match_ref}")
async def get_match(match_ref: str, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """Return authoritative live snapshot for `demo` or integer match ID."""
    match = await resolve_match(db, match_ref)
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found.")

    teams = {
        t.id: t
        for t in (
            await db.execute(select(Team).where(Team.id.in_([match.team_a_id, match.team_b_id])))
        ).scalars().all()
    }
    scorecard = await compute_scorecard(db, match.id)
    inn_map = scorecard.get("innings") or {}
    curr_inn = inn_map.get(f"inning_{match.current_inning}") or {}
    inn2 = inn_map.get("inning_2") or {}

    prog = (
        await db.execute(select(MatchProgress).where(MatchProgress.match_id == match.id))
    ).scalar_one_or_none()
    prog_dict = await build_progress_dict(db, match.id, match.current_inning, prog)

    bat_id = curr_inn.get("batting_team_id") or prog_dict.get("batting_team_id")
    bowl_id = curr_inn.get("bowling_team_id") or prog_dict.get("bowling_team_id")

    return {
        "id": match.id,
        "slug": match.slug,
        "public_id": match.slug or str(match.id),
        "team_a": _team_summary(teams.get(match.team_a_id)),
        "team_b": _team_summary(teams.get(match.team_b_id)),
        "batting_team": _team_summary(teams.get(bat_id)) if bat_id else None,
        "bowling_team": _team_summary(teams.get(bowl_id)) if bowl_id else None,
        "overs": match.overs,
        "match_type": match.match_type,
        "venue": match.venue,
        "status": match.status.value,
        "match_state": match.match_state.value,
        "current_inning": match.current_inning,
        "runs": curr_inn.get("total_runs", 0),
        "wickets": curr_inn.get("wickets", 0),
        "current_overs": curr_inn.get("overs", "0.0"),
        "legal_balls": curr_inn.get("legal_balls", 0),
        "run_rate": curr_inn.get("current_run_rate", 0.0),
        "target": inn2.get("target") if match.current_inning == 2 else None,
        "result": match.result,
        "scorecard": scorecard,
        "progress": prog_dict,
        "fall_of_wickets": {
            "inning_1": await compute_fall_of_wickets(db, match.id, 1),
            "inning_2": await compute_fall_of_wickets(db, match.id, 2) if match.current_inning == 2 else [],
        },
    }


@router.get("/{match_ref}/balls")
async def get_match_balls(
    match_ref: str,
    since: int = Query(0, ge=0, description="Return persisted balls with sequence_number > since"),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Exact Round 2 ball history endpoint."""
    match = await resolve_match(db, match_ref)
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found.")
    return {"balls": await get_balls_since(db, match.id, since=since)}


@router.post("/{match_ref}/simulate")
async def start_simulator(
    match_ref: str,
    admin: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Admin-only simulator control endpoint (single-task idempotent)."""
    if match_ref.strip() == DEMO_SLUG:
        match = await ensure_demo_match(db)
    else:
        match = await resolve_match(db, match_ref)
        if match is None:
            raise HTTPException(status_code=404, detail="Match not found.")

    if match.match_state == MatchState.scheduled:
        raise HTTPException(status_code=400, detail="Match is not live yet.")

    result = await demo_simulator.start(match_id=match.id, slug=match.slug)
    return {**result, "public_id": match.slug or str(match.id)}


class PredictionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    innings: int
    over: int
    bucket: str


@router.post("/{match_ref}/predictions", status_code=status.HTTP_201_CREATED)
async def post_prediction(
    match_ref: str,
    request: PredictionCreateRequest,
    current_fan: User = Depends(get_current_fan),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Submit a fan next-over run-bucket prediction ('0-5', '6-10', '11+')."""
    match = await resolve_match(db, match_ref)
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found.")
    return await create_prediction(
        db=db,
        match=match,
        user=current_fan,
        innings=request.innings,
        over_number=request.over,
        bucket=request.bucket,
    )


@router.get("/{match_ref}/predictions/status")
async def get_prediction_status(
    match_ref: str,
    innings: int = Query(..., ge=1, le=2),
    over: int = Query(..., ge=0),
    current_user: Optional[User] = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Return over prediction window status and only the requesting fan's own pick."""
    match = await resolve_match(db, match_ref)
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found.")
    return await get_over_prediction_state(
        db=db,
        match=match,
        innings=innings,
        over_number=over,
        user_id=current_user.id if current_user else None,
    )


@router.get("/{match_ref}/leaderboard")
async def get_leaderboard(
    match_ref: str,
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Return deterministic fan prediction leaderboard (no private data exposed)."""
    match = await resolve_match(db, match_ref)
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found.")
    return {"leaderboard": await get_match_leaderboard(db, match.id)}


class ChatMessageCreateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    text: str


@router.post("/{match_ref}/chat", status_code=status.HTTP_201_CREATED)
async def create_chat_message(
    match_ref: str,
    request: ChatMessageCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Post a moderated fan chat message (5 msgs / 10s limit; 422 on blocked content)."""
    match = await resolve_match(db, match_ref)
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found.")

    saved = await post_chat_message(db=db, match=match, user=current_user, raw_text=request.text)

    # Broadcast strictly after commit; never fail API response on WS issue
    try:
        await ws_manager.broadcast_match(
            match.id,
            {
                "type": "chat_message",
                "message": {
                    "id": saved["id"],
                    "user_name": saved["user_name"],
                    "name": saved["name"],
                    "text": saved["text"],
                    "created_at": saved["created_at"],
                },
            },
        )
    except Exception:
        pass

    return saved


@router.get("/{match_ref}/chat")
async def list_chat_messages(
    match_ref: str,
    limit: int = Query(50, ge=1, le=100),
    before: Optional[int] = Query(None, gt=0),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Return latest approved chat messages in chronological order."""
    match = await resolve_match(db, match_ref)
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found.")
    return await get_chat_history(db=db, match_id=match.id, limit=limit, before=before)


@router.get("/{match_ref}/commentary")
async def list_commentary(
    match_ref: str,
    innings: Optional[int] = Query(None, ge=1, le=2),
    since: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Return completed ball commentary chronologically."""
    match = await resolve_match(db, match_ref)
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found.")
    return {
        "commentary": await get_match_commentary(
            db=db, match_id=match.id, innings=innings, since=since, limit=limit
        )
    }


@router.get("/{match_ref}/innings-summary")
async def list_innings_summaries(
    match_ref: str,
    innings: Optional[int] = Query(None, ge=1, le=2),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Return G2 post-innings AI summaries (exactly 3 verified highlights per completed innings)."""
    from services.innings_summary import get_match_innings_summaries

    match = await resolve_match(db, match_ref)
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found.")
    return {"summaries": await get_match_innings_summaries(db, match.id, innings=innings)}


class AskMatchRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    question: str


@router.post("/{match_ref}/ask")
async def ask_match(
    match_ref: str,
    request: AskMatchRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Database-grounded Ask the Match endpoint (authenticated JWT required)."""
    match = await resolve_match(db, match_ref)
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found.")
    return await answer_match_question(
        db=db, match=match, user=current_user, raw_question=request.question
    )


@router.get("/{match_ref}/players/stats")
async def match_player_stats(
    match_ref: str,
    innings: Optional[int] = Query(None, ge=1, le=2),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Return batter & bowler statistics derived from persisted ball events."""
    match = await resolve_match(db, match_ref)
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found.")
    return await get_match_player_stats(db=db, match=match, innings=innings)


@router.get("/{match_ref}/analytics")
async def match_analytics(
    match_ref: str,
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Return over-by-over progression, powerplay, boundaries, extras, FOW, CRR & RRR."""
    match = await resolve_match(db, match_ref)
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found.")
    return await get_match_analytics(db=db, match=match)


@router.get("/{match_ref}/win-probability")
async def match_win_probability(
    match_ref: str,
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Return deterministic heuristic win-probability estimate (clearly flagged as estimate)."""
    match = await resolve_match(db, match_ref)
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found.")
    return await calculate_win_probability(db=db, match=match)
