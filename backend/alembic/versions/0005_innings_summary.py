"""Additive schema for G2 AI innings summaries (exactly 3 verified highlights).

Revision ID: 0005_innings_summary
Revises: 0004_real_match_commentary
Create Date: 2026-12-27

Strictly additive: creates `innings_summaries` separate from `ball_commentary`.
Does not alter, drop, or truncate any existing tables.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005_innings_summary"
down_revision: Union[str, None] = "0004_real_match_commentary"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "innings_summaries",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column(
            "match_id",
            sa.Integer(),
            sa.ForeignKey("matches.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("innings", sa.Integer(), nullable=False),
        sa.Column("highlights_json", sa.JSON(), nullable=False),
        sa.Column("source_provider", sa.String(length=20), nullable=False, server_default="fallback"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="completed"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("match_id", "innings", name="uq_innings_summary_match_innings"),
        sa.CheckConstraint("innings IN (1, 2)", name="ck_innings_summary_innings"),
        sa.CheckConstraint(
            "source_provider IN ('gemini', 'fallback')",
            name="ck_innings_summary_source_provider",
        ),
    )
    op.create_index("ix_innings_summaries_id", "innings_summaries", ["id"])
    op.create_index("ix_innings_summaries_match_id", "innings_summaries", ["match_id"])


def downgrade() -> None:
    op.drop_index("ix_innings_summaries_match_id", table_name="innings_summaries")
    op.drop_index("ix_innings_summaries_id", table_name="innings_summaries")
    op.drop_table("innings_summaries")
