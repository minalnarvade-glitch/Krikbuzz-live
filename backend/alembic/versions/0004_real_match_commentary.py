"""Additive schema for Real Match AI / match-state commentary.

Revision ID: 0004_real_match_commentary
Revises: 0003_real_match_centre
Create Date: 2026-12-27

Strictly additive: creates `external_match_commentary`.
Does not alter, drop, or truncate any existing tables.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004_real_match_commentary"
down_revision: Union[str, None] = "0003_real_match_centre"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "external_match_commentary",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column(
            "external_match_id",
            sa.Integer(),
            sa.ForeignKey("external_matches.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=32), nullable=False, server_default="cricketdata"),
        sa.Column("external_id", sa.String(length=128), nullable=False),
        sa.Column("snapshot_hash", sa.String(length=64), nullable=False),
        sa.Column("score_snapshot_text", sa.Text(), nullable=False),
        sa.Column("commentary_text", sa.Text(), nullable=False),
        sa.Column("source_provider", sa.String(length=20), nullable=False, server_default="fallback"),
        sa.Column(
            "source_label",
            sa.String(length=64),
            nullable=False,
            server_default="Match-State Commentary",
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint(
            "external_match_id",
            "snapshot_hash",
            name="uq_ext_match_commentary_match_snapshot",
        ),
        sa.CheckConstraint(
            "source_provider IN ('gemini', 'fallback')",
            name="ck_ext_match_commentary_source_provider",
        ),
    )
    op.create_index("ix_external_match_commentary_id", "external_match_commentary", ["id"])
    op.create_index(
        "ix_external_match_commentary_external_match_id",
        "external_match_commentary",
        ["external_match_id"],
    )
    op.create_index(
        "ix_external_match_commentary_external_id",
        "external_match_commentary",
        ["external_id"],
    )
    op.create_index(
        "ix_ext_match_commentary_match_id",
        "external_match_commentary",
        ["external_match_id", "id"],
    )


def downgrade() -> None:
    op.drop_index("ix_ext_match_commentary_match_id", table_name="external_match_commentary")
    op.drop_index("ix_external_match_commentary_external_id", table_name="external_match_commentary")
    op.drop_index(
        "ix_external_match_commentary_external_match_id",
        table_name="external_match_commentary",
    )
    op.drop_index("ix_external_match_commentary_id", table_name="external_match_commentary")
    op.drop_table("external_match_commentary")
