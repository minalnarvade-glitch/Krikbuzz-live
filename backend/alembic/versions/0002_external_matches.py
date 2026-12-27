"""Additive schema for CricketData (CricAPI) external match caching.

Revision ID: 0002_external_matches
Revises: 0001_initial_schema
Create Date: 2026-12-26

Strictly additive: creates `external_matches`, `external_match_scorecards`,
and `provider_usage_logs`. Does not modify, drop, or truncate any existing tables.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_external_matches"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "external_matches",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False, server_default="cricketdata"),
        sa.Column("external_id", sa.String(length=80), nullable=False),
        sa.Column("series_id", sa.String(length=80), nullable=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("match_type", sa.String(length=32), nullable=True),
        sa.Column("status_text", sa.String(length=255), nullable=True),
        sa.Column("normalized_status", sa.String(length=20), nullable=False, server_default="upcoming"),
        sa.Column("venue", sa.String(length=255), nullable=True),
        sa.Column("start_time_gmt", sa.DateTime(timezone=True), nullable=True),
        sa.Column("teams_json", sa.JSON(), nullable=True),
        sa.Column("team_info_json", sa.JSON(), nullable=True),
        sa.Column("score_json", sa.JSON(), nullable=True),
        sa.Column("toss_winner", sa.String(length=120), nullable=True),
        sa.Column("toss_choice", sa.String(length=40), nullable=True),
        sa.Column("match_winner", sa.String(length=120), nullable=True),
        sa.Column("fantasy_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("bbb_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("has_squad", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("has_scorecard", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("match_started", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("match_ended", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("raw_payload", sa.JSON(), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("provider", "external_id", name="uq_external_matches_provider_ext_id"),
        sa.CheckConstraint(
            "normalized_status IN ('live', 'upcoming', 'completed')",
            name="ck_external_matches_normalized_status",
        ),
    )
    op.create_index("ix_external_matches_id", "external_matches", ["id"])
    op.create_index("ix_external_matches_external_id", "external_matches", ["external_id"])
    op.create_index(
        "ix_external_matches_status_start",
        "external_matches",
        ["normalized_status", "start_time_gmt"],
    )

    op.create_table(
        "external_match_scorecards",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column(
            "external_match_id",
            sa.Integer(),
            sa.ForeignKey("external_matches.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("scorecard_json", sa.JSON(), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("external_match_id", name="uq_external_match_scorecards_match"),
    )
    op.create_index("ix_external_match_scorecards_id", "external_match_scorecards", ["id"])

    op.create_table(
        "provider_usage_logs",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False, server_default="cricketdata"),
        sa.Column("usage_date", sa.Date(), nullable=False),
        sa.Column("hits_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("provider", "usage_date", name="uq_provider_usage_provider_date"),
        sa.CheckConstraint("hits_count >= 0", name="ck_provider_usage_hits_non_neg"),
    )
    op.create_index("ix_provider_usage_logs_id", "provider_usage_logs", ["id"])


def downgrade() -> None:
    op.drop_index("ix_provider_usage_logs_id", table_name="provider_usage_logs")
    op.drop_table("provider_usage_logs")

    op.drop_index("ix_external_match_scorecards_id", table_name="external_match_scorecards")
    op.drop_table("external_match_scorecards")

    op.drop_index("ix_external_matches_status_start", table_name="external_matches")
    op.drop_index("ix_external_matches_external_id", table_name="external_matches")
    op.drop_index("ix_external_matches_id", table_name="external_matches")
    op.drop_table("external_matches")
