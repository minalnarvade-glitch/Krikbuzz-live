"""SQLAlchemy 2.0 DeclarativeBase models for Krikbuzz Live (12 core + 3 external cache tables)."""

from __future__ import annotations

import enum
from datetime import date, datetime
from typing import Any, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


# ─────────────────────────────────────────────
# Enums
# ─────────────────────────────────────────────

class UserRole(str, enum.Enum):
    fan = "fan"
    admin = "admin"


class PlayerRole(str, enum.Enum):
    batsman = "batsman"
    bowler = "bowler"
    all_rounder = "all_rounder"
    wicket_keeper = "wicket_keeper"


class MatchStatus(str, enum.Enum):
    scheduled = "scheduled"
    live = "live"
    completed = "completed"


class MatchState(str, enum.Enum):
    scheduled = "scheduled"
    innings_1 = "innings_1"
    innings_break = "innings_break"
    innings_2 = "innings_2"
    completed = "completed"


class DismissalType(str, enum.Enum):
    bowled = "bowled"
    caught = "caught"
    lbw = "lbw"
    run_out = "run_out"
    stumped = "stumped"
    hit_wicket = "hit_wicket"


# ─────────────────────────────────────────────
# 1. Users
# ─────────────────────────────────────────────

class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    email: Mapped[str] = mapped_column(String(120), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, name="userrole"),
        nullable=False,
        default=UserRole.fan,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


# ─────────────────────────────────────────────
# 2. Teams, 3. Players, 4. TeamPlayers
# ─────────────────────────────────────────────

class Team(Base):
    __tablename__ = "teams"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    short_name: Mapped[str] = mapped_column(String(12), nullable=False)
    city: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    home_ground: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Player(Base):
    __tablename__ = "players"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    role: Mapped[PlayerRole] = mapped_column(
        Enum(PlayerRole, name="playerrole"),
        nullable=False,
        default=PlayerRole.all_rounder,
    )
    batting_style: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    bowling_style: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class TeamPlayer(Base):
    __tablename__ = "team_players"
    __table_args__ = (UniqueConstraint("team_id", "player_id", name="uq_team_player"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id", ondelete="CASCADE"), nullable=False)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"), nullable=False)
    jersey_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    batting_order: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


# ─────────────────────────────────────────────
# 5. Matches, 6. MatchPlayers, 7. Innings, 8. MatchProgress
# ─────────────────────────────────────────────

class Match(Base):
    __tablename__ = "matches"
    __table_args__ = (
        CheckConstraint("overs BETWEEN 1 AND 50", name="ck_matches_overs_range"),
        CheckConstraint("current_inning IN (1, 2)", name="ck_matches_current_inning"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    slug: Mapped[Optional[str]] = mapped_column(String(64), unique=True, index=True, nullable=True)
    team_a_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), nullable=False)
    team_b_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), nullable=False)
    overs: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    match_type: Mapped[str] = mapped_column(String(20), nullable=False, default="T20")
    venue: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    status: Mapped[MatchStatus] = mapped_column(
        Enum(MatchStatus, name="matchstatus"), nullable=False, default=MatchStatus.scheduled
    )
    match_state: Mapped[MatchState] = mapped_column(
        Enum(MatchState, name="matchstate"), nullable=False, default=MatchState.scheduled
    )
    batting_first_id: Mapped[Optional[int]] = mapped_column(ForeignKey("teams.id"), nullable=True)
    current_inning: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    winner_id: Mapped[Optional[int]] = mapped_column(ForeignKey("teams.id"), nullable=True)
    result: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    team_a: Mapped["Team"] = relationship(foreign_keys=[team_a_id])
    team_b: Mapped["Team"] = relationship(foreign_keys=[team_b_id])


class MatchPlayer(Base):
    __tablename__ = "match_players"
    __table_args__ = (
        UniqueConstraint("match_id", "player_id", name="uq_match_player"),
        Index("ix_match_players_match_team", "match_id", "team_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), nullable=False)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), nullable=False)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), nullable=False)
    batting_position: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


class Innings(Base):
    __tablename__ = "innings"
    __table_args__ = (
        UniqueConstraint("match_id", "innings_number", name="uq_match_innings_number"),
        CheckConstraint("innings_number IN (1, 2)", name="ck_innings_number"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), nullable=False)
    innings_number: Mapped[int] = mapped_column(Integer, nullable=False)
    batting_team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), nullable=False)
    bowling_team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), nullable=False)
    target: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    is_completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class MatchProgress(Base):
    __tablename__ = "match_progress"

    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True)
    striker_id: Mapped[Optional[int]] = mapped_column(ForeignKey("players.id"), nullable=True)
    non_striker_id: Mapped[Optional[int]] = mapped_column(ForeignKey("players.id"), nullable=True)
    current_bowler_id: Mapped[Optional[int]] = mapped_column(ForeignKey("players.id"), nullable=True)
    current_over: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    current_ball: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


# ─────────────────────────────────────────────
# 9. BallEvents (Immutable Single Source of Truth)
# ─────────────────────────────────────────────

class BallEvent(Base):
    __tablename__ = "ball_events"
    __table_args__ = (
        UniqueConstraint("match_id", "sequence_number", name="uq_ball_events_match_seq"),
        CheckConstraint("inning IN (1, 2)", name="ck_ball_events_inning"),
        CheckConstraint("over_number >= 0", name="ck_ball_events_over_non_neg"),
        CheckConstraint("ball_number >= 0", name="ck_ball_events_ball_non_neg"),
        CheckConstraint("runs >= 0", name="ck_ball_events_runs_non_neg"),
        CheckConstraint("extra_runs >= 0", name="ck_ball_events_extra_runs_non_neg"),
        Index("ix_ball_events_match_inning_over", "match_id", "inning", "over_number"),
        Index("ix_ball_events_batsman", "batsman_id", "match_id"),
        Index("ix_ball_events_bowler", "bowler_id", "match_id"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    event_id: Mapped[str] = mapped_column(String(36), unique=True, nullable=False)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), nullable=False)
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    inning: Mapped[int] = mapped_column(Integer, nullable=False)
    over_number: Mapped[int] = mapped_column(Integer, nullable=False)
    ball_number: Mapped[int] = mapped_column(Integer, nullable=False)
    batsman_id: Mapped[int] = mapped_column(ForeignKey("players.id"), nullable=False)
    non_striker_id: Mapped[Optional[int]] = mapped_column(ForeignKey("players.id"), nullable=True)
    bowler_id: Mapped[int] = mapped_column(ForeignKey("players.id"), nullable=False)
    runs: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    extra_runs: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_wide: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_no_ball: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_bye: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_leg_bye: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_legal_delivery: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_free_hit: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_wicket: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    dismissal_type: Mapped[Optional[DismissalType]] = mapped_column(
        Enum(DismissalType, name="dismissaltype"), nullable=True
    )
    dismissed_player_id: Mapped[Optional[int]] = mapped_column(ForeignKey("players.id"), nullable=True)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


# ─────────────────────────────────────────────
# 10. Predictions, 11. ChatMessages, 12. BallCommentary
# ─────────────────────────────────────────────

class Prediction(Base):
    __tablename__ = "predictions"
    __table_args__ = (
        UniqueConstraint("match_id", "user_id", "innings", "over_number", name="uq_prediction_match_user_inn_over"),
        CheckConstraint("innings IN (1, 2)", name="ck_predictions_innings"),
        CheckConstraint("over_number >= 0", name="ck_predictions_over_non_neg"),
        CheckConstraint("bucket IN ('0-5', '6-10', '11+')", name="ck_predictions_bucket"),
        CheckConstraint("status IN ('pending', 'scored')", name="ck_predictions_status"),
        Index("ix_predictions_match_inn_over", "match_id", "innings", "over_number"),
        Index("ix_predictions_match_user", "match_id", "user_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    innings: Mapped[int] = mapped_column(Integer, nullable=False)
    over_number: Mapped[int] = mapped_column(Integer, nullable=False)
    bucket: Mapped[str] = mapped_column(String(10), nullable=False)
    actual_runs: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    points: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    scored_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        CheckConstraint("moderation_status IN ('approved', 'rejected')", name="ck_chat_moderation_status"),
        Index("ix_chat_messages_match_id", "match_id", "id"),
        Index("ix_chat_messages_match_created", "match_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    text: Mapped[str] = mapped_column(String(500), nullable=False)
    moderation_status: Mapped[str] = mapped_column(String(20), nullable=False, default="approved")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class BallCommentary(Base):
    __tablename__ = "ball_commentary"
    __table_args__ = (
        UniqueConstraint("ball_event_id", name="uq_ball_commentary_ball_event"),
        CheckConstraint("innings IN (1, 2)", name="ck_ball_commentary_innings"),
        CheckConstraint("status IN ('pending', 'completed', 'failed')", name="ck_ball_commentary_status"),
        Index("ix_ball_commentary_match_inn_seq", "match_id", "innings", "sequence_number"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), nullable=False)
    ball_event_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        ForeignKey("ball_events.id", ondelete="CASCADE"),
        nullable=False,
    )
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    innings: Mapped[int] = mapped_column(Integer, nullable=False)
    commentary_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    provider: Mapped[str] = mapped_column(String(20), nullable=False, default="fallback")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


# ─────────────────────────────────────────────
# 13. ExternalMatches, 14. ExternalMatchScorecards, 15. ProviderUsageLogs
# Additive cache tables for real CricketData (CricAPI) fixtures.
# Completely separate from internal demo/scoring tables (`matches`, `ball_events`, etc.).
# ─────────────────────────────────────────────

class ExternalMatch(Base):
    __tablename__ = "external_matches"
    __table_args__ = (
        UniqueConstraint("provider", "external_id", name="uq_external_matches_provider_ext_id"),
        CheckConstraint(
            "normalized_status IN ('live', 'upcoming', 'completed')",
            name="ck_external_matches_normalized_status",
        ),
        Index("ix_external_matches_status_start", "normalized_status", "start_time_gmt"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    provider: Mapped[str] = mapped_column(String(32), nullable=False, default="cricketdata")
    external_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    series_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    match_type: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    status_text: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    normalized_status: Mapped[str] = mapped_column(String(20), nullable=False, default="upcoming")
    venue: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    start_time_gmt: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    teams_json: Mapped[Optional[list[Any]]] = mapped_column(JSON, nullable=True)
    team_info_json: Mapped[Optional[list[Any]]] = mapped_column(JSON, nullable=True)
    score_json: Mapped[Optional[list[Any]]] = mapped_column(JSON, nullable=True)
    toss_winner: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    toss_choice: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    match_winner: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    fantasy_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    bbb_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    has_squad: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    has_scorecard: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    match_started: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    match_ended: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Raw sanitized provider payload (`apikey` MUST always be stripped before saving).
    raw_payload: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    last_synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class ExternalMatchScorecard(Base):
    __tablename__ = "external_match_scorecards"
    __table_args__ = (
        UniqueConstraint("external_match_id", name="uq_external_match_scorecards_match"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    external_match_id: Mapped[int] = mapped_column(
        ForeignKey("external_matches.id", ondelete="CASCADE"), nullable=False
    )
    # Sanitized scorecard array/object (`apikey` stripped).
    scorecard_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ProviderUsageLog(Base):
    __tablename__ = "provider_usage_logs"
    __table_args__ = (
        UniqueConstraint("provider", "usage_date", name="uq_provider_usage_provider_date"),
        CheckConstraint("hits_count >= 0", name="ck_provider_usage_hits_non_neg"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    provider: Mapped[str] = mapped_column(String(32), nullable=False, default="cricketdata")
    usage_date: Mapped[date] = mapped_column(Date, nullable=False)
    hits_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class ExternalMatchChatMessage(Base):
    """Isolated fan chat room messages for real external provider matches."""

    __tablename__ = "external_match_chat_messages"
    __table_args__ = (
        Index("ix_ext_match_chat_match_id", "external_match_id", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    external_match_id: Mapped[int] = mapped_column(
        ForeignKey("external_matches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    moderation_status: Mapped[str] = mapped_column(String(20), nullable=False, default="approved")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ExternalMatchPrediction(Base):
    """Winner predictions for real provider matches (kept strictly separate from demo over predictions)."""

    __tablename__ = "external_match_predictions"
    __table_args__ = (
        UniqueConstraint("external_match_id", "user_id", name="uq_ext_match_pred_match_user"),
        CheckConstraint(
            "status IN ('pending', 'scored')",
            name="ck_ext_match_pred_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    external_match_id: Mapped[int] = mapped_column(
        ForeignKey("external_matches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    predicted_winner: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    is_correct: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    points_awarded: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    scored_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class ExternalMatchVote(Base):
    """Fan sentiment poll vote for a real provider match (one active vote per fan per match)."""

    __tablename__ = "external_match_votes"
    __table_args__ = (
        UniqueConstraint("external_match_id", "user_id", name="uq_ext_match_vote_match_user"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    external_match_id: Mapped[int] = mapped_column(
        ForeignKey("external_matches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    team_choice: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class ExternalMatchCommentary(Base):
    """Snapshot-grounded AI / match-state commentary for real provider matches."""

    __tablename__ = "external_match_commentary"
    __table_args__ = (
        UniqueConstraint(
            "external_match_id",
            "snapshot_hash",
            name="uq_ext_match_commentary_match_snapshot",
        ),
        CheckConstraint(
            "source_provider IN ('gemini', 'fallback')",
            name="ck_ext_match_commentary_source_provider",
        ),
        Index("ix_ext_match_commentary_match_id", "external_match_id", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    external_match_id: Mapped[int] = mapped_column(
        ForeignKey("external_matches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False, default="cricketdata")
    external_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    score_snapshot_text: Mapped[str] = mapped_column(Text, nullable=False)
    commentary_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_provider: Mapped[str] = mapped_column(String(20), nullable=False, default="fallback")
    source_label: Mapped[str] = mapped_column(String(64), nullable=False, default="Match-State Commentary")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class InningsSummary(Base):
    """Post-innings AI summary with exactly 3 verified highlights (separate from ball commentary)."""

    __tablename__ = "innings_summaries"
    __table_args__ = (
        UniqueConstraint("match_id", "innings", name="uq_innings_summary_match_innings"),
        CheckConstraint("innings IN (1, 2)", name="ck_innings_summary_innings"),
        CheckConstraint(
            "source_provider IN ('gemini', 'fallback')",
            name="ck_innings_summary_source_provider",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    match_id: Mapped[int] = mapped_column(
        ForeignKey("matches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    innings: Mapped[int] = mapped_column(Integer, nullable=False)
    highlights_json: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    source_provider: Mapped[str] = mapped_column(String(20), nullable=False, default="fallback")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="completed")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
