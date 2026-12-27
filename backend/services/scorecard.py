"""Authoritative derived scorecard, fall of wickets, and ball replay serializers."""

from __future__ import annotations

from typing import Any, Dict, List

from sqlalchemy import and_, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import BallEvent, DismissalType, Innings, Match, Player, Team


def _derive_extras_type(ball: BallEvent) -> str:
    if ball.is_wide:
        return "wide"
    if ball.is_no_ball:
        return "no_ball"
    if ball.is_bye:
        return "bye"
    if ball.is_leg_bye:
        return "leg_bye"
    return "none"


def serialize_ball_event(
    ball: BallEvent,
    player_names: Dict[int, str],
    running_runs: int,
    running_wickets: int,
    legal_balls_in_inning: int,
) -> Dict[str, Any]:
    """Serialize a persisted BallEvent strictly using its stored `sequence_number` as `seq`."""
    is_legal = bool(ball.is_legal_delivery)
    return {
        "type": "ball",
        "seq": int(ball.sequence_number),
        "event_id": ball.event_id,
        "match_id": int(ball.match_id),
        "innings": int(ball.inning),
        "over": int(ball.over_number),
        "ball": int(ball.ball_number),
        "runs": int(ball.runs),
        "extra_runs": int(ball.extra_runs),
        "total_runs": int(ball.runs + ball.extra_runs),
        "is_legal": is_legal,
        "is_free_hit": bool(ball.is_free_hit),
        "is_wicket": bool(ball.is_wicket),
        "dismissal_type": ball.dismissal_type.value if ball.dismissal_type else None,
        "dismissed_player_id": ball.dismissed_player_id,
        "extras": {
            "type": _derive_extras_type(ball),
            "wide": bool(ball.is_wide),
            "no_ball": bool(ball.is_no_ball),
            "bye": bool(ball.is_bye),
            "leg_bye": bool(ball.is_leg_bye),
            "extra_runs": int(ball.extra_runs),
        },
        "wickets": int(running_wickets),
        "score": f"{running_runs}/{running_wickets}",
        "overs": f"{legal_balls_in_inning // 6}.{legal_balls_in_inning % 6}",
        "batsman_id": int(ball.batsman_id),
        "batsman_name": player_names.get(ball.batsman_id),
        "non_striker_id": int(ball.non_striker_id) if ball.non_striker_id else None,
        "non_striker_name": player_names.get(ball.non_striker_id) if ball.non_striker_id else None,
        "bowler_id": int(ball.bowler_id),
        "bowler_name": player_names.get(ball.bowler_id),
        "timestamp": ball.timestamp.isoformat() if ball.timestamp else None,
    }


async def _batch_player_names(db: AsyncSession, player_ids: set[int]) -> Dict[int, str]:
    if not player_ids:
        return {}
    res = await db.execute(select(Player.id, Player.name).where(Player.id.in_(player_ids)))
    return {row.id: row.name for row in res.all()}


async def get_balls_since(db: AsyncSession, match_id: int, since: int = 0) -> List[Dict[str, Any]]:
    """
    Return all persisted deliveries for `match_id` with `sequence_number > since`
    in strictly ascending sequence order.
    """
    if since < 0:
        raise ValueError("since must be a non-negative integer.")

    ev_res = await db.execute(
        select(BallEvent)
        .where(BallEvent.match_id == match_id, BallEvent.sequence_number > since)
        .order_by(BallEvent.sequence_number.asc())
    )
    missed = ev_res.scalars().all()
    if not missed:
        return []

    running_runs: Dict[int, int] = {}
    running_wickets: Dict[int, int] = {}
    legal_balls: Dict[int, int] = {}

    if since > 0:
        agg_res = await db.execute(
            select(
                BallEvent.inning,
                func.coalesce(func.sum(BallEvent.runs + BallEvent.extra_runs), 0),
                func.coalesce(func.sum(case((BallEvent.is_wicket == True, 1), else_=0)), 0),
                func.coalesce(
                    func.sum(
                        case(
                            (and_(BallEvent.is_wide == False, BallEvent.is_no_ball == False), 1),
                            else_=0,
                        )
                    ),
                    0,
                ),
            )
            .where(BallEvent.match_id == match_id, BallEvent.sequence_number <= since)
            .group_by(BallEvent.inning)
        )
        for inn, r_sum, w_sum, l_sum in agg_res.all():
            running_runs[inn] = int(r_sum or 0)
            running_wickets[inn] = int(w_sum or 0)
            legal_balls[inn] = int(l_sum or 0)

    player_ids: set[int] = set()
    for b in missed:
        player_ids.add(b.batsman_id)
        player_ids.add(b.bowler_id)
        if b.non_striker_id:
            player_ids.add(b.non_striker_id)
    names = await _batch_player_names(db, player_ids)

    payloads: List[Dict[str, Any]] = []
    for b in missed:
        inn = int(b.inning)
        running_runs[inn] = running_runs.get(inn, 0) + int(b.runs + b.extra_runs)
        if b.is_wicket:
            running_wickets[inn] = running_wickets.get(inn, 0) + 1
        if b.is_legal_delivery:
            legal_balls[inn] = legal_balls.get(inn, 0) + 1

        payloads.append(
            serialize_ball_event(
                ball=b,
                player_names=names,
                running_runs=running_runs.get(inn, 0),
                running_wickets=running_wickets.get(inn, 0),
                legal_balls_in_inning=legal_balls.get(inn, 0),
            )
        )
    return payloads


async def compute_fall_of_wickets(
    db: AsyncSession, match_id: int, innings_number: int
) -> List[Dict[str, Any]]:
    """Derive fall of wickets strictly from persisted BallEvents ordered by sequence_number."""
    res = await db.execute(
        select(BallEvent)
        .where(BallEvent.match_id == match_id, BallEvent.inning == innings_number)
        .order_by(BallEvent.sequence_number.asc())
    )
    events = res.scalars().all()

    fow: List[Dict[str, Any]] = []
    runs = 0
    legal = 0
    wkts = 0
    player_ids: set[int] = set()

    for e in events:
        runs += int(e.runs + e.extra_runs)
        if e.is_legal_delivery:
            legal += 1
        if e.is_wicket:
            wkts += 1
            dismissed_id = (
                (e.dismissed_player_id or e.batsman_id)
                if e.dismissal_type == DismissalType.run_out
                else e.batsman_id
            )
            player_ids.add(dismissed_id)
            fow.append(
                {
                    "wicket_number": wkts,
                    "score": runs,
                    "overs": f"{legal // 6}.{legal % 6}",
                    "inning": innings_number,
                    "batsman_id": dismissed_id,
                }
            )

    names = await _batch_player_names(db, player_ids)
    for item in fow:
        item["batsman_name"] = names.get(item["batsman_id"], "Unknown")
    return fow


async def compute_scorecard(db: AsyncSession, match_id: int) -> Dict[str, Any]:
    """Derive the authoritative match scorecard strictly from immutable BallEvents."""
    match_res = await db.execute(select(Match).where(Match.id == match_id))
    match = match_res.scalar_one_or_none()
    if match is None:
        return {}

    inn_res = await db.execute(select(Innings).where(Innings.match_id == match_id))
    inn_rows = {row.innings_number: row for row in inn_res.scalars().all()}

    team_ids: set[int] = {match.team_a_id, match.team_b_id}
    for row in inn_rows.values():
        team_ids.add(row.batting_team_id)
        team_ids.add(row.bowling_team_id)
    teams_res = await db.execute(select(Team).where(Team.id.in_(team_ids)))
    team_names = {t.id: t.name for t in teams_res.scalars().all()}

    innings_out: Dict[str, Any] = {}

    for inn_num in (1, 2):
        inn_row = inn_rows.get(inn_num)
        ev_res = await db.execute(
            select(BallEvent)
            .where(BallEvent.match_id == match_id, BallEvent.inning == inn_num)
            .order_by(BallEvent.sequence_number.asc())
        )
        events = ev_res.scalars().all()

        if not events:
            if inn_row is None:
                innings_out[f"inning_{inn_num}"] = None
            else:
                empty_inn: Dict[str, Any] = {
                    "batting_team_id": inn_row.batting_team_id,
                    "batting_team_name": team_names.get(inn_row.batting_team_id),
                    "bowling_team_id": inn_row.bowling_team_id,
                    "bowling_team_name": team_names.get(inn_row.bowling_team_id),
                    "total_runs": 0,
                    "wickets": 0,
                    "overs": "0.0",
                    "legal_balls": 0,
                    "current_run_rate": 0.0,
                    "extras": {"total": 0, "wides": 0, "no_balls": 0, "byes": 0, "leg_byes": 0},
                    "batsmen": [],
                    "bowlers": [],
                }
                if inn_num == 2 and inn_row.target is not None:
                    empty_inn["target"] = inn_row.target
                    empty_inn["runs_needed"] = inn_row.target
                    empty_inn["required_run_rate"] = round(inn_row.target / match.overs, 2) if match.overs > 0 else 0.0
                innings_out[f"inning_{inn_num}"] = empty_inn
            continue

        total_runs = sum(int(e.runs + e.extra_runs) for e in events)
        wickets = sum(1 for e in events if e.is_wicket)
        legal_balls = sum(1 for e in events if e.is_legal_delivery)
        crr = round(total_runs / (legal_balls / 6), 2) if legal_balls > 0 else 0.0

        wides = sum(int(e.extra_runs) for e in events if e.is_wide)
        no_balls = sum(int(e.extra_runs) for e in events if e.is_no_ball)
        byes = sum(int(e.runs) for e in events if e.is_bye)
        leg_byes = sum(int(e.runs) for e in events if e.is_leg_bye)

        bat_stats: Dict[int, Dict[str, Any]] = {}
        bowl_stats: Dict[int, Dict[str, Any]] = {}
        player_ids: set[int] = set()

        for e in events:
            player_ids.add(e.batsman_id)
            player_ids.add(e.bowler_id)
            if e.dismissed_player_id:
                player_ids.add(e.dismissed_player_id)

            bs = bat_stats.setdefault(
                e.batsman_id,
                {"runs": 0, "balls": 0, "fours": 0, "sixes": 0, "dismissed": False, "dismissal_type": None},
            )
            if not e.is_wide:
                if not e.is_no_ball:
                    bs["balls"] += 1
                if not e.is_bye and not e.is_leg_bye:
                    bs["runs"] += int(e.runs)
                    if e.runs == 4:
                        bs["fours"] += 1
                    elif e.runs == 6:
                        bs["sixes"] += 1

            if e.is_wicket and e.dismissal_type is not None:
                dismissed_id = (
                    (e.dismissed_player_id or e.batsman_id)
                    if e.dismissal_type == DismissalType.run_out
                    else e.batsman_id
                )
                ds = bat_stats.setdefault(
                    dismissed_id,
                    {"runs": 0, "balls": 0, "fours": 0, "sixes": 0, "dismissed": False, "dismissal_type": None},
                )
                ds["dismissed"] = True
                ds["dismissal_type"] = e.dismissal_type.value

            bw = bowl_stats.setdefault(
                e.bowler_id,
                {"runs_given": 0, "balls": 0, "wickets": 0, "wides": 0, "no_balls": 0},
            )
            if e.is_bye or e.is_leg_bye:
                bw["runs_given"] += int(e.extra_runs)
            else:
                bw["runs_given"] += int(e.runs + e.extra_runs)
            if e.is_legal_delivery:
                bw["balls"] += 1
            if e.is_wide:
                bw["wides"] += 1
            if e.is_no_ball:
                bw["no_balls"] += 1
            if e.is_wicket and e.dismissal_type != DismissalType.run_out:
                bw["wickets"] += 1

        names = await _batch_player_names(db, player_ids)

        batsmen_list = [
            {
                "player_id": pid,
                "name": names.get(pid, "Unknown"),
                "runs": s["runs"],
                "balls": s["balls"],
                "fours": s["fours"],
                "sixes": s["sixes"],
                "strike_rate": round(s["runs"] / s["balls"] * 100, 2) if s["balls"] > 0 else 0.0,
                "dismissed": s["dismissed"],
                "dismissal_type": s["dismissal_type"],
            }
            for pid, s in bat_stats.items()
        ]
        bowlers_list = [
            {
                "player_id": pid,
                "name": names.get(pid, "Unknown"),
                "overs": f"{s['balls'] // 6}.{s['balls'] % 6}",
                "balls": s["balls"],
                "runs_given": s["runs_given"],
                "wickets": s["wickets"],
                "wides": s["wides"],
                "no_balls": s["no_balls"],
                "economy": round(s["runs_given"] / (s["balls"] / 6), 2) if s["balls"] > 0 else 0.0,
            }
            for pid, s in bowl_stats.items()
        ]

        inn_payload: Dict[str, Any] = {
            "batting_team_id": inn_row.batting_team_id if inn_row else None,
            "batting_team_name": team_names.get(inn_row.batting_team_id) if inn_row else None,
            "bowling_team_id": inn_row.bowling_team_id if inn_row else None,
            "bowling_team_name": team_names.get(inn_row.bowling_team_id) if inn_row else None,
            "total_runs": total_runs,
            "wickets": wickets,
            "overs": f"{legal_balls // 6}.{legal_balls % 6}",
            "legal_balls": legal_balls,
            "current_run_rate": crr,
            "extras": {
                "total": wides + no_balls + byes + leg_byes,
                "wides": wides,
                "no_balls": no_balls,
                "byes": byes,
                "leg_byes": leg_byes,
            },
            "batsmen": batsmen_list,
            "bowlers": bowlers_list,
        }
        if inn_num == 2 and inn_row and inn_row.target is not None:
            rem_balls = max(0, match.overs * 6 - legal_balls)
            runs_needed = max(0, inn_row.target - total_runs)
            inn_payload["target"] = inn_row.target
            inn_payload["runs_needed"] = runs_needed
            inn_payload["required_run_rate"] = round(runs_needed / (rem_balls / 6), 2) if rem_balls > 0 else 0.0

        innings_out[f"inning_{inn_num}"] = inn_payload

    return {"match_id": match_id, "innings": innings_out}
