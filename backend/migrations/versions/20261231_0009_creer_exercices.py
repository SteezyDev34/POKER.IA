"""Créer les exercices préparés à l'avance, et leurs boards dans les simulations

Revision ID: 0009
Revises: 0008
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "exercises",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("hand_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("button_seat", sa.SmallInteger(), nullable=False),
        sa.Column("cards", sa.String(length=5), nullable=False),
        sa.Column("boards", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(
            ["hand_id"], ["hands.id"], name=op.f("fk_exercises_hand_id_hands"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_exercises")),
    )
    op.create_index(op.f("ix_exercises_hand_id"), "exercises", ["hand_id"], unique=False)
    op.add_column("simulations", sa.Column("title", sa.Text(), nullable=True))
    op.add_column(
        "simulations",
        sa.Column(
            "boards",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    # Sans ses boards préparés, une simulation dont le board n'est pas choisi ne peut plus se jouer.
    op.execute("DELETE FROM simulations WHERE board = ''")
    op.drop_column("simulations", "boards")
    op.drop_column("simulations", "title")
    op.drop_index(op.f("ix_exercises_hand_id"), table_name="exercises")
    op.drop_table("exercises")
