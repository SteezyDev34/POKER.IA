"""Main lue, sous une forme commune à toutes les salles. Montants dans la devise de la main."""

import enum
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


class Street(enum.StrEnum):
    PREFLOP = "preflop"
    FLOP = "flop"
    TURN = "turn"
    RIVER = "river"


class ActionType(enum.StrEnum):
    ANTE = "ante"
    SMALL_BLIND = "small_blind"
    BIG_BLIND = "big_blind"
    # Blinde payée hors position par un joueur qui arrive : ni SB ni BB, et pas volontaire.
    EXTRA_BLIND = "extra_blind"
    FOLD = "fold"
    CHECK = "check"
    CALL = "call"
    BET = "bet"
    RAISE = "raise"


@dataclass(frozen=True)
class ParsedAction:
    street: Street
    pseudo: str
    type: ActionType
    # Jetons ajoutés au pot par cette action.
    amount: Decimal = Decimal(0)
    # Mise totale du joueur sur la street après l'action.
    street_total: Decimal = Decimal(0)
    all_in: bool = False


@dataclass(frozen=True)
class ParsedPlayer:
    pseudo: str
    seat: int
    position: str
    stack: Decimal
    cards: tuple[str, ...]
    is_hero: bool
    invested: Decimal
    collected: Decimal

    @property
    def net(self) -> Decimal:
        return self.collected - self.invested


@dataclass(frozen=True)
class ParsedHand:
    site: str
    hand_number: str
    played_at: datetime
    format: str
    table_name: str
    max_seats: int
    currency: str
    small_blind: Decimal
    big_blind: Decimal
    button_seat: int
    board: tuple[str, ...]
    # Pot après rake.
    pot: Decimal
    rake: Decimal
    # Seulement les joueurs qui ont participé au coup.
    players: tuple[ParsedPlayer, ...]
    actions: tuple[ParsedAction, ...]
    raw_text: str
    # Identifiant de la table et rang de la main à cette table, pour repérer les trous.
    table_id: str | None = None
    table_hand_number: int | None = None

    @property
    def stakes(self) -> str:
        return f"{self.small_blind}/{self.big_blind} {self.currency}"
