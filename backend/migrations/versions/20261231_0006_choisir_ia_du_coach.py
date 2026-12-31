"""Choisir l'IA du coach : Claude Code ou API Claude

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "app_settings",
        sa.Column(
            "coach_provider",
            sa.Enum(
                "claude_code",
                "api",
                name="coach_provider",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            server_default="claude_code",
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("app_settings", "coach_provider")
