"""Créer les tables des mains, sessions, joueurs et actions

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "import_errors",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("site", sa.String(length=32), nullable=False),
        sa.Column("fichier", sa.Text(), nullable=False),
        sa.Column("numero_main", sa.String(length=64), nullable=True),
        sa.Column("raison", sa.Text(), nullable=False),
        sa.Column("texte_origine", sa.Text(), nullable=False),
        sa.Column(
            "date_import",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_import_errors")),
    )
    op.create_index(op.f("ix_import_errors_fichier"), "import_errors", ["fichier"], unique=False)
    op.create_table(
        "players",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("site", sa.String(length=32), nullable=False),
        sa.Column("pseudo", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_players")),
        sa.UniqueConstraint("site", "pseudo", name=op.f("uq_players_site_pseudo")),
    )
    op.create_table(
        "sessions",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("site", sa.String(length=32), nullable=False),
        sa.Column("table_name", sa.Text(), nullable=False),
        sa.Column("date_debut", sa.DateTime(timezone=True), nullable=False),
        sa.Column("date_fin", sa.DateTime(timezone=True), nullable=False),
        sa.Column("stakes", sa.String(length=32), nullable=False),
        sa.CheckConstraint("date_fin >= date_debut", name=op.f("ck_sessions_dates")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sessions")),
    )
    op.create_index(
        op.f("ix_sessions_site_table_name"), "sessions", ["site", "table_name"], unique=False
    )
    op.create_table(
        "hands",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("site", sa.String(length=32), nullable=False),
        sa.Column("numero_main", sa.String(length=64), nullable=False),
        sa.Column("session_id", sa.BigInteger(), nullable=True),
        sa.Column("date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("format", sa.String(length=16), nullable=False),
        sa.Column("table_name", sa.Text(), nullable=False),
        sa.Column("nb_sieges", sa.SmallInteger(), nullable=False),
        sa.Column("stakes", sa.String(length=32), nullable=False),
        sa.Column("devise", sa.String(length=3), nullable=False),
        sa.Column("small_blind", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("big_blind", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("button_seat", sa.SmallInteger(), nullable=False),
        sa.Column("board", sa.String(length=14), nullable=False),
        sa.Column("pot_final", sa.Numeric(precision=12, scale=4), nullable=False),
        sa.Column("rake", sa.Numeric(precision=12, scale=4), nullable=False),
        sa.Column("texte_origine", sa.Text(), nullable=False),
        sa.CheckConstraint("big_blind > 0", name=op.f("ck_hands_big_blind")),
        sa.ForeignKeyConstraint(
            ["session_id"], ["sessions.id"], name=op.f("fk_hands_session_id_sessions")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_hands")),
        sa.UniqueConstraint("site", "numero_main", name=op.f("uq_hands_site_numero_main")),
    )
    op.create_index(op.f("ix_hands_session_id"), "hands", ["session_id"], unique=False)
    op.create_index(
        op.f("ix_hands_site_table_name_date"), "hands", ["site", "table_name", "date"], unique=False
    )
    op.create_table(
        "hand_players",
        sa.Column("hand_id", sa.BigInteger(), nullable=False),
        sa.Column("player_id", sa.BigInteger(), nullable=False),
        sa.Column("seat", sa.SmallInteger(), nullable=False),
        sa.Column("position", sa.String(length=8), nullable=False),
        sa.Column("stack_bb", sa.Numeric(precision=12, scale=4), nullable=False),
        sa.Column("cartes", sa.String(length=5), nullable=True),
        sa.Column("est_heros", sa.Boolean(), nullable=False),
        sa.Column("gain_bb", sa.Numeric(precision=12, scale=4), nullable=False),
        sa.ForeignKeyConstraint(
            ["hand_id"],
            ["hands.id"],
            name=op.f("fk_hand_players_hand_id_hands"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["player_id"], ["players.id"], name=op.f("fk_hand_players_player_id_players")
        ),
        sa.PrimaryKeyConstraint("hand_id", "player_id", name=op.f("pk_hand_players")),
        sa.UniqueConstraint("hand_id", "seat", name=op.f("uq_hand_players_hand_id_seat")),
    )
    op.create_index(op.f("ix_hand_players_player_id"), "hand_players", ["player_id"], unique=False)
    op.create_table(
        "actions",
        sa.Column("hand_id", sa.BigInteger(), nullable=False),
        sa.Column("ordre", sa.SmallInteger(), nullable=False),
        sa.Column(
            "street",
            sa.Enum(
                "preflop",
                "flop",
                "turn",
                "river",
                name="street",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("player_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "type",
            sa.Enum(
                "ante",
                "small_blind",
                "big_blind",
                "extra_blind",
                "fold",
                "check",
                "call",
                "bet",
                "raise",
                name="type",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("montant_bb", sa.Numeric(precision=12, scale=4), nullable=False),
        sa.Column("mise_totale_bb", sa.Numeric(precision=12, scale=4), nullable=False),
        sa.Column("all_in", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["hand_id", "player_id"],
            ["hand_players.hand_id", "hand_players.player_id"],
            name=op.f("fk_actions_hand_id_player_id_hand_players"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["hand_id"], ["hands.id"], name=op.f("fk_actions_hand_id_hands"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("hand_id", "ordre", name=op.f("pk_actions")),
    )
    op.create_index(
        op.f("ix_actions_player_id_hand_id"), "actions", ["player_id", "hand_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_actions_player_id_hand_id"), table_name="actions")
    op.drop_table("actions")
    op.drop_index(op.f("ix_hand_players_player_id"), table_name="hand_players")
    op.drop_table("hand_players")
    op.drop_index(op.f("ix_hands_site_table_name_date"), table_name="hands")
    op.drop_index(op.f("ix_hands_session_id"), table_name="hands")
    op.drop_table("hands")
    op.drop_index(op.f("ix_sessions_site_table_name"), table_name="sessions")
    op.drop_table("sessions")
    op.drop_table("players")
    op.drop_index(op.f("ix_import_errors_fichier"), table_name="import_errors")
    op.drop_table("import_errors")
