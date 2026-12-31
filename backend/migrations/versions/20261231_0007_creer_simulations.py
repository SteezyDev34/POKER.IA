"""Créer les simulations et les conseils du coach en simulation

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

KIND = op.f("ck_coach_runs_kind")


def upgrade() -> None:
    op.create_table(
        "simulations",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("hand_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "mode",
            sa.Enum(
                "replay", "deal", name="mode", native_enum=False, create_constraint=True, length=16
            ),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("button_seat", sa.SmallInteger(), nullable=False),
        sa.Column("players", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("board", sa.String(length=14), nullable=False),
        sa.Column("actions", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("start", sa.SmallInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["hand_id"], ["hands.id"], name=op.f("fk_simulations_hand_id_hands"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_simulations")),
    )
    op.create_index(op.f("ix_simulations_hand_id"), "simulations", ["hand_id"], unique=False)
    op.add_column("coach_runs", sa.Column("simulation_id", sa.BigInteger(), nullable=True))
    op.create_index(
        op.f("ix_coach_runs_simulation_id"), "coach_runs", ["simulation_id"], unique=False
    )
    op.create_foreign_key(
        op.f("fk_coach_runs_simulation_id_simulations"),
        "coach_runs",
        "simulations",
        ["simulation_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_constraint(KIND, "coach_runs", type_="check")
    op.create_check_constraint(KIND, "coach_runs", "kind IN ('hand', 'question', 'simulation')")


def downgrade() -> None:
    op.execute("DELETE FROM coach_runs WHERE kind = 'simulation'")
    op.drop_constraint(KIND, "coach_runs", type_="check")
    op.create_check_constraint(KIND, "coach_runs", "kind IN ('hand', 'question')")
    op.drop_constraint(
        op.f("fk_coach_runs_simulation_id_simulations"), "coach_runs", type_="foreignkey"
    )
    op.drop_index(op.f("ix_coach_runs_simulation_id"), table_name="coach_runs")
    op.drop_column("coach_runs", "simulation_id")
    op.drop_index(op.f("ix_simulations_hand_id"), table_name="simulations")
    op.drop_table("simulations")
