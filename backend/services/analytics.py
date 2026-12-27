"""Derived player statistics, match analytics, and deterministic win-probability heuristic.

All metrics derive strictly from immutable `ball_events` rows (single source of truth).
No duplicate scoring tables or Gemini calls are used here.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import BallEvent, Innings, Match, MatchProgress, MatchState, MatchStatus, Team
from services.scorecard import compute_fall_of_wickets, compute_scorecard


def _compute_bowler_maidens(events: List[BallEvent]) -> Dict[int, int]:
    """
    Derive completed maiden overs per bowler:
    6 legal deliveries bowled by the same bowler in one over with 0 runs conceded
    (wides, no-balls, and bat runs count against bowler; byes/leg-byes do not).
    """
    by_over_bowler: Dict[tuple[int, int], Dict[str, int]] = {}
    for e in events:
        key = (int(e.over_number), int(e.bowler_id))
        slot = by_over_bowler.setdefault(key, {"legal": 0, "runs": 0})
        if e.is_legal_delivery:
            slot["legal"] += 1
        if e.is_bye or e.is_leg_bye:
            slot["runs"] += int(e.extra_runs)
        else:
            slot["runs"] += int(e.runs + e.extra_runs)

    maidens: Dict[int, int] = {}
    for (_, bowler_id), s in by_over_bowler.items():
        if s["legal"] == 6 and s["runs"] == 0:
            maidens[bowler_id] = maidens.get(bowler_id, 0) + 1
    return maidens


async def get_match_player_stats(
    db: AsyncSession,
    match: Match,
    innings: Optional[int] = None,
) -> Dict[str, Any]:
    """Return structured batter & bowler statistics derived from persisted BallEvents."""
    scorecard = await compute_scorecard(db, match.id)
    inn_map = scorecard.get("innings") or {}
    prog = (
        await db.execute(select(MatchProgress).where(MatchProgress.match_id == match.id))
    ).scalar_one_or_none()
    active_batters = {
        pid for pid in (prog.striker_id if prog else None, prog.non_striker_id if prog else None) if pid
    }

    selected = [innings] if innings in (1, 2) else [1, 2]
    result_innings: Dict[str, Any] = {}

    for inn_num in selected:
        data = inn_map.get(f"inning_{inn_num}")
        if data is None:
            result_innings[f"inning_{inn_num}"] = None
            continue

        ev_rows = (
            await db.execute(
                select(BallEvent)
                .where(BallEvent.match_id == match.id, BallEvent.inning == inn_num)
                .order_by(BallEvent.sequence_number.asc())
            )
        ).scalars().all()
        maiden_map = _compute_bowler_maidens(list(ev_rows))
        is_active_inn = inn_num == match.current_inning and match.status == MatchStatus.live

        batsmen = [
            {
                **b,
                "is_batting": bool(is_active_inn and not b["dismissed"] and b["player_id"] in active_batters),
                "is_on_strike": bool(is_active_inn and prog and b["player_id"] == prog.striker_id),
            }
            for b in (data.get("batsmen") or [])
        ]
        bowlers = [
            {
                "player_id": bw["player_id"],
                "name": bw["name"],
                "legal_balls": bw["balls"],
                "overs": bw["overs"],
                "runs_conceded": bw["runs_given"],
                "wickets": bw["wickets"],
                "economy": bw["economy"],
                "maidens": maiden_map.get(bw["player_id"], 0),
                "wides": bw["wides"],
                "no_balls": bw["no_balls"],
            }
            for bw in (data.get("bowlers") or [])
        ]

        result_innings[f"inning_{inn_num}"] = {
            "batting_team_id": data.get("batting_team_id"),
            "batting_team_name": data.get("batting_team_name"),
            "bowling_team_id": data.get("bowling_team_id"),
            "bowling_team_name": data.get("bowling_team_name"),
            "batsmen": batsmen,
            "bowlers": bowlers,
        }

    if innings in (1, 2):
        chosen = result_innings.get(f"inning_{innings}") or {
            "batsmen": [],
            "bowlers": [],
        }
        return {
            "match_id": match.id,
            "public_id": match.slug or str(match.id),
            "innings": innings,
            **chosen,
        }

    return {
        "match_id": match.id,
        "public_id": match.slug or str(match.id),
        "innings": result_innings,
    }


async def get_match_analytics(db: AsyncSession, match: Match) -> Dict[str, Any]:
    """
    Compute over-by-over scoring, cumulative score progression, run rate by over,
    powerplay totals, boundaries, extras breakdown, FOW, CRR, and RRR from BallEvents.
    """
    all_events = list(
        (
            await db.execute(
                select(BallEvent)
                .where(BallEvent.match_id == match.id)
                .order_by(BallEvent.sequence_number.asc())
            )
        ).scalars().all()
    )
    inn_rows = {
        r.innings_number: r
        for r in (await db.execute(select(Innings).where(Innings.match_id == match.id))).scalars().all()
    }
    team_names = {
        t.id: t.name
        for t in (
            await db.execute(select(Team).where(Team.id.in_([match.team_a_id, match.team_b_id])))
        ).scalars().all()
    }

    # Powerplay definition: standard first 6 overs for >=10-over games, scaled for shorter exhibition matches
    pp_overs = min(6, match.overs) if match.overs >= 10 else max(1, match.overs // 3)
    innings_analytics: Dict[str, Any] = {}

    for inn_num in (1, 2):
        inn_row = inn_rows.get(inn_num)
        events = [e for e in all_events if int(e.inning) == inn_num]

        if not events:
            if inn_row is None:
                innings_analytics[f"inning_{inn_num}"] = None
            else:
                empty_block: Dict[str, Any] = {
                    "batting_team_name": team_names.get(inn_row.batting_team_id),
                    "total_runs": 0,
                    "wickets": 0,
                    "legal_balls": 0,
                    "overs": "0.0",
                    "current_run_rate": 0.0,
                    "powerplay": {"overs_limit": pp_overs, "runs": 0, "wickets": 0, "legal_balls": 0, "run_rate": 0.0},
                    "boundaries": {"fours": 0, "sixes": 0, "total": 0},
                    "extras": {"total": 0, "wides": 0, "no_balls": 0, "byes": 0, "leg_byes": 0},
                    "overs_breakdown": [],
                    "fall_of_wickets": [],
                }
                if inn_num == 2 and inn_row.target is not None:
                    empty_block["target"] = inn_row.target
                    empty_block["runs_needed"] = inn_row.target
                    empty_block["required_run_rate"] = round(inn_row.target / match.overs, 2) if match.overs > 0 else 0.0
                innings_analytics[f"inning_{inn_num}"] = empty_block
            continue

        by_over: Dict[int, List[BallEvent]] = {}
        for e in events:
            by_over.setdefault(int(e.over_number), []).append(e)

        cumulative = 0
        overs_breakdown: List[Dict[str, Any]] = []
        for ov in sorted(by_over.keys()):
            ov_events = by_over[ov]
            ov_runs = sum(int(e.runs + e.extra_runs) for e in ov_events)
            ov_wkts = sum(1 for e in ov_events if e.is_wicket)
            ov_legal = sum(1 for e in ov_events if e.is_legal_delivery)
            ov_fours = sum(
                1 for e in ov_events if not (e.is_wide or e.is_bye or e.is_leg_bye) and e.runs == 4
            )
            ov_sixes = sum(
                1 for e in ov_events if not (e.is_wide or e.is_bye or e.is_leg_bye) and e.runs == 6
            )
            cumulative += ov_runs
            ov_rr = round(ov_runs / (ov_legal / 6), 2) if ov_legal > 0 else 0.0
            overs_breakdown.append(
                {
                    "over": ov + 1,
                    "over_number": ov,
                    "runs": ov_runs,
                    "wickets": ov_wkts,
                    "legal_balls": ov_legal,
                    "cumulative_runs": cumulative,
                    "run_rate": ov_rr,
                    "fours": ov_fours,
                    "sixes": ov_sixes,
                }
            )

        total_runs = cumulative
        wickets = sum(1 for e in events if e.is_wicket)
        legal_balls = sum(1 for e in events if e.is_legal_delivery)
        crr = round(total_runs / (legal_balls / 6), 2) if legal_balls > 0 else 0.0

        fours = sum(1 for e in events if not (e.is_wide or e.is_bye or e.is_leg_bye) and e.runs == 4)
        sixes = sum(1 for e in events if not (e.is_wide or e.is_bye or e.is_leg_bye) and e.runs == 6)

        wides = sum(int(e.extra_runs) for e in events if e.is_wide)
        no_balls = sum(int(e.extra_runs) for e in events if e.is_no_ball)
        byes = sum(int(e.runs) for e in events if e.is_bye)
        leg_byes = sum(int(e.runs) for e in events if e.is_leg_bye)

        pp_events = [e for e in events if int(e.over_number) < pp_overs]
        pp_runs = sum(int(e.runs + e.extra_runs) for e in pp_events)
        pp_wkts = sum(1 for e in pp_events if e.is_wicket)
        pp_legal = sum(1 for e in pp_events if e.is_legal_delivery)
        pp_rr = round(pp_runs / (pp_legal / 6), 2) if pp_legal > 0 else 0.0

        fow = await compute_fall_of_wickets(db, match.id, inn_num)

        block: Dict[str, Any] = {
            "batting_team_name": team_names.get(inn_row.batting_team_id) if inn_row else None,
            "total_runs": total_runs,
            "wickets": wickets,
            "legal_balls": legal_balls,
            "overs": f"{legal_balls // 6}.{legal_balls % 6}",
            "current_run_rate": crr,
            "powerplay": {
                "overs_limit": pp_overs,
                "runs": pp_runs,
                "wickets": pp_wkts,
                "legal_balls": pp_legal,
                "run_rate": pp_rr,
            },
            "boundaries": {"fours": fours, "sixes": sixes, "total": fours + sixes},
            "extras": {
                "total": wides + no_balls + byes + leg_byes,
                "wides": wides,
                "no_balls": no_balls,
                "byes": byes,
                "leg_byes": leg_byes,
            },
            "overs_breakdown": overs_breakdown,
            "fall_of_wickets": fow,
        }
        if inn_num == 2 and inn_row and inn_row.target is not None:
            rem_balls = max(0, match.overs * 6 - legal_balls)
            runs_needed = max(0, inn_row.target - total_runs)
            block["target"] = inn_row.target
            block["runs_needed"] = runs_needed
            block["required_run_rate"] = round(runs_needed / (rem_balls / 6), 2) if rem_balls > 0 else 0.0

        innings_analytics[f"inning_{inn_num}"] = block

    return {
        "match_id": match.id,
        "public_id": match.slug or str(match.id),
        "overs_per_innings": match.overs,
        "current_inning": match.current_inning,
        "status": match.status.value,
        "innings": innings_analytics,
    }


async def calculate_win_probability(db: AsyncSession, match: Match) -> Dict[str, Any]:
    """
    Deterministic, transparent win-probability heuristic (NOT a statistically validated ML model).
    - First innings / no target / scheduled -> `available: false` (null probabilities).
    - Completed match -> exact 100.0 / 0.0 (or 50.0 / 50.0 on tie).
    - Second innings chase -> logistic curve over CRR-RRR advantage, wickets in hand, and RRR pressure.
    """
    teams = {
        t.id: t.name
        for t in (
            await db.execute(select(Team).where(Team.id.in_([match.team_a_id, match.team_b_id])))
        ).scalars().all()
    }
    team_a_name = teams.get(match.team_a_id, "Team A")
    team_b_name = teams.get(match.team_b_id, "Team B")

    base: Dict[str, Any] = {
        "match_id": match.id,
        "public_id": match.slug or str(match.id),
        "team_a_id": match.team_a_id,
        "team_a_name": team_a_name,
        "team_b_id": match.team_b_id,
        "team_b_name": team_b_name,
        "method": "heuristic",
        "is_estimate": True,
    }

    if match.match_state == MatchState.completed or match.status == MatchStatus.completed:
        if match.winner_id == match.team_a_id:
            pa, pb = 100.0, 0.0
        elif match.winner_id == match.team_b_id:
            pa, pb = 0.0, 100.0
        else:
            pa, pb = 50.0, 50.0
        return {
            **base,
            "available": True,
            "team_a_probability": pa,
            "team_b_probability": pb,
            "reason": "match_completed",
        }

    # First innings has no chase target yet -> honestly report unavailable
    if match.current_inning < 2 or match.match_state in (
        MatchState.scheduled,
        MatchState.innings_1,
        MatchState.innings_break,
    ):
        return {
            **base,
            "available": False,
            "team_a_probability": None,
            "team_b_probability": None,
            "reason": "first_innings_no_target",
        }

    inn2 = (
        await db.execute(
            select(Innings).where(Innings.match_id == match.id, Innings.innings_number == 2)
        )
    ).scalar_one_or_none()
    if inn2 is None or inn2.target is None:
        return {
            **base,
            "available": False,
            "team_a_probability": None,
            "team_b_probability": None,
            "reason": "insufficient_data",
        }

    events = list(
        (
            await db.execute(
                select(BallEvent).where(BallEvent.match_id == match.id, BallEvent.inning == 2)
            )
        ).scalars().all()
    )
    runs = sum(int(e.runs + e.extra_runs) for e in events)
    wkts = sum(1 for e in events if e.is_wicket)
    legal_balls = sum(1 for e in events if e.is_legal_delivery)
    total_balls = match.overs * 6
    balls_remaining = max(0, total_balls - legal_balls)
    wickets_remaining = max(0, 10 - wkts)
    runs_needed = inn2.target - runs

    if runs_needed <= 0:
        bat_prob = 100.0
    elif balls_remaining == 0 or wickets_remaining == 0:
        bat_prob = 50.0 if runs_needed == 1 else 0.0
    else:
        rrr = runs_needed / (balls_remaining / 6)
        crr = (runs / (legal_balls / 6)) if legal_balls > 0 else (inn2.target / max(1, match.overs))
        rate_adv = (crr - rrr) * 0.35
        wicket_factor = (wickets_remaining / 10.0 - 0.5) * 2.4
        pressure = -max(0.0, rrr - 10.0) * 0.12
        logit = max(-6.0, min(6.0, rate_adv + wicket_factor + pressure))
        bat_prob = round(max(1.0, min(99.0, 100.0 / (1.0 + math.exp(-logit)))), 1)

    bowl_prob = round(100.0 - bat_prob, 1)

    if inn2.batting_team_id == match.team_a_id:
        pa, pb = bat_prob, bowl_prob
    else:
        pa, pb = bowl_prob, bat_prob

    return {
        **base,
        "available": True,
        "team_a_probability": pa,
        "team_b_probability": pb,
        "target": inn2.target,
        "runs_needed": max(0, runs_needed),
        "balls_remaining": balls_remaining,
        "wickets_remaining": wickets_remaining,
        "reason": "live_chase_heuristic",
    }


async def build_compact_analytics_update(db: AsyncSession, match: Match) -> Dict[str, Any]:
    """Build a compact post-commit `analytics_update` WS event payload."""
    analytics = await get_match_analytics(db, match)
    curr_key = f"inning_{match.current_inning}"
    curr = (analytics.get("innings") or {}).get(curr_key) or {}
    win_prob = await calculate_win_probability(db, match)
    return {
        "type": "analytics_update",
        "match_id": match.id,
        "innings": match.current_inning,
        "summary": {
            "total_runs": curr.get("total_runs", 0),
            "wickets": curr.get("wickets", 0),
            "overs": curr.get("overs", "0.0"),
            "current_run_rate": curr.get("current_run_rate", 0.0),
            "required_run_rate": curr.get("required_run_rate"),
            "boundaries": curr.get("boundaries", {"fours": 0, "sixes": 0, "total": 0}),
            "extras": curr.get("extras", {"total": 0, "wides": 0, "no_balls": 0, "byes": 0, "leg_byes": 0}),
        },
        "win_probability": win_prob,
    }
