"""Persistent `demo` match seeder and continuous background simulator."""

from __future__ import annotations

import asyncio
import logging
import os
import random
import time
import uuid
from typing import Any, Optional

from sqlalchemy import select, text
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
    PlayerRole,
    Team,
    TeamPlayer,
    User,
    UserRole,
)
from db.session import get_async_engine, get_session_factory
from services.scoring_engine import BallInput, record_ball_event

logger = logging.getLogger("krikbuzz.simulator")

DEMO_SLUG = "demo"
DEMO_DEFAULT_OVERS = max(1, min(int(os.getenv("DEMO_MATCH_OVERS", "5")), 50))
DEMO_BALL_INTERVAL_SECONDS = max(0.2, float(os.getenv("DEMO_BALL_INTERVAL_SECONDS", "2.5")))
DEMO_ADVISORY_LOCK_KEY = 733142001

_DEMO_TEAMS = (
    {
        "name": "Mumbai Strikers",
        "short_name": "MBS",
        "city": "Mumbai",
        "home_ground": "Wankhede Stadium",
        "players": [
            ("Rohit Verma", PlayerRole.batsman),
            ("Aarav Mehta", PlayerRole.batsman),
            ("Surya Nair", PlayerRole.batsman),
            ("Ishan Kapoor", PlayerRole.wicket_keeper),
            ("Hardik Joshi", PlayerRole.all_rounder),
            ("Kunal Deshmukh", PlayerRole.all_rounder),
            ("Rohan Kulkarni", PlayerRole.all_rounder),
            ("Jaspreet Gill", PlayerRole.bowler),
            ("Arjun Sawant", PlayerRole.bowler),
            ("Vikram Rao", PlayerRole.bowler),
            ("Nikhil Shah", PlayerRole.bowler),
        ],
    },
    {
        "name": "Chennai Kings",
        "short_name": "CHK",
        "city": "Chennai",
        "home_ground": "MA Chidambaram Stadium",
        "players": [
            ("Karthik Iyer", PlayerRole.batsman),
            ("Devon Matthews", PlayerRole.batsman),
            ("Suresh Menon", PlayerRole.batsman),
            ("Mahesh Subramanian", PlayerRole.wicket_keeper),
            ("Ravindra Pillai", PlayerRole.all_rounder),
            ("Shivam Shetty", PlayerRole.all_rounder),
            ("Sam Bennett", PlayerRole.all_rounder),
            ("Deepak Krishnan", PlayerRole.bowler),
            ("Prakash Balan", PlayerRole.bowler),
            ("Matheesha Perera", PlayerRole.bowler),
            ("Tushar Sundar", PlayerRole.bowler),
        ],
    },
)


async def resolve_match(db: AsyncSession, match_ref: str) -> Optional[Match]:
    """Resolve public slug (e.g. 'demo') or integer match ID."""
    ref = (match_ref or "").strip()
    if not ref:
        return None
    by_slug = await db.execute(select(Match).where(Match.slug == ref))
    found = by_slug.scalar_one_or_none()
    if found is not None:
        return found
    if ref.isdigit():
        by_id = await db.execute(select(Match).where(Match.id == int(ref)))
        return by_id.scalar_one_or_none()
    return None


async def _ensure_demo_rosters(db: AsyncSession) -> list[tuple[Team, list[Player]]]:
    teams_out: list[tuple[Team, list[Player]]] = []
    for cfg in _DEMO_TEAMS:
        t_res = await db.execute(
            select(Team).where(Team.name == cfg["name"], Team.short_name == cfg["short_name"])
        )
        team = t_res.scalar_one_or_none()
        if team is None:
            team = Team(
                name=cfg["name"],
                short_name=cfg["short_name"],
                city=cfg["city"],
                home_ground=cfg["home_ground"],
            )
            db.add(team)
            await db.flush()

        roster: list[Player] = []
        for idx, (pname, prole) in enumerate(cfg["players"], start=1):
            p_res = await db.execute(select(Player).where(Player.name == pname))
            player = p_res.scalar_one_or_none()
            if player is None:
                player = Player(name=pname, role=prole)
                db.add(player)
                await db.flush()

            tp_res = await db.execute(
                select(TeamPlayer).where(TeamPlayer.team_id == team.id, TeamPlayer.player_id == player.id)
            )
            if tp_res.scalar_one_or_none() is None:
                db.add(TeamPlayer(team_id=team.id, player_id=player.id, jersey_number=idx, batting_order=idx))
            roster.append(player)
        teams_out.append((team, roster))
    await db.flush()
    return teams_out


async def _create_live_demo_match(
    db: AsyncSession,
    team_a: Team,
    roster_a: list[Player],
    team_b: Team,
    roster_b: list[Player],
    bat_first: Team,
    bowl_first: Team,
    bat_roster: list[Player],
    bowl_roster: list[Player],
    overs: int,
) -> Match:
    admin_res = await db.execute(
        select(User.id).where(User.role == UserRole.admin).order_by(User.id.asc()).limit(1)
    )
    owner_id = admin_res.scalar_one_or_none()

    match = Match(
        slug=DEMO_SLUG,
        team_a_id=team_a.id,
        team_b_id=team_b.id,
        overs=overs,
        match_type="T20",
        venue=bat_first.home_ground or "Krikbuzz Stadium",
        status=MatchStatus.live,
        match_state=MatchState.innings_1,
        batting_first_id=bat_first.id,
        current_inning=1,
        created_by=owner_id,
    )
    db.add(match)
    await db.flush()

    for pos, player in enumerate(roster_a, start=1):
        db.add(MatchPlayer(match_id=match.id, player_id=player.id, team_id=team_a.id, batting_position=pos))
    for pos, player in enumerate(roster_b, start=1):
        db.add(MatchPlayer(match_id=match.id, player_id=player.id, team_id=team_b.id, batting_position=pos))

    db.add(
        Innings(
            match_id=match.id,
            innings_number=1,
            batting_team_id=bat_first.id,
            bowling_team_id=bowl_first.id,
            is_completed=False,
        )
    )
    db.add(
        MatchProgress(
            match_id=match.id,
            striker_id=bat_roster[0].id,
            non_striker_id=bat_roster[1].id,
            current_bowler_id=bowl_roster[-1].id,
            current_over=0,
            current_ball=0,
        )
    )
    await db.flush()
    return match


async def ensure_demo_match(db: AsyncSession, overs: Optional[int] = None) -> Match:
    """Idempotently fetch or create the active `slug='demo'` match."""
    res = await db.execute(select(Match).where(Match.slug == DEMO_SLUG))
    existing = res.scalar_one_or_none()
    if existing is not None:
        return existing

    try:
        (team_a, roster_a), (team_b, roster_b) = await _ensure_demo_rosters(db)
        match = await _create_live_demo_match(
            db=db,
            team_a=team_a,
            roster_a=roster_a,
            team_b=team_b,
            roster_b=roster_b,
            bat_first=team_a,
            bowl_first=team_b,
            bat_roster=roster_a,
            bowl_roster=roster_b,
            overs=max(1, min(overs or DEMO_DEFAULT_OVERS, 50)),
        )
        await db.commit()
        await db.refresh(match)
        return match
    except IntegrityError:
        await db.rollback()
        winner_res = await db.execute(select(Match).where(Match.slug == DEMO_SLUG))
        winner = winner_res.scalar_one_or_none()
        if winner is not None:
            return winner
        raise


def _choose_outcome(rng: random.Random, allow_wicket: bool) -> dict[str, Any]:
    weighted = [
        ({"runs": 0}, 28.0),
        ({"runs": 1}, 29.0),
        ({"runs": 2}, 12.0),
        ({"runs": 3}, 3.0),
        ({"runs": 4}, 12.0),
        ({"runs": 6}, 6.0),
        ({"runs": 0, "is_wide": True, "extra_runs": 1}, 4.0),
        ({"runs": 0, "is_no_ball": True, "extra_runs": 1}, 1.5),
        ({"runs": 1, "is_no_ball": True, "extra_runs": 1}, 0.5),
        ({"runs": 1, "is_bye": True}, 1.0),
        ({"runs": 1, "is_leg_bye": True}, 1.0),
    ]
    if allow_wicket:
        weighted.extend(
            [
                ({"runs": 0, "is_wicket": True, "dismissal_type": "caught"}, 1.0),
                ({"runs": 0, "is_wicket": True, "dismissal_type": "bowled"}, 0.6),
                ({"runs": 0, "is_wicket": True, "dismissal_type": "lbw"}, 0.3),
                ({"runs": 0, "is_wicket": True, "dismissal_type": "run_out"}, 0.3),
            ]
        )
    return dict(rng.choices([x[0] for x in weighted], weights=[x[1] for x in weighted], k=1)[0])


async def _squad_ids(db: AsyncSession, match_id: int, team_id: int) -> list[int]:
    res = await db.execute(
        select(MatchPlayer.player_id)
        .where(MatchPlayer.match_id == match_id, MatchPlayer.team_id == team_id)
        .order_by(MatchPlayer.batting_position.asc(), MatchPlayer.player_id.asc())
    )
    return [row[0] for row in res.all()]


async def _dismissed_ids(db: AsyncSession, match_id: int, inning: int) -> set[int]:
    res = await db.execute(
        select(BallEvent.batsman_id, BallEvent.dismissed_player_id, BallEvent.dismissal_type).where(
            BallEvent.match_id == match_id,
            BallEvent.inning == inning,
            BallEvent.is_wicket == True,
        )
    )
    out: set[int] = set()
    for bat_id, dis_id, dtype in res.all():
        out.add(dis_id if dtype == DismissalType.run_out and dis_id else bat_id)
    return out


async def generate_next_demo_ball(
    db: AsyncSession,
    match_id: int,
    outcome_override: Optional[dict[str, Any]] = None,
    rng: Optional[random.Random] = None,
) -> dict[str, Any]:
    """Advance the demo (or targeted) match by one delivery or state transition."""
    match_res = await db.execute(select(Match).where(Match.id == match_id))
    match = match_res.scalar_one_or_none()
    if match is None:
        raise ValueError(f"Match {match_id} not found.")

    if match.match_state == MatchState.innings_break:
        inn2_res = await db.execute(
            select(Innings).where(Innings.match_id == match.id, Innings.innings_number == 2)
        )
        inn2 = inn2_res.scalar_one()
        bat_ids = await _squad_ids(db, match.id, inn2.batting_team_id)
        bowl_ids = await _squad_ids(db, match.id, inn2.bowling_team_id)
        prog_res = await db.execute(select(MatchProgress).where(MatchProgress.match_id == match.id))
        prog = prog_res.scalar_one()
        prog.current_over = 0
        prog.current_ball = 0
        prog.striker_id = bat_ids[0]
        prog.non_striker_id = bat_ids[1]
        prog.current_bowler_id = bowl_ids[-1]
        match.current_inning = 2
        match.match_state = MatchState.innings_2
        await db.commit()
        return {"action": "started_innings_2", "match_id": match.id, "target": inn2.target}

    if match.match_state == MatchState.completed:
        if match.slug == DEMO_SLUG:
            prev_bat = match.batting_first_id
            overs = match.overs
            match.slug = f"demo-archive-{match.id}-{int(time.time())}"
            await db.flush()
            (team_a, roster_a), (team_b, roster_b) = await _ensure_demo_rosters(db)
            if prev_bat == team_a.id:
                new_match = await _create_live_demo_match(
                    db, team_a, roster_a, team_b, roster_b, team_b, team_a, roster_b, roster_a, overs
                )
            else:
                new_match = await _create_live_demo_match(
                    db, team_a, roster_a, team_b, roster_b, team_a, team_b, roster_a, roster_b, overs
                )
            await db.commit()
            await db.refresh(new_match)
            return {
                "action": "restarted_demo_match",
                "archived_match_id": match.id,
                "match_id": new_match.id,
                "slug": new_match.slug,
            }
        return {"action": "match_completed", "match_id": match.id}

    inn_res = await db.execute(
        select(Innings).where(Innings.match_id == match.id, Innings.innings_number == match.current_inning)
    )
    inning = inn_res.scalar_one()
    prog_res = await db.execute(select(MatchProgress).where(MatchProgress.match_id == match.id))
    prog = prog_res.scalar_one()

    bat_ids = await _squad_ids(db, match.id, inning.batting_team_id)
    bowl_ids = await _squad_ids(db, match.id, inning.bowling_team_id)
    out_ids = await _dismissed_ids(db, match.id, match.current_inning)

    striker = prog.striker_id if prog.striker_id and prog.striker_id not in out_ids else None
    non_striker = prog.non_striker_id if prog.non_striker_id and prog.non_striker_id not in out_ids else None

    if striker is None:
        striker = next((pid for pid in bat_ids if pid not in out_ids and pid != non_striker), None)
    if non_striker is None or non_striker == striker:
        non_striker = next((pid for pid in bat_ids if pid not in out_ids and pid != striker), None)
    if not striker or not non_striker:
        return {"action": "no_batters_available", "match_id": match.id}

    bowler = prog.current_bowler_id
    if bowler is None:
        pool = bowl_ids[-5:] if len(bowl_ids) >= 5 else bowl_ids
        bowler = pool[prog.current_over % len(pool)]

    outcome = dict(outcome_override) if outcome_override is not None else _choose_outcome(rng or random.Random(), len(out_ids) < 9)
    dismissed_pid = outcome.get("dismissed_player_id")
    if outcome.get("is_wicket") and outcome.get("dismissal_type") == "run_out" and not dismissed_pid:
        dismissed_pid = striker

    result = await record_ball_event(
        db,
        match,
        BallInput(
            runs=outcome.get("runs", 0),
            is_wide=outcome.get("is_wide", False),
            is_no_ball=outcome.get("is_no_ball", False),
            is_bye=outcome.get("is_bye", False),
            is_leg_bye=outcome.get("is_leg_bye", False),
            extra_runs=outcome.get("extra_runs", 0),
            is_wicket=outcome.get("is_wicket", False),
            dismissal_type=outcome.get("dismissal_type"),
            dismissed_player_id=dismissed_pid,
            striker_id=striker,
            non_striker_id=non_striker,
            bowler_id=bowler,
            event_id=str(uuid.uuid4()),
        ),
    )
    return {
        "action": "ball_recorded",
        "match_id": match.id,
        "sequence_number": result["sequence_number"],
        "scored_inning": result["scored_inning"],
        "match_state": match.match_state.value,
    }


class DemoSimulatorManager:
    """Single-task per worker simulator coordinated across PostgreSQL workers via advisory lock."""

    def __init__(self, interval_seconds: float = DEMO_BALL_INTERVAL_SECONDS):
        self.interval_seconds = max(0.2, interval_seconds)
        self._lock = asyncio.Lock()
        self._task: Optional[asyncio.Task] = None
        self._stop_event = asyncio.Event()
        self._target_match_id: Optional[int] = None
        self._target_slug: Optional[str] = None
        self._holds_leader_lock = False
        self._lock_conn = None

    @property
    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    def status(self) -> dict[str, Any]:
        return {
            "running": self.is_running,
            "match_id": self._target_match_id,
            "slug": self._target_slug,
            "interval_seconds": self.interval_seconds,
            "holds_leader_lock": self._holds_leader_lock,
        }

    async def start(self, match_id: Optional[int] = None, slug: Optional[str] = DEMO_SLUG) -> dict[str, Any]:
        async with self._lock:
            if self.is_running:
                return {"status": "already_running", **self.status()}
            self._target_match_id = match_id
            self._target_slug = slug
            self._stop_event = asyncio.Event()
            self._task = asyncio.create_task(self._loop(), name="krikbuzz-demo-simulator")
            return {"status": "started", **self.status()}

    async def stop(self) -> None:
        async with self._lock:
            task = self._task
            self._stop_event.set()
            if task and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
            self._task = None
            await self._release_lock()

    async def _try_acquire_lock(self) -> bool:
        engine = get_async_engine()
        if engine.dialect.name != "postgresql":
            self._holds_leader_lock = True
            return True

        try:
            if self._lock_conn is None or self._lock_conn.closed:
                conn = await engine.connect()
                self._lock_conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
                self._holds_leader_lock = False

            if self._holds_leader_lock:
                await self._lock_conn.execute(text("SELECT 1"))
                return True

            res = await self._lock_conn.execute(
                text("SELECT pg_try_advisory_lock(:key)"), {"key": DEMO_ADVISORY_LOCK_KEY}
            )
            acquired = bool(res.scalar())
            self._holds_leader_lock = acquired
            return acquired
        except Exception as exc:
            logger.warning("Advisory lock check failed (%s); will retry", type(exc).__name__)
            await self._release_lock()
            return False

    async def _release_lock(self) -> None:
        conn = self._lock_conn
        had_lock = self._holds_leader_lock
        self._lock_conn = None
        self._holds_leader_lock = False
        if conn is not None:
            try:
                if had_lock and not conn.closed:
                    await conn.execute(
                        text("SELECT pg_advisory_unlock(:key)"), {"key": DEMO_ADVISORY_LOCK_KEY}
                    )
            except Exception:
                pass
            try:
                await conn.close()
            except Exception:
                pass

    async def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                if await self._try_acquire_lock():
                    async with get_session_factory()() as db:
                        if self._target_slug == DEMO_SLUG:
                            match = await ensure_demo_match(db)
                            self._target_match_id = match.id
                        elif self._target_match_id is not None:
                            res = await db.execute(select(Match).where(Match.id == self._target_match_id))
                            match = res.scalar_one_or_none()
                        else:
                            match = await ensure_demo_match(db)
                            self._target_match_id = match.id

                        if match is not None:
                            step = await generate_next_demo_ball(db, match.id)
                            if step.get("action") == "restarted_demo_match":
                                self._target_match_id = step.get("match_id")
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Simulator tick error (%s); retrying next cycle", type(exc).__name__)
                await self._release_lock()

            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=self.interval_seconds)
            except asyncio.TimeoutError:
                pass


demo_simulator = DemoSimulatorManager()
