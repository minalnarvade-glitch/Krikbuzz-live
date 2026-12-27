"""Canonical event-sourced cricket scoring engine (single source of truth)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Dict, Optional

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import (
    BallEvent,
    DismissalType,
    Innings,
    Match,
    MatchPlayer,
    MatchProgress,
    MatchState,
    MatchStatus,
    Player,
)
from services.scorecard import compute_fall_of_wickets, compute_scorecard, serialize_ball_event
from services.ws_manager import ws_manager


@dataclass(frozen=True)
class BallInput:
    """Validated input structure accepted by `record_ball_event()`."""

    runs: int = 0
    is_wide: bool = False
    is_no_ball: bool = False
    is_bye: bool = False
    is_leg_bye: bool = False
    extra_runs: int = 0
    is_wicket: bool = False
    dismissal_type: Optional[str] = None
    dismissed_player_id: Optional[int] = None
    striker_id: Optional[int] = None
    non_striker_id: Optional[int] = None
    bowler_id: Optional[int] = None
    event_id: Optional[str] = None


async def build_progress_dict(
    db: AsyncSession,
    match_id: int,
    current_inning: int,
    progress: Optional[MatchProgress],
) -> Dict[str, Any]:
    inn_res = await db.execute(
        select(Innings).where(Innings.match_id == match_id, Innings.innings_number == current_inning)
    )
    inn_row = inn_res.scalar_one_or_none()

    striker_id = progress.striker_id if progress else None
    non_striker_id = progress.non_striker_id if progress else None
    bowler_id = progress.current_bowler_id if progress else None

    pids = [pid for pid in (striker_id, non_striker_id, bowler_id) if pid]
    name_map: Dict[int, str] = {}
    if pids:
        p_res = await db.execute(select(Player.id, Player.name).where(Player.id.in_(pids)))
        name_map = {row.id: row.name for row in p_res.all()}

    return {
        "current_over": progress.current_over if progress else 0,
        "current_ball": progress.current_ball if progress else 0,
        "striker_id": striker_id,
        "non_striker_id": non_striker_id,
        "current_bowler_id": bowler_id,
        "striker_name": name_map.get(striker_id) if striker_id else None,
        "non_striker_name": name_map.get(non_striker_id) if non_striker_id else None,
        "bowler_name": name_map.get(bowler_id) if bowler_id else None,
        "batting_team_id": inn_row.batting_team_id if inn_row else None,
        "bowling_team_id": inn_row.bowling_team_id if inn_row else None,
        "innings_completed": bool(inn_row.is_completed) if inn_row else False,
    }


def _validate_ball_input(request: BallInput) -> None:
    if request.is_wide and request.is_no_ball:
        raise HTTPException(status_code=400, detail="Delivery cannot be both wide and no-ball.")
    if request.is_bye and request.is_leg_bye:
        raise HTTPException(status_code=400, detail="Delivery cannot be both bye and leg-bye.")
    if request.is_wide and (request.is_bye or request.is_leg_bye):
        raise HTTPException(status_code=400, detail="Wide cannot combine with bye or leg-bye.")
    if request.is_wide and request.runs != 0:
        raise HTTPException(status_code=400, detail="Runs must be 0 on a wide (use extra_runs).")
    if not request.is_wide and not request.is_no_ball and request.extra_runs != 0:
        raise HTTPException(status_code=400, detail="extra_runs must be 0 on a legal delivery.")
    if request.runs < 0 or request.extra_runs < 0:
        raise HTTPException(status_code=400, detail="Runs and extra_runs cannot be negative.")
    if request.is_wicket and not request.dismissal_type:
        raise HTTPException(status_code=400, detail="dismissal_type is required on a wicket.")
    if not request.is_wicket and request.dismissal_type:
        raise HTTPException(status_code=400, detail="dismissal_type must be omitted when not a wicket.")
    if request.dismissed_player_id and (not request.is_wicket or request.dismissal_type != "run_out"):
        raise HTTPException(status_code=400, detail="dismissed_player_id is only allowed for run-outs.")


async def record_ball_event(db: AsyncSession, match: Match, request: BallInput) -> Dict[str, Any]:
    """
    Atomically validate, persist, rotate strike, transition innings/match state,
    and return the authoritative derived scorecard.
    """
    _validate_ball_input(request)

    if match.status != MatchStatus.live or match.match_state not in (
        MatchState.innings_1,
        MatchState.innings_2,
    ):
        raise HTTPException(status_code=400, detail="Match is not in an active live innings.")

    match_id = match.id

    # Row-level locks prevent concurrent double-scoring races on PostgreSQL
    prog_res = await db.execute(
        select(MatchProgress).where(MatchProgress.match_id == match_id).with_for_update()
    )
    progress = prog_res.scalar_one_or_none()
    if progress is None:
        raise HTTPException(status_code=400, detail="Match progress is missing.")

    inn_res = await db.execute(
        select(Innings)
        .where(Innings.match_id == match_id, Innings.innings_number == match.current_inning)
        .with_for_update()
    )
    innings = inn_res.scalar_one_or_none()
    if innings is None:
        raise HTTPException(status_code=400, detail="Active innings record is missing.")

    # Idempotency check BEFORE any state mutation
    event_id = request.event_id or str(uuid.uuid4())
    dup_res = await db.execute(select(BallEvent).where(BallEvent.event_id == event_id))
    existing = dup_res.scalar_one_or_none()
    if existing is not None:
        return {
            "message": "Ball already recorded (duplicate).",
            "duplicate": True,
            "sequence_number": int(existing.sequence_number),
            "scored_inning": int(existing.inning),
            "scorecard": await compute_scorecard(db, match_id),
            "fall_of_wickets": await compute_fall_of_wickets(db, match_id, int(existing.inning)),
            "progress": await build_progress_dict(db, match_id, match.current_inning, progress),
        }

    striker_id = request.striker_id or progress.striker_id
    non_striker_id = request.non_striker_id or progress.non_striker_id
    bowler_id = request.bowler_id or progress.current_bowler_id

    if not (striker_id and non_striker_id and bowler_id):
        raise HTTPException(status_code=400, detail="Missing striker, non_striker, or bowler.")
    if striker_id == non_striker_id:
        raise HTTPException(status_code=400, detail="Striker and non-striker cannot be the same player.")
    if bowler_id in (striker_id, non_striker_id):
        raise HTTPException(status_code=400, detail="Bowler cannot also be batting.")

    # Ensure referenced players belong to this match squad
    squad_count_res = await db.execute(
        select(func.count())
        .select_from(MatchPlayer)
        .where(
            MatchPlayer.match_id == match_id,
            MatchPlayer.player_id.in_([striker_id, non_striker_id, bowler_id]),
        )
    )
    if squad_count_res.scalar() != 3:
        raise HTTPException(status_code=400, detail="One or more players are not in this match squad.")

    if (
        request.is_wicket
        and request.dismissal_type == "run_out"
        and request.dismissed_player_id is not None
        and request.dismissed_player_id not in (striker_id, non_striker_id)
    ):
        raise HTTPException(
            status_code=400,
            detail="dismissed_player_id must be either the striker or non-striker.",
        )

    dismissal: Optional[DismissalType] = None
    if request.dismissal_type:
        try:
            dismissal = DismissalType(request.dismissal_type)
        except ValueError:
            valid = [d.value for d in DismissalType]
            raise HTTPException(
                status_code=400,
                detail=f"Invalid dismissal_type '{request.dismissal_type}'. Valid: {valid}",
            )

    extra_runs = int(request.extra_runs)
    if request.is_wide or request.is_no_ball:
        extra_runs = max(extra_runs, 1)

    is_legal = not (request.is_wide or request.is_no_ball)
    scored_inning = match.current_inning
    over_number = progress.current_over
    ball_number = progress.current_ball + 1 if is_legal else progress.current_ball

    # Strictly increasing sequence number per match
    seq_res = await db.execute(
        select(func.coalesce(func.max(BallEvent.sequence_number), 0)).where(
            BallEvent.match_id == match_id
        )
    )
    next_seq = int(seq_res.scalar() or 0) + 1

    # ICC-correct free-hit detection (only legal delivery consumes a free hit)
    prev_rel_res = await db.execute(
        select(BallEvent)
        .where(
            BallEvent.match_id == match_id,
            BallEvent.inning == scored_inning,
            or_(BallEvent.is_no_ball == True, BallEvent.is_legal_delivery == True),
        )
        .order_by(BallEvent.sequence_number.desc())
        .limit(1)
    )
    prev_rel = prev_rel_res.scalar_one_or_none()
    is_free_hit = bool(prev_rel is not None and prev_rel.is_no_ball and is_legal)

    ball_is_wicket = request.is_wicket
    ball_dismissal = dismissal
    if is_free_hit and ball_is_wicket and ball_dismissal != DismissalType.run_out:
        ball_is_wicket = False
        ball_dismissal = None

    dismissed_player_id: Optional[int] = None
    if ball_is_wicket and ball_dismissal is not None:
        if ball_dismissal == DismissalType.run_out:
            dismissed_player_id = request.dismissed_player_id or striker_id
        else:
            dismissed_player_id = striker_id

    try:
        progress.striker_id = striker_id
        progress.non_striker_id = non_striker_id
        progress.current_bowler_id = bowler_id

        ball = BallEvent(
            event_id=event_id,
            match_id=match_id,
            sequence_number=next_seq,
            inning=scored_inning,
            over_number=over_number,
            ball_number=ball_number,
            batsman_id=striker_id,
            non_striker_id=non_striker_id,
            bowler_id=bowler_id,
            runs=int(request.runs),
            extra_runs=extra_runs,
            is_wide=request.is_wide,
            is_no_ball=request.is_no_ball,
            is_bye=request.is_bye,
            is_leg_bye=request.is_leg_bye,
            is_legal_delivery=is_legal,
            is_free_hit=is_free_hit,
            is_wicket=ball_is_wicket,
            dismissal_type=ball_dismissal,
            dismissed_player_id=dismissed_player_id,
        )
        db.add(ball)
        await db.flush()

        # Derive authoritative totals from events for completion checks & WS broadcast
        totals_res = await db.execute(
            select(
                func.coalesce(func.sum(BallEvent.runs + BallEvent.extra_runs), 0),
                func.count().filter(BallEvent.is_wicket == True),
                func.count().filter(BallEvent.is_legal_delivery == True),
            ).where(BallEvent.match_id == match_id, BallEvent.inning == scored_inning)
        )
        derived_runs, derived_wkts, derived_legal = totals_res.one()
        derived_runs = int(derived_runs or 0)
        derived_wkts = int(derived_wkts or 0)
        derived_legal = int(derived_legal or 0)

        # Advance legal ball count & over boundary
        over_completed = False
        if is_legal:
            progress.current_ball += 1
            if progress.current_ball == 6:
                progress.current_over += 1
                progress.current_ball = 0
                over_completed = True

        # Rotate strike on odd runs (bat runs, byes, or leg-byes)
        if request.runs % 2 == 1:
            progress.striker_id, progress.non_striker_id = progress.non_striker_id, progress.striker_id

        # Rotate strike on over completion & require new bowler
        if over_completed:
            progress.striker_id, progress.non_striker_id = progress.non_striker_id, progress.striker_id
            progress.current_bowler_id = None

        # Clear ONLY the crease slot occupied by the dismissed batter (after rotation)
        if ball_is_wicket and dismissed_player_id is not None:
            if progress.striker_id == dismissed_player_id:
                progress.striker_id = None
            elif progress.non_striker_id == dismissed_player_id:
                progress.non_striker_id = None

        # Innings completion checks
        if over_completed and progress.current_over >= match.overs:
            innings.is_completed = True
        if derived_wkts >= 10:
            innings.is_completed = True
        if scored_inning == 2 and innings.target is not None and derived_runs >= innings.target:
            innings.is_completed = True

        if innings.is_completed:
            if scored_inning == 1:
                match.current_inning = 2
                match.match_state = MatchState.innings_break
                inn2_res = await db.execute(
                    select(Innings).where(Innings.match_id == match_id, Innings.innings_number == 2)
                )
                inn2 = inn2_res.scalar_one_or_none()
                if inn2 is None:
                    db.add(
                        Innings(
                            match_id=match_id,
                            innings_number=2,
                            batting_team_id=innings.bowling_team_id,
                            bowling_team_id=innings.batting_team_id,
                            target=derived_runs + 1,
                            is_completed=False,
                        )
                    )
                else:
                    inn2.batting_team_id = innings.bowling_team_id
                    inn2.bowling_team_id = innings.batting_team_id
                    inn2.target = derived_runs + 1

                progress.current_over = 0
                progress.current_ball = 0
                progress.striker_id = None
                progress.non_striker_id = None
                progress.current_bowler_id = None
            else:
                match.match_state = MatchState.completed
                match.status = MatchStatus.completed
                target = innings.target or (derived_runs + 1)
                if derived_runs >= target:
                    margin = max(1, 10 - derived_wkts)
                    match.winner_id = innings.batting_team_id
                    match.result = f"Won by {margin} wickets"
                elif derived_runs == target - 1:
                    match.winner_id = None
                    match.result = "Match Tied"
                else:
                    margin = (target - 1) - derived_runs
                    match.winner_id = innings.bowling_team_id
                    match.result = f"Won by {margin} runs"

        await db.commit()
    except IntegrityError:
        await db.rollback()
        # Race on unique event_id or sequence_number — return idempotent result if event exists
        retry_res = await db.execute(select(BallEvent).where(BallEvent.event_id == event_id))
        winner = retry_res.scalar_one_or_none()
        if winner is not None:
            return {
                "message": "Ball already recorded (duplicate).",
                "duplicate": True,
                "sequence_number": int(winner.sequence_number),
                "scored_inning": int(winner.inning),
                "scorecard": await compute_scorecard(db, match_id),
                "fall_of_wickets": await compute_fall_of_wickets(db, match_id, int(winner.inning)),
                "progress": await build_progress_dict(db, match_id, match.current_inning, progress),
            }
        raise
    except Exception:
        await db.rollback()
        raise

    # Broadcast canonical persisted ball event STRICTLY AFTER commit.
    # `db.refresh(ball)` loads server-default columns (e.g. timestamp) safely on asyncpg.
    try:
        await db.refresh(ball)
        pids = [pid for pid in (ball.batsman_id, ball.non_striker_id, ball.bowler_id) if pid]
        name_map: Dict[int, str] = {}
        if pids:
            p_res = await db.execute(select(Player.id, Player.name).where(Player.id.in_(pids)))
            name_map = {row.id: row.name for row in p_res.all()}

        ball_payload = serialize_ball_event(
            ball=ball,
            player_names=name_map,
            running_runs=derived_runs,
            running_wickets=derived_wkts,
            legal_balls_in_inning=derived_legal,
        )
        await ws_manager.broadcast_match(match_id, ball_payload)
    except Exception:
        # Never let a WebSocket delivery failure roll back or crash scoring
        pass

    # Phase 6: Schedule async AI ball commentary strictly AFTER commit & ball broadcast.
    # Never awaited here so scoring & WS ball latency are completely unaffected.
    try:
        from services.commentary import schedule_ball_commentary

        schedule_ball_commentary(
            ball_event_id=int(ball.id),
            score=f"{derived_runs}/{derived_wkts}",
            overs=f"{derived_legal // 6}.{derived_legal % 6}",
        )
    except Exception:
        pass

    # Phase 6.5: Broadcast compact post-commit `analytics_update` (never blocks or fails scoring).
    try:
        from services.analytics import build_compact_analytics_update

        analytics_payload = await build_compact_analytics_update(db, match)
        await ws_manager.broadcast_match(match_id, analytics_payload)
    except Exception:
        pass

    # Phase 4: Auto-score predictions when an over finishes (or innings ends).
    # Broadcast `leaderboard_update` strictly AFTER the scoring commit, and only if rows scored.
    if over_completed or innings.is_completed:
        if innings.is_completed:
            try:
                from services.innings_summary import schedule_innings_summary

                schedule_innings_summary(match_id=match_id, innings_number=scored_inning)
            except Exception:
                pass
        try:
            from services.predictions import get_match_leaderboard, score_over_predictions

            scored_over = int(ball.over_number)
            scored_count = await score_over_predictions(
                db=db,
                match_id=match_id,
                innings=scored_inning,
                over_number=scored_over,
                innings_ended=bool(innings.is_completed),
            )
            if scored_count > 0:
                leaderboard = await get_match_leaderboard(db, match_id)
                await ws_manager.broadcast_match(
                    match_id,
                    {
                        "type": "leaderboard_update",
                        "match_id": match_id,
                        "innings": scored_inning,
                        "over": scored_over,
                        "leaderboard": leaderboard,
                    },
                )
        except Exception:
            pass

    return {
        "message": "Ball recorded.",
        "duplicate": False,
        "sequence_number": next_seq,
        "scored_inning": scored_inning,
        "scorecard": await compute_scorecard(db, match_id),
        "fall_of_wickets": await compute_fall_of_wickets(db, match_id, scored_inning),
        "progress": await build_progress_dict(db, match_id, match.current_inning, progress),
    }
