"""Choisir la vitesse du coach : rapide ou approfondi

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "app_settings",
        sa.Column(
            "coach_speed",
            sa.Enum(
                "fast",
                "deep",
                name="coach_speed",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            server_default="fast",
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("app_settings", "coach_speed")
