"""Initial baseline schema for Krikbuzz Live (all 12 core tables).

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-26
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    user_role_enum = sa.Enum("fan", "admin", name="userrole")
    player_role_enum = sa.Enum("batsman", "bowler", "all_rounder", "wicket_keeper", name="playerrole")
    match_status_enum = sa.Enum("scheduled", "live", "completed", name="matchstatus")
    match_state_enum = sa.Enum(
        "scheduled", "innings_1", "innings_break", "innings_2", "completed", name="matchstate"
    )
    dismissal_type_enum = sa.Enum(
        "bowled", "caught", "lbw", "run_out", "stumped", "hit_wicket", name="dismissaltype"
    )

    # 1. users
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("email", sa.String(length=120), nullable=False),
        sa.Column("hashed_password", sa.String(length=255), nullable=False),
        sa.Column("role", user_role_enum, nullable=False, server_default="fan"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_users_id", "users", ["id"], unique=False)
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    # 2. teams
    op.create_table(
        "teams",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("short_name", sa.String(length=12), nullable=False),
        sa.Column("city", sa.String(length=100), nullable=True),
        sa.Column("home_ground", sa.String(length=150), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_teams_id", "teams", ["id"], unique=False)

    # 3. players
    op.create_table(
        "players",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("role", player_role_enum, nullable=False, server_default="all_rounder"),
        sa.Column("batting_style", sa.String(length=50), nullable=True),
        sa.Column("bowling_style", sa.String(length=100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_players_id", "players", ["id"], unique=False)
    op.create_index("ix_players_name", "players", ["name"], unique=False)

    # 4. team_players
    op.create_table(
        "team_players",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("team_id", sa.Integer(), sa.ForeignKey("teams.id", ondelete="CASCADE"), nullable=False),
        sa.Column("player_id", sa.Integer(), sa.ForeignKey("players.id", ondelete="CASCADE"), nullable=False),
        sa.Column("jersey_number", sa.Integer(), nullable=True),
        sa.Column("batting_order", sa.Integer(), nullable=True),
        sa.UniqueConstraint("team_id", "player_id", name="uq_team_player"),
    )

    # 5. matches
    op.create_table(
        "matches",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("slug", sa.String(length=64), nullable=True),
        sa.Column("team_a_id", sa.Integer(), sa.ForeignKey("teams.id"), nullable=False),
        sa.Column("team_b_id", sa.Integer(), sa.ForeignKey("teams.id"), nullable=False),
        sa.Column("overs", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("match_type", sa.String(length=20), nullable=False, server_default="T20"),
        sa.Column("venue", sa.String(length=200), nullable=True),
        sa.Column("status", match_status_enum, nullable=False, server_default="scheduled"),
        sa.Column("match_state", match_state_enum, nullable=False, server_default="scheduled"),
        sa.Column("batting_first_id", sa.Integer(), sa.ForeignKey("teams.id"), nullable=True),
        sa.Column("current_inning", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("winner_id", sa.Integer(), sa.ForeignKey("teams.id"), nullable=True),
        sa.Column("result", sa.String(length=255), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("overs BETWEEN 1 AND 50", name="ck_matches_overs_range"),
        sa.CheckConstraint("current_inning IN (1, 2)", name="ck_matches_current_inning"),
    )
    op.create_index("ix_matches_id", "matches", ["id"], unique=False)
    op.create_index("ix_matches_slug", "matches", ["slug"], unique=True)

    # 6. match_players
    op.create_table(
        "match_players",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("player_id", sa.Integer(), sa.ForeignKey("players.id"), nullable=False),
        sa.Column("team_id", sa.Integer(), sa.ForeignKey("teams.id"), nullable=False),
        sa.Column("batting_position", sa.Integer(), nullable=True),
        sa.UniqueConstraint("match_id", "player_id", name="uq_match_player"),
    )
    op.create_index("ix_match_players_match_team", "match_players", ["match_id", "team_id"], unique=False)

    # 7. innings
    op.create_table(
        "innings",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("innings_number", sa.Integer(), nullable=False),
        sa.Column("batting_team_id", sa.Integer(), sa.ForeignKey("teams.id"), nullable=False),
        sa.Column("bowling_team_id", sa.Integer(), sa.ForeignKey("teams.id"), nullable=False),
        sa.Column("target", sa.Integer(), nullable=True),
        sa.Column("is_completed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.UniqueConstraint("match_id", "innings_number", name="uq_match_innings_number"),
        sa.CheckConstraint("innings_number IN (1, 2)", name="ck_innings_number"),
    )

    # 8. match_progress
    op.create_table(
        "match_progress",
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True, nullable=False),
        sa.Column("striker_id", sa.Integer(), sa.ForeignKey("players.id"), nullable=True),
        sa.Column("non_striker_id", sa.Integer(), sa.ForeignKey("players.id"), nullable=True),
        sa.Column("current_bowler_id", sa.Integer(), sa.ForeignKey("players.id"), nullable=True),
        sa.Column("current_over", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("current_ball", sa.Integer(), nullable=False, server_default="0"),
    )

    # 9. ball_events
    op.create_table(
        "ball_events",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True, nullable=False),
        sa.Column("event_id", sa.String(length=36), nullable=False),
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("inning", sa.Integer(), nullable=False),
        sa.Column("over_number", sa.Integer(), nullable=False),
        sa.Column("ball_number", sa.Integer(), nullable=False),
        sa.Column("batsman_id", sa.Integer(), sa.ForeignKey("players.id"), nullable=False),
        sa.Column("non_striker_id", sa.Integer(), sa.ForeignKey("players.id"), nullable=True),
        sa.Column("bowler_id", sa.Integer(), sa.ForeignKey("players.id"), nullable=False),
        sa.Column("runs", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("extra_runs", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_wide", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_no_ball", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_bye", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_leg_bye", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_legal_delivery", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("is_free_hit", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_wicket", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("dismissal_type", dismissal_type_enum, nullable=True),
        sa.Column("dismissed_player_id", sa.Integer(), sa.ForeignKey("players.id"), nullable=True),
        sa.Column("timestamp", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("event_id", name="uq_ball_events_event_id"),
        sa.UniqueConstraint("match_id", "sequence_number", name="uq_ball_events_match_seq"),
        sa.CheckConstraint("inning IN (1, 2)", name="ck_ball_events_inning"),
        sa.CheckConstraint("over_number >= 0", name="ck_ball_events_over_non_neg"),
        sa.CheckConstraint("ball_number >= 0", name="ck_ball_events_ball_non_neg"),
        sa.CheckConstraint("runs >= 0", name="ck_ball_events_runs_non_neg"),
        sa.CheckConstraint("extra_runs >= 0", name="ck_ball_events_extra_runs_non_neg"),
    )
    op.create_index("ix_ball_events_match_inning_over", "ball_events", ["match_id", "inning", "over_number"], unique=False)
    op.create_index("ix_ball_events_batsman", "ball_events", ["batsman_id", "match_id"], unique=False)
    op.create_index("ix_ball_events_bowler", "ball_events", ["bowler_id", "match_id"], unique=False)

    # 10. predictions
    op.create_table(
        "predictions",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("innings", sa.Integer(), nullable=False),
        sa.Column("over_number", sa.Integer(), nullable=False),
        sa.Column("bucket", sa.String(length=10), nullable=False),
        sa.Column("actual_runs", sa.Integer(), nullable=True),
        sa.Column("points", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("scored_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("match_id", "user_id", "innings", "over_number", name="uq_prediction_match_user_inn_over"),
        sa.CheckConstraint("innings IN (1, 2)", name="ck_predictions_innings"),
        sa.CheckConstraint("over_number >= 0", name="ck_predictions_over_non_neg"),
        sa.CheckConstraint("bucket IN ('0-5', '6-10', '11+')", name="ck_predictions_bucket"),
        sa.CheckConstraint("status IN ('pending', 'scored')", name="ck_predictions_status"),
    )
    op.create_index("ix_predictions_id", "predictions", ["id"], unique=False)
    op.create_index("ix_predictions_match_inn_over", "predictions", ["match_id", "innings", "over_number"], unique=False)
    op.create_index("ix_predictions_match_user", "predictions", ["match_id", "user_id"], unique=False)

    # 11. chat_messages
    op.create_table(
        "chat_messages",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("text", sa.String(length=500), nullable=False),
        sa.Column("moderation_status", sa.String(length=20), nullable=False, server_default="approved"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("moderation_status IN ('approved', 'rejected')", name="ck_chat_moderation_status"),
    )
    op.create_index("ix_chat_messages_id", "chat_messages", ["id"], unique=False)
    op.create_index("ix_chat_messages_match_id", "chat_messages", ["match_id", "id"], unique=False)
    op.create_index("ix_chat_messages_match_created", "chat_messages", ["match_id", "created_at"], unique=False)

    # 12. ball_commentary
    op.create_table(
        "ball_commentary",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("ball_event_id", sa.BigInteger(), sa.ForeignKey("ball_events.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("innings", sa.Integer(), nullable=False),
        sa.Column("commentary_text", sa.Text(), nullable=True),
        sa.Column("provider", sa.String(length=20), nullable=False, server_default="fallback"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("ball_event_id", name="uq_ball_commentary_ball_event"),
        sa.CheckConstraint("innings IN (1, 2)", name="ck_ball_commentary_innings"),
        sa.CheckConstraint("status IN ('pending', 'completed', 'failed')", name="ck_ball_commentary_status"),
    )
    op.create_index("ix_ball_commentary_id", "ball_commentary", ["id"], unique=False)
    op.create_index("ix_ball_commentary_match_inn_seq", "ball_commentary", ["match_id", "innings", "sequence_number"], unique=False)


def downgrade() -> None:
    op.drop_table("ball_commentary")
    op.drop_table("chat_messages")
    op.drop_table("predictions")
    op.drop_table("ball_events")
    op.drop_table("match_progress")
    op.drop_table("innings")
    op.drop_table("match_players")
    op.drop_table("matches")
    op.drop_table("team_players")
    op.drop_table("players")
    op.drop_table("teams")
    op.drop_table("users")
    for enum_name in ("dismissaltype", "matchstate", "matchstatus", "playerrole", "userrole"):
        sa.Enum(name=enum_name).drop(op.get_bind(), checkfirst=True)
