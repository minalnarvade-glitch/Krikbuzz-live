"""Fan next-over run-bucket predictions, over locking, idempotent scoring & leaderboard."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import BallEvent, Innings, Match, MatchState, MatchStatus, Prediction, User

BUCKETS: tuple[str, ...] = ("0-5", "6-10", "11+")
_BUCKET_INDEX = {b: idx for idx, b in enumerate(BUCKETS)}


def bucket_for_runs(total_runs: int) -> str:
    if total_runs <= 5:
        return "0-5"
    if total_runs <= 10:
        return "6-10"
    return "11+"


def calculate_points(predicted_bucket: str, actual_runs: int) -> int:
    actual_bucket = bucket_for_runs(actual_runs)
    diff = abs(_BUCKET_INDEX[predicted_bucket] - _BUCKET_INDEX[actual_bucket])
    if diff == 0:
        return 10
    if diff == 1:
        return 3
    return 0


async def _over_ball_stats(
    db: AsyncSession, match_id: int, innings: int, over_number: int
) -> tuple[int, int, int]:
    """Return `(recorded_balls, legal_balls, total_team_runs)` strictly from BallEvent."""
    res = await db.execute(
        select(
            func.count(BallEvent.id),
            func.coalesce(func.sum(case((BallEvent.is_legal_delivery == True, 1), else_=0)), 0),
            func.coalesce(func.sum(BallEvent.runs + BallEvent.extra_runs), 0),
        ).where(
            BallEvent.match_id == match_id,
            BallEvent.inning == innings,
            BallEvent.over_number == over_number,
        )
    )
    recorded, legal, total = res.one()
    return int(recorded or 0), int(legal or 0), int(total or 0)


async def submit_prediction(
    db: AsyncSession,
    match: Match,
    user: User,
    innings: int,
    over_number: int,
    bucket: str,
) -> Dict[str, Any]:
    """Validate lock/uniqueness rules and persist one fan prediction for an upcoming over."""
    cleaned_bucket = (bucket or "").strip()
    if cleaned_bucket not in _BUCKET_INDEX:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid bucket '{bucket}'. Allowed: {list(BUCKETS)}.",
        )
    if innings not in (1, 2):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Innings must be 1 or 2.",
        )
    if over_number < 0 or over_number >= match.overs:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Over must be between 0 and {match.overs - 1} for this {match.overs}-over match.",
        )
    if match.status == MatchStatus.completed or match.match_state == MatchState.completed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Match is completed; predictions are closed.",
        )
    if innings < match.current_inning:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Innings {innings} has already finished.",
        )

    inn_res = await db.execute(
        select(Innings).where(Innings.match_id == match.id, Innings.innings_number == innings)
    )
    inn_row = inn_res.scalar_one_or_none()
    if inn_row is not None and inn_row.is_completed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Innings {innings} has already completed.",
        )

    # Lock rule: ANY recorded delivery in this over (including wide/no-ball) locks predictions
    recorded, legal, _ = await _over_ball_stats(db, match.id, innings, over_number)
    if legal >= 6:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Over {over_number + 1} has already completed.",
        )
    if recorded > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Over {over_number + 1} has already started; predictions are locked.",
        )

    # Duplicate check before insert (backed by DB UNIQUE constraint for races)
    dup_res = await db.execute(
        select(Prediction.id).where(
            Prediction.match_id == match.id,
            Prediction.user_id == user.id,
            Prediction.innings == innings,
            Prediction.over_number == over_number,
        )
    )
    if dup_res.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You have already submitted a prediction for this innings and over.",
        )

    pred = Prediction(
        match_id=match.id,
        user_id=user.id,
        innings=innings,
        over_number=over_number,
        bucket=cleaned_bucket,
        status="pending",
    )
    db.add(pred)
    try:
        await db.commit()
        await db.refresh(pred)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You have already submitted a prediction for this innings and over.",
        )

    return {
        "id": pred.id,
        "match_id": match.id,
        "public_id": match.slug or str(match.id),
        "innings": pred.innings,
        "over": pred.over_number,
        "bucket": pred.bucket,
        "status": pred.status,
    }


async def get_over_prediction_state(
    db: AsyncSession,
    match: Match,
    innings: int,
    over_number: int,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Return lock/completion status and ONLY the requesting user's own prediction."""
    recorded, legal, total_runs = await _over_ball_stats(db, match.id, innings, over_number)
    inn_row = (
        await db.execute(
            select(Innings).where(Innings.match_id == match.id, Innings.innings_number == innings)
        )
    ).scalar_one_or_none()
    innings_done = bool(inn_row and inn_row.is_completed)
    over_started = recorded > 0
    over_completed = legal >= 6 or (innings_done and recorded > 0)
    is_open = (
        not over_started
        and not over_completed
        and not innings_done
        and match.status != MatchStatus.completed
        and innings >= match.current_inning
    )

    scored_any = (
        await db.execute(
            select(Prediction.id)
            .where(
                Prediction.match_id == match.id,
                Prediction.innings == innings,
                Prediction.over_number == over_number,
                Prediction.status == "scored",
            )
            .limit(1)
        )
    ).scalar_one_or_none() is not None

    if scored_any:
        state_label = "SCORED"
    elif over_completed:
        state_label = "COMPLETED"
    elif over_started or not is_open:
        state_label = "LOCKED"
    else:
        state_label = "OPEN"

    user_pred_dict: Optional[Dict[str, Any]] = None
    if user_id is not None:
        up = (
            await db.execute(
                select(Prediction).where(
                    Prediction.match_id == match.id,
                    Prediction.user_id == user_id,
                    Prediction.innings == innings,
                    Prediction.over_number == over_number,
                )
            )
        ).scalar_one_or_none()
        if up is not None:
            user_pred_dict = {
                "id": up.id,
                "bucket": up.bucket,
                "status": up.status,
                "actual_runs": up.actual_runs,
                "points": up.points,
            }

    return {
        "match_id": match.id,
        "public_id": match.slug or str(match.id),
        "innings": innings,
        "over": over_number,
        "status": state_label,
        "is_open": is_open,
        "over_started": over_started,
        "over_completed": over_completed,
        "scored": scored_any,
        "legal_balls": legal,
        "recorded_balls": recorded,
        "actual_runs": total_runs if over_completed else None,
        "actual_bucket": bucket_for_runs(total_runs) if over_completed else None,
        "user_prediction": user_pred_dict,
    }


async def score_over_predictions(
    db: AsyncSession,
    match_id: int,
    innings: int,
    over_number: int,
    innings_ended: bool = False,
) -> int:
    """
    Idempotently score all pending predictions for a completed over (or innings-ending partial over).
    Returns number of predictions newly scored (0 if none or already scored).
    """
    recorded, legal, actual_runs = await _over_ball_stats(db, match_id, innings, over_number)
    if recorded == 0:
        return 0
    if legal < 6 and not innings_ended:
        return 0

    pending_res = await db.execute(
        select(Prediction)
        .where(
            Prediction.match_id == match_id,
            Prediction.innings == innings,
            Prediction.over_number == over_number,
            Prediction.status == "pending",
        )
        .with_for_update()
    )
    pending = pending_res.scalars().all()
    if not pending:
        return 0

    now = datetime.now(timezone.utc)
    for pred in pending:
        pred.actual_runs = actual_runs
        pred.points = calculate_points(pred.bucket, actual_runs)
        pred.status = "scored"
        pred.scored_at = now

    await db.commit()
    return len(pending)


async def get_match_leaderboard(db: AsyncSession, match_id: int) -> List[Dict[str, Any]]:
    """
    Aggregate scored predictions for `match_id` deterministically.
    Exposes zero emails, passwords, tokens, or un-scored private predictions.
    """
    res = await db.execute(
        select(
            Prediction.user_id,
            User.name,
            func.coalesce(func.sum(Prediction.points), 0).label("points"),
            func.coalesce(func.sum(case((Prediction.points == 10, 1), else_=0)), 0).label("correct"),
            func.coalesce(func.sum(case((Prediction.points == 3, 1), else_=0)), 0).label("adjacent"),
            func.count(Prediction.id).label("total_predictions"),
        )
        .join(User, User.id == Prediction.user_id)
        .where(Prediction.match_id == match_id, Prediction.status == "scored")
        .group_by(Prediction.user_id, User.name)
    )
    rows = res.all()
    if not rows:
        return []

    # Deterministic tie-breaking: points DESC, correct DESC, total_predictions DESC, name ASC, user_id ASC
    sorted_rows = sorted(
        rows,
        key=lambda r: (
            -int(r.points or 0),
            -int(r.correct or 0),
            -int(r.total_predictions or 0),
            (r.name or "").lower(),
            int(r.user_id),
        ),
    )

    return [
        {
            "rank": idx,
            "name": row.name,
            "points": int(row.points or 0),
            "correct": int(row.correct or 0),
            "adjacent": int(row.adjacent or 0),
            "total_predictions": int(row.total_predictions or 0),
        }
        for idx, row in enumerate(sorted_rows, start=1)
    ]
