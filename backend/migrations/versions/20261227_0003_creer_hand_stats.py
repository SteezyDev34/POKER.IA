"""Créer la table des stats par main

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "hand_stats",
        sa.Column("hand_id", sa.BigInteger(), nullable=False),
        sa.Column("player_id", sa.BigInteger(), nullable=False),
        sa.Column("vpip_made", sa.SmallInteger(), nullable=False),
        sa.Column("vpip_chances", sa.SmallInteger(), nullable=False),
        sa.Column("pfr_made", sa.SmallInteger(), nullable=False),
        sa.Column("pfr_chances", sa.SmallInteger(), nullable=False),
        sa.Column("three_bet_made", sa.SmallInteger(), nullable=False),
        sa.Column("three_bet_chances", sa.SmallInteger(), nullable=False),
        sa.Column("fold_to_three_bet_made", sa.SmallInteger(), nullable=False),
        sa.Column("fold_to_three_bet_chances", sa.SmallInteger(), nullable=False),
        sa.Column("c_bet_made", sa.SmallInteger(), nullable=False),
        sa.Column("c_bet_chances", sa.SmallInteger(), nullable=False),
        sa.Column("fold_to_c_bet_made", sa.SmallInteger(), nullable=False),
        sa.Column("fold_to_c_bet_chances", sa.SmallInteger(), nullable=False),
        sa.Column("aggression_made", sa.SmallInteger(), nullable=False),
        sa.Column("aggression_chances", sa.SmallInteger(), nullable=False),
        sa.Column("wtsd_made", sa.SmallInteger(), nullable=False),
        sa.Column("wtsd_chances", sa.SmallInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["hand_id", "player_id"],
            ["hand_players.hand_id", "hand_players.player_id"],
            name=op.f("fk_hand_stats_hand_id_player_id_hand_players"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("hand_id", "player_id", name=op.f("pk_hand_stats")),
    )
    op.create_index(op.f("ix_hand_stats_player_id"), "hand_stats", ["player_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_hand_stats_player_id"), table_name="hand_stats")
    op.drop_table("hand_stats")
