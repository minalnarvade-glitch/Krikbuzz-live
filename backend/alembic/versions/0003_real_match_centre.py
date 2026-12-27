"""Additive schema for Real Match Centre interactive features.

Revision ID: 0003_real_match_centre
Revises: 0002_external_matches
Create Date: 2026-12-27

Strictly additive: creates `external_match_chat_messages`,
`external_match_predictions`, and `external_match_votes`.
Does not alter, drop, or truncate any existing tables.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003_real_match_centre"
down_revision: Union[str, None] = "0002_external_matches"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "external_match_chat_messages",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column(
            "external_match_id",
            sa.Integer(),
            sa.ForeignKey("external_matches.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("moderation_status", sa.String(length=20), nullable=False, server_default="approved"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_external_match_chat_messages_id", "external_match_chat_messages", ["id"])
    op.create_index(
        "ix_external_match_chat_messages_external_match_id",
        "external_match_chat_messages",
        ["external_match_id"],
    )
    op.create_index(
        "ix_external_match_chat_messages_user_id",
        "external_match_chat_messages",
        ["user_id"],
    )
    op.create_index(
        "ix_ext_match_chat_match_id",
        "external_match_chat_messages",
        ["external_match_id", "id"],
    )

    op.create_table(
        "external_match_predictions",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column(
            "external_match_id",
            sa.Integer(),
            sa.ForeignKey("external_matches.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("predicted_winner", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("is_correct", sa.Boolean(), nullable=True),
        sa.Column("points_awarded", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("scored_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("external_match_id", "user_id", name="uq_ext_match_pred_match_user"),
        sa.CheckConstraint("status IN ('pending', 'scored')", name="ck_ext_match_pred_status"),
    )
    op.create_index("ix_external_match_predictions_id", "external_match_predictions", ["id"])
    op.create_index(
        "ix_external_match_predictions_external_match_id",
        "external_match_predictions",
        ["external_match_id"],
    )
    op.create_index(
        "ix_external_match_predictions_user_id",
        "external_match_predictions",
        ["user_id"],
    )

    op.create_table(
        "external_match_votes",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column(
            "external_match_id",
            sa.Integer(),
            sa.ForeignKey("external_matches.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("team_choice", sa.String(length=120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("external_match_id", "user_id", name="uq_ext_match_vote_match_user"),
    )
    op.create_index("ix_external_match_votes_id", "external_match_votes", ["id"])
    op.create_index(
        "ix_external_match_votes_external_match_id",
        "external_match_votes",
        ["external_match_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_external_match_votes_external_match_id", table_name="external_match_votes")
    op.drop_index("ix_external_match_votes_id", table_name="external_match_votes")
    op.drop_table("external_match_votes")

    op.drop_index("ix_external_match_predictions_user_id", table_name="external_match_predictions")
    op.drop_index("ix_external_match_predictions_external_match_id", table_name="external_match_predictions")
    op.drop_index("ix_external_match_predictions_id", table_name="external_match_predictions")
    op.drop_table("external_match_predictions")

    op.drop_index("ix_ext_match_chat_match_id", table_name="external_match_chat_messages")
    op.drop_index("ix_external_match_chat_messages_user_id", table_name="external_match_chat_messages")
    op.drop_index("ix_external_match_chat_messages_external_match_id", table_name="external_match_chat_messages")
    op.drop_index("ix_external_match_chat_messages_id", table_name="external_match_chat_messages")
    op.drop_table("external_match_chat_messages")
