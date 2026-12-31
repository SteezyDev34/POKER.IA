"""Tables des mains, communes à toutes les salles.

Les montants sont en big blinds (bb), sauf `small_blind` et `big_blind`, dans la devise de la main.
Les cartes sont séparées par des espaces : « Td 9c Jh ». Les dates sont en UTC.
"""

import enum
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.parsers.model import ActionType, Street

BB = Numeric(12, 4)
MONEY = Numeric(12, 2)
SITE = String(32)


def fixed_values(values: type[enum.StrEnum], name: str) -> Enum:
    """Colonne texte limitée aux valeurs de l'énumération par une contrainte CHECK."""
    return Enum(
        values,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=16,
        values_callable=lambda members: [member.value for member in members],
    )


class Player(Base):
    __tablename__ = "players"
    __table_args__ = (UniqueConstraint("site", "pseudo"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    site: Mapped[str] = mapped_column(SITE)
    pseudo: Mapped[str] = mapped_column(Text)


class PlaySession(Base):
    """Période de jeu continue à une même table."""

    __tablename__ = "sessions"
    __table_args__ = (
        Index(None, "site", "table_name"),
        CheckConstraint("date_fin >= date_debut", name="dates"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    site: Mapped[str] = mapped_column(SITE)
    table_name: Mapped[str] = mapped_column(Text)
    date_debut: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    date_fin: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    stakes: Mapped[str] = mapped_column(String(32))


class Hand(Base):
    __tablename__ = "hands"
    __table_args__ = (
        # Un même fichier importé deux fois ne crée pas de doublon.
        UniqueConstraint("site", "numero_main"),
        Index(None, "site", "table_name", "date"),
        CheckConstraint("big_blind > 0", name="big_blind"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    site: Mapped[str] = mapped_column(SITE)
    numero_main: Mapped[str] = mapped_column(String(64))
    # Vide seulement entre l'ajout de la main et le regroupement en sessions.
    session_id: Mapped[int | None] = mapped_column(ForeignKey("sessions.id"), index=True)
    date: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    format: Mapped[str] = mapped_column(String(16))
    table_name: Mapped[str] = mapped_column(Text)
    nb_sieges: Mapped[int] = mapped_column(SmallInteger)
    stakes: Mapped[str] = mapped_column(String(32))
    devise: Mapped[str] = mapped_column(String(3))
    small_blind: Mapped[Decimal] = mapped_column(MONEY)
    big_blind: Mapped[Decimal] = mapped_column(MONEY)
    button_seat: Mapped[int] = mapped_column(SmallInteger)
    board: Mapped[str] = mapped_column(String(14))
    # Pot après rake, mise finale non suivie comprise si la salle l'y compte.
    pot_final: Mapped[Decimal] = mapped_column(BB)
    rake: Mapped[Decimal] = mapped_column(BB)
    texte_origine: Mapped[str] = mapped_column(Text)

    session: Mapped[PlaySession | None] = relationship()
    players: Mapped[list["HandPlayer"]] = relationship(
        back_populates="hand", cascade="all, delete-orphan", order_by="HandPlayer.seat"
    )
    actions: Mapped[list["Action"]] = relationship(
        cascade="all, delete-orphan", order_by="Action.ordre"
    )


class HandPlayer(Base):
    """Joueur qui a participé au coup. Un joueur assis mais absent du coup n'y figure pas."""

    __tablename__ = "hand_players"
    __table_args__ = (UniqueConstraint("hand_id", "seat"),)

    hand_id: Mapped[int] = mapped_column(
        ForeignKey("hands.id", ondelete="CASCADE"), primary_key=True
    )
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), primary_key=True, index=True)
    seat: Mapped[int] = mapped_column(SmallInteger)
    position: Mapped[str] = mapped_column(String(8))
    stack_bb: Mapped[Decimal] = mapped_column(BB)
    # Cartes vues : celles du héros et celles montrées à l'abattage.
    cartes: Mapped[str | None] = mapped_column(String(5))
    est_heros: Mapped[bool]
    # Gain ou perte sur la main, mises déduites.
    gain_bb: Mapped[Decimal] = mapped_column(BB)

    hand: Mapped[Hand] = relationship(back_populates="players")
    player: Mapped[Player] = relationship()


class Action(Base):
    __tablename__ = "actions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["hand_id", "player_id"],
            ["hand_players.hand_id", "hand_players.player_id"],
            ondelete="CASCADE",
        ),
        Index(None, "player_id", "hand_id"),
    )

    hand_id: Mapped[int] = mapped_column(
        ForeignKey("hands.id", ondelete="CASCADE"), primary_key=True
    )
    ordre: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    street: Mapped[Street] = mapped_column(fixed_values(Street, "street"))
    player_id: Mapped[int] = mapped_column(BigInteger)
    type: Mapped[ActionType] = mapped_column(fixed_values(ActionType, "type"))
    # Jetons ajoutés au pot par cette action.
    montant_bb: Mapped[Decimal] = mapped_column(BB)
    # Mise totale du joueur sur la street après l'action : le « to » d'une relance.
    mise_totale_bb: Mapped[Decimal] = mapped_column(BB)
    all_in: Mapped[bool]


class HandStats(Base):
    """Réussites (`made`) et occasions (`chances`) de chaque stat, par joueur et par main.

    Entièrement déduite des actions par `app.stats.counts`, qui peut la recalculer.
    """

    __tablename__ = "hand_stats"
    __table_args__ = (
        ForeignKeyConstraint(
            ["hand_id", "player_id"],
            ["hand_players.hand_id", "hand_players.player_id"],
            ondelete="CASCADE",
        ),
        Index(None, "player_id"),
    )

    hand_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    player_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    vpip_made: Mapped[int] = mapped_column(SmallInteger)
    vpip_chances: Mapped[int] = mapped_column(SmallInteger)
    pfr_made: Mapped[int] = mapped_column(SmallInteger)
    pfr_chances: Mapped[int] = mapped_column(SmallInteger)
    three_bet_made: Mapped[int] = mapped_column(SmallInteger)
    three_bet_chances: Mapped[int] = mapped_column(SmallInteger)
    fold_to_three_bet_made: Mapped[int] = mapped_column(SmallInteger)
    fold_to_three_bet_chances: Mapped[int] = mapped_column(SmallInteger)
    c_bet_made: Mapped[int] = mapped_column(SmallInteger)
    c_bet_chances: Mapped[int] = mapped_column(SmallInteger)
    fold_to_c_bet_made: Mapped[int] = mapped_column(SmallInteger)
    fold_to_c_bet_chances: Mapped[int] = mapped_column(SmallInteger)
    aggression_made: Mapped[int] = mapped_column(SmallInteger)
    aggression_chances: Mapped[int] = mapped_column(SmallInteger)
    wtsd_made: Mapped[int] = mapped_column(SmallInteger)
    wtsd_chances: Mapped[int] = mapped_column(SmallInteger)


class HandImportError(Base):
    """Journal des mains illisibles. Il est remplacé à chaque nouvelle lecture du fichier."""

    __tablename__ = "import_errors"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    site: Mapped[str] = mapped_column(SITE)
    fichier: Mapped[str] = mapped_column(Text, index=True)
    numero_main: Mapped[str | None] = mapped_column(String(64))
    raison: Mapped[str] = mapped_column(Text)
    texte_origine: Mapped[str] = mapped_column(Text)
    date_import: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class SimulationMode(enum.StrEnum):
    # Le vrai coup, repris à un moment choisi.
    REPLAY = "replay"
    # Une nouvelle donne avec les mêmes joueurs.
    DEAL = "deal"


class Simulation(Base):
    """Main jouée dans le simulateur. À part des vraies mains : elle n'entre dans aucune stat."""

    __tablename__ = "simulations"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    # Main importée d'où viennent les joueurs.
    hand_id: Mapped[int] = mapped_column(ForeignKey("hands.id", ondelete="CASCADE"), index=True)
    mode: Mapped[SimulationMode] = mapped_column(fixed_values(SimulationMode, "mode"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    button_seat: Mapped[int] = mapped_column(SmallInteger)
    # Joueurs avec leurs cartes, y compris celles que l'interface et le coach ne voient pas encore.
    players: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    # Nom de l'exercice d'où vient la donne.
    title: Mapped[str | None] = mapped_column(Text)
    # Boards préparés : nom et cinq cartes de chacun. Vide hors d'un exercice.
    boards: Mapped[list[dict[str, str]]] = mapped_column(JSONB, server_default=text("'[]'"))
    # Les cinq cartes, tirées dès le début : revenir en arrière ne change pas la suite.
    # Vide tant qu'aucun des boards préparés n'a été choisi.
    board: Mapped[str] = mapped_column(String(14))
    actions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    # Nombre d'actions posées au départ, qu'on ne peut pas annuler.
    start: Mapped[int] = mapped_column(SmallInteger)


class Exercise(Base):
    """Donne préparée à l'avance dans le simulateur, à lancer autant de fois que voulu."""

    __tablename__ = "exercises"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    # Main importée d'où viennent les joueurs.
    hand_id: Mapped[int] = mapped_column(ForeignKey("hands.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    button_seat: Mapped[int] = mapped_column(SmallInteger)
    # Cartes du héros. Ce qui manque est tiré au hasard à chaque lancement, comme pour les boards.
    cards: Mapped[str] = mapped_column(String(5))
    # Nom et cartes de chaque board ; une carte vide est à tirer.
    boards: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)


class CoachProvider(enum.StrEnum):
    """Ce qui paie les réponses du coach."""

    CLAUDE_CODE = "claude_code"
    API = "api"


class CoachSpeed(enum.StrEnum):
    """Temps que le coach prend pour répondre."""

    # Réflexion courte et réponse brève.
    FAST = "fast"
    DEEP = "deep"


class AppSettings(Base):
    """Réglages modifiables dans l'interface. Une seule ligne."""

    __tablename__ = "app_settings"
    __table_args__ = (CheckConstraint("id = 1", name="single_row"),)

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=False)
    # Dossier des historiques. Il peut changer à tout moment : ne jamais l'écrire dans le code.
    history_folder: Mapped[str | None] = mapped_column(Text)
    coach_provider: Mapped[CoachProvider] = mapped_column(
        fixed_values(CoachProvider, "coach_provider"), server_default=CoachProvider.CLAUDE_CODE
    )
    coach_speed: Mapped[CoachSpeed] = mapped_column(
        fixed_values(CoachSpeed, "coach_speed"), server_default=CoachSpeed.FAST
    )


class RunKind(enum.StrEnum):
    HAND = "hand"
    QUESTION = "question"
    SIMULATION = "simulation"


class RunStatus(enum.StrEnum):
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class StepKind(enum.StrEnum):
    MODEL = "model"
    TOOL = "tool"


class CoachRun(Base):
    """Une demande faite au coach : analyse d'une main, question ou conseil en simulation."""

    __tablename__ = "coach_runs"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    kind: Mapped[RunKind] = mapped_column(fixed_values(RunKind, "kind"))
    hand_id: Mapped[int | None] = mapped_column(
        ForeignKey("hands.id", ondelete="CASCADE"), index=True
    )
    # Pour un conseil donné dans le simulateur ; `hand_id` est alors la main d'origine.
    simulation_id: Mapped[int | None] = mapped_column(
        ForeignKey("simulations.id", ondelete="CASCADE"), index=True
    )
    question: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str] = mapped_column(String(64))
    # Change avec les consignes, les outils ou le format de réponse.
    prompt_version: Mapped[str] = mapped_column(String(32))
    status: Mapped[RunStatus] = mapped_column(fixed_values(RunStatus, "status"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None]
    # Réponse finale, ou raison de l'échec.
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)

    steps: Mapped[list["CoachStep"]] = relationship(
        cascade="all, delete-orphan", order_by="CoachStep.ordre"
    )


class CoachStep(Base):
    """Journal d'une demande : chaque appel au modèle et à un outil, dans l'ordre."""

    __tablename__ = "coach_steps"

    run_id: Mapped[int] = mapped_column(
        ForeignKey("coach_runs.id", ondelete="CASCADE"), primary_key=True
    )
    ordre: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    kind: Mapped[StepKind] = mapped_column(fixed_values(StepKind, "kind"))
    # Nom du modèle ou de l'outil.
    name: Mapped[str] = mapped_column(Text)
    # Paramètres de l'outil.
    arguments: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # Résultat de l'outil, texte du modèle ou message d'erreur.
    result: Mapped[str] = mapped_column(Text)
    is_error: Mapped[bool]
    duration_ms: Mapped[int]
    # Pour un appel au modèle. `input_tokens` ne compte pas ce qui est passé par le cache.
    input_tokens: Mapped[int | None]
    cache_write_tokens: Mapped[int | None]
    cache_read_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    # Vide si le prix du modèle n'est pas connu.
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
