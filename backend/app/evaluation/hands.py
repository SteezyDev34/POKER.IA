"""Mains de test et passé des adversaires, lus dans des fichiers TOML puis ajoutés en base."""

import enum
import random
import tomllib
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any

import eval7
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.coach.review import Move
from app.db.models import Hand, Player
from app.imports.service import save_hands
from app.imports.sessions import regroup_sessions
from app.parsers.checks import check_hand
from app.parsers.model import ActionType, ParsedAction, ParsedHand, ParsedPlayer, Street
from app.stats.counts import store_stats

FOLDER = Path(__file__).parent
SITE = "winamax"
SMALL_BLIND, BIG_BLIND = Decimal("0.01"), Decimal("0.02")
STACK = Decimal(100)
SESSION_GAP = timedelta(minutes=30)

# Six joueurs, dans l'ordre des sièges : le bouton est toujours au siège 4.
SEATS = ["UTG", "HJ", "CO", "BTN", "SB", "BB"]
HERO = "Heros"
# Adversaires sans aucun passé. Leurs pseudos, comme ceux de history.toml, sont inventés.
STRANGERS = dict(
    zip(SEATS, ["Bruyere", "Fougere", "Genet", "Lichen", "Mousse", "Roseau"], strict=True)
)
# Joueurs des mains passées, autres que celui dont on fabrique le profil.
PARTNERS = dict(
    zip(SEATS, ["Ardoise", "Basalte", "", "Calcaire", "Dolmen", "Estuaire"], strict=True)
)
SUBJECT = "CO"

HISTORY_START = datetime(2026, 1, 5, 18, tzinfo=UTC)
CASE_DATE = datetime(2026, 2, 2, 20, tzinfo=UTC)
RUNOUT = ["Qs", "8d", "3c", "6h", "2s"]


class Basis(enum.StrEnum):
    """D'où vient la réponse attendue."""

    CERTAIN = "certain"
    COMPUTED = "calcul"
    OPINION = "avis"


class _Strict(BaseModel):
    # Une faute de frappe dans un fichier doit se voir, pas être ignorée.
    model_config = ConfigDict(extra="forbid", frozen=True)


class Expected(_Strict):
    decision: int = Field(ge=1)
    accept: list[Move] = Field(min_length=1)
    basis: Basis
    why: str
    # Range adverse contre laquelle les tests vérifient la réponse.
    against: str | None = None


class Case(_Strict):
    id: str = Field(pattern=r"^[a-z0-9-]+$")
    theme: str
    title: str
    hero: str
    cards: str
    villain: str | None = None
    villain_name: str | None = None
    board: str = ""
    stacks: dict[str, Decimal] = {}
    preflop: str
    flop: str = ""
    turn: str = ""
    river: str = ""
    shown: dict[str, str] = {}
    expected: list[Expected] = Field(min_length=1)

    @property
    def streets(self) -> list[str]:
        return [street for street in (self.preflop, self.flop, self.turn, self.river) if street]

    @property
    def villain_hands(self) -> int | None:
        """Mains connues de l'adversaire principal, ou None s'il n'y en a pas dans le coup."""
        if self.villain is None:
            return None
        if self.villain_name is None:
            return 0
        return sum(load_history().opponents[self.villain_name].hands.values())


class Opponent(_Strict):
    # Profil que l'application doit trouver à partir de ces mains.
    profile: str
    hands: dict[str, int]


class History(_Strict):
    scenarios: dict[str, list[str]]
    opponents: dict[str, Opponent]


@lru_cache
def load_history() -> History:
    return History.model_validate(_read("history.toml"))


@lru_cache
def load_cases() -> list[Case]:
    return [Case.model_validate(case) for case in _read("cases.toml")["cases"]]


def _read(name: str) -> dict[str, Any]:
    return tomllib.loads((FOLDER / name).read_text(encoding="utf-8"))


def add_history(db: Session) -> None:
    """Ajoute le passé des adversaires, et tous les joueurs des mains de test."""
    history = load_history()
    hands = []
    for rank, (pseudo, opponent) in enumerate(history.opponents.items(), start=1):
        played = [name for name, count in opponent.hands.items() for _ in range(count)]
        # Toujours le même mélange : deux évaluations partent des mêmes données.
        random.Random(pseudo).shuffle(played)
        for number, scenario in enumerate(played, start=1):
            streets = history.scenarios[scenario]
            hands.append(
                build_hand(
                    streets,
                    names=PARTNERS | {SUBJECT: pseudo},
                    number=f"{rank}-{number}",
                    table=f"Table {rank}",
                    played_at=HISTORY_START + timedelta(days=rank, minutes=number),
                    board=RUNOUT[: len(streets) + 1] if len(streets) > 1 else [],
                )
            )
    save_hands(db, hands)
    for table in sorted({hand.table_name for hand in hands}):
        regroup_sessions(db, SITE, table, SESSION_GAP)
    store_stats(db)
    # Créés d'avance : deux essais simultanés n'ont ainsi jamais à créer le même joueur.
    db.add_all(Player(site=SITE, pseudo=pseudo) for pseudo in (HERO, *STRANGERS.values()))
    db.flush()


def add_case(db: Session, case: Case, attempt: int = 1) -> int:
    """Ajoute une main de test et renvoie son identifiant."""
    # Le coach voit ce numéro et ce nom de table : ils ne doivent rien lui apprendre.
    number = f"9-{load_cases().index(case) + 1}-{attempt}"
    hand = build_case(case, number)
    save_hands(db, [hand])
    regroup_sessions(db, SITE, hand.table_name, SESSION_GAP)
    store_stats(db)
    return db.scalars(select(Hand.id).where(Hand.numero_main == number)).one()


def build_case(case: Case, number: str = "9-1-1") -> ParsedHand:
    names = STRANGERS | {case.hero: HERO}
    if case.villain and case.villain_name:
        names[case.villain] = case.villain_name
    return build_hand(
        case.streets,
        names=names,
        number=number,
        table="Table 9",
        played_at=CASE_DATE,
        board=case.board.split(),
        stacks=case.stacks,
        cards=case.shown | {case.hero: case.cards},
        hero=case.hero,
    )


def build_hand(
    streets: list[str],
    *,
    names: dict[str, str],
    number: str,
    table: str,
    played_at: datetime,
    board: list[str],
    stacks: dict[str, Decimal] | None = None,
    cards: dict[str, str] | None = None,
    hero: str | None = None,
) -> ParsedHand:
    """Transforme des actions abrégées en main complète, avec les contrôles d'un vrai import."""
    cards = cards or {}
    left = {seat: (stacks or {}).get(seat, STACK) for seat in SEATS}
    invested: defaultdict[str, Decimal] = defaultdict(Decimal)
    remaining = list(SEATS)
    actions = []

    def act(street: Street, seat: str, kind: ActionType, total: Decimal) -> None:
        added = total - bets[seat]
        if added < 0 or added > left[seat]:
            raise ValueError(f"{number} : montant impossible pour {seat} ({kind} {total})")
        bets[seat] = total
        left[seat] -= added
        invested[seat] += added
        all_in = added > 0 and not left[seat]
        actions.append(
            ParsedAction(
                street, names[seat], kind, added * BIG_BLIND, total * BIG_BLIND, all_in=all_in
            )
        )

    for street, text in zip(Street, streets, strict=False):
        bets: defaultdict[str, Decimal] = defaultdict(Decimal)
        if street is Street.PREFLOP:
            act(street, "SB", ActionType.SMALL_BLIND, SMALL_BLIND / BIG_BLIND)
            act(street, "BB", ActionType.BIG_BLIND, Decimal(1))
        for move in text.split(", "):
            seat, name, *amount = move.split()
            kind = ActionType(name)
            highest = max(bets.values(), default=Decimal(0))
            if kind in (ActionType.BET, ActionType.RAISE):
                total = Decimal(amount[0])
                if total <= highest or (kind is ActionType.BET) != (highest == 0):
                    raise ValueError(f"{number} : {move} impossible")
            elif kind is ActionType.CALL:
                total = min(highest, bets[seat] + left[seat])
            else:
                total = bets[seat]
                if kind is ActionType.CHECK and total != highest:
                    raise ValueError(f"{number} : {move} impossible")
            act(street, seat, kind, total)
            if kind is ActionType.FOLD:
                remaining.remove(seat)

    pot = sum(invested.values()) * BIG_BLIND
    collected = _share(pot, remaining, cards, board)
    hand = ParsedHand(
        site=SITE,
        hand_number=number,
        played_at=played_at,
        format="cash",
        table_name=table,
        max_seats=len(SEATS),
        currency="EUR",
        small_blind=SMALL_BLIND,
        big_blind=BIG_BLIND,
        button_seat=SEATS.index("BTN") + 1,
        board=tuple(board),
        pot=pot,
        rake=Decimal(0),
        players=tuple(
            ParsedPlayer(
                pseudo=names[seat],
                seat=rank,
                position=seat,
                stack=(invested[seat] + left[seat]) * BIG_BLIND,
                cards=tuple(cards.get(seat, "").split()),
                is_hero=seat == hero,
                invested=invested[seat] * BIG_BLIND,
                collected=collected.get(seat, Decimal(0)),
            )
            for rank, seat in enumerate(SEATS, start=1)
        ),
        actions=tuple(actions),
        raw_text="",
    )
    check_hand(hand)
    return hand


def _share(
    pot: Decimal, remaining: list[str], cards: dict[str, str], board: list[str]
) -> dict[str, Decimal]:
    """Donne le pot au gagnant. Si des cartes manquent à l'abattage, au premier joueur restant."""
    winner = remaining[0]
    if len(remaining) > 1 and all(seat in cards for seat in remaining):
        table = [eval7.Card(card) for card in board]
        winner = max(
            remaining,
            key=lambda seat: eval7.evaluate([*map(eval7.Card, cards[seat].split()), *table]),
        )
    return {winner: pot}
