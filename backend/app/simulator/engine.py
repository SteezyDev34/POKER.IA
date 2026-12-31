"""Règles du Hold'em no limit : à qui le tour, quelles actions sont permises, qui gagne quoi.

Montants en big blinds. Ni base de données ni hasard ici : la table se reconstruit à partir de la
liste des actions, ce qui permet de revenir en arrière.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal

from pydantic import BaseModel

from app.hands.queries import FORCED
from app.parsers.model import ActionType, Street

ZERO, BIG_BLIND = Decimal(0), Decimal(1)
# Précision des montants en base : assez fine pour qu'un centime tombe juste en big blinds.
PRECISION = Decimal("0.0001")
STREETS = list(Street)


class IllegalAction(ValueError):
    """Action impossible. Le message est destiné à l'utilisateur."""


@dataclass(frozen=True)
class Seat:
    player_id: int
    seat: int
    stack: Decimal


class Move(BaseModel):
    """Action enregistrée. `total` est la mise du joueur sur la street, une fois l'action faite."""

    street: Street
    player_id: int
    type: ActionType
    amount: Decimal = ZERO
    total: Decimal = ZERO
    all_in: bool = False


@dataclass(frozen=True)
class Choices:
    """Ce que peut faire le joueur dont c'est le tour."""

    can_check: bool
    # Montant à ajouter pour payer, limité à son stack.
    to_call: Decimal
    # `bet`, `raise`, ou None s'il ne peut pas miser. Les limites sont des mises totales.
    aggression: ActionType | None
    min_total: Decimal
    max_total: Decimal


class Table:
    """Une main en cours. `play` avance d'une action."""

    def __init__(self, seats: Iterable[Seat], button_seat: int) -> None:
        # Du premier siège après le bouton jusqu'au bouton : l'ordre de parole après le flop.
        ordered = sorted(seats, key=lambda seat: (seat.seat <= button_seat, seat.seat))
        self.order = [seat.player_id for seat in ordered]
        self.left = {seat.player_id: seat.stack for seat in ordered}
        self.invested = dict.fromkeys(self.order, ZERO)
        self.folded: set[int] = set()
        self.street = Street.PREFLOP
        self.bets = dict.fromkeys(self.order, ZERO)
        # Préflop, il faut payer 1 bb même si la grosse blinde est à tapis pour moins.
        self.highest = BIG_BLIND
        self.min_raise = BIG_BLIND
        # Plus haute mise quand chaque joueur a parlé pour la dernière fois sur la street.
        self.seen: dict[int, Decimal] = {}
        self.moves: list[Move] = []
        self.to_act: int | None = None
        self.finished = False

    @property
    def pot(self) -> Decimal:
        return sum(self.invested.values(), ZERO)

    @property
    def alive(self) -> list[int]:
        return [player for player in self.order if player not in self.folded]

    @property
    def showdown(self) -> bool:
        return self.finished and len(self.alive) > 1

    def post(self, moves: Iterable[Move]) -> None:
        """Pose les antes et les blindes, puis donne la parole."""
        big_blind = None
        for move in moves:
            self._record(move)
            self.highest = max(self.highest, move.total)
            if move.type is ActionType.BIG_BLIND:
                big_blind = move.player_id
        if big_blind is None:
            raise IllegalAction("Cette main n'a pas de grosse blinde.")
        self._advance(after=big_blind)

    def replay(self, move: Move) -> None:
        """Refait une action de la vraie main, au montant enregistré."""
        if move.type in FORCED or move.player_id != self.to_act or move.street != self.street:
            raise IllegalAction("L'ordre des actions de cette main est inhabituel.")
        self._apply(move)

    def choices(self) -> Choices:
        player = self.to_act
        if player is None:
            raise IllegalAction("La main est terminée.")
        owed = max(self.highest - self.bets[player], ZERO)
        others = any(self.left[other] > 0 for other in self.alive if other != player)
        # Un tapis trop petit pour être une vraie relance ne redonne pas le droit de relancer.
        reopened = player not in self.seen or self.highest - self.seen[player] >= self.min_raise
        can_raise = others and reopened and self.left[player] > owed
        maximum = self.bets[player] + self.left[player]
        return Choices(
            can_check=owed == 0,
            to_call=min(owed, self.left[player]),
            aggression=None
            if not can_raise
            else ActionType.RAISE
            if self.highest > 0
            else ActionType.BET,
            min_total=min(self.highest + self.min_raise, maximum),
            max_total=maximum,
        )

    def play(self, kind: ActionType, total: Decimal | None = None) -> Move:
        """Valide une action et la joue. `total` : mise totale, pour miser ou relancer."""
        choices = self.choices()
        player = self.to_act
        assert player is not None
        amount = ZERO
        match kind:
            case ActionType.FOLD:
                if choices.can_check:
                    raise IllegalAction("Rien à payer : checke au lieu de te coucher.")
            case ActionType.CHECK:
                if not choices.can_check:
                    raise IllegalAction("Impossible de checker : il y a une mise à payer.")
            case ActionType.CALL:
                if choices.can_check:
                    raise IllegalAction("Il n'y a rien à payer.")
                amount = choices.to_call
            case ActionType.BET | ActionType.RAISE:
                if choices.aggression is not kind:
                    raise IllegalAction("Mise ou relance impossible à ce moment.")
                if total is None:
                    raise IllegalAction("Indique le montant de la mise.")
                # Le tapis peut avoir plus de décimales : il est accepté tel quel.
                if total != choices.max_total:
                    total = total.quantize(PRECISION)
                if not choices.min_total <= total <= choices.max_total:
                    raise IllegalAction(
                        f"La mise totale doit être entre {choices.min_total.normalize():f} et "
                        f"{choices.max_total.normalize():f} bb."
                    )
                amount = total - self.bets[player]
            case _:
                raise IllegalAction("Cette action n'est pas un choix.")
        move = Move(
            street=self.street,
            player_id=player,
            type=kind,
            amount=amount,
            total=self.bets[player] + amount,
            all_in=amount > 0 and amount == self.left[player],
        )
        self._apply(move)
        return move

    def _record(self, move: Move) -> None:
        if not ZERO <= move.amount <= self.left[move.player_id]:
            raise IllegalAction("Les montants de cette main sont incohérents.")
        self.moves.append(move)
        self.left[move.player_id] -= move.amount
        self.invested[move.player_id] += move.amount
        self.bets[move.player_id] = move.total

    def _apply(self, move: Move) -> None:
        self._record(move)
        if move.type is ActionType.FOLD:
            self.folded.add(move.player_id)
        elif move.total > self.highest:
            self.min_raise = max(self.min_raise, move.total - self.highest)
            self.highest = move.total
        self.seen[move.player_id] = self.highest
        self._advance(after=move.player_id)

    def _advance(self, after: int) -> None:
        """Donne la parole au joueur suivant, passe à la street suivante ou finit la main."""
        self.to_act = None
        if len(self.alive) == 1:
            self.finished = True
            return
        start = self.order.index(after) + 1
        following = self.order[start:] + self.order[:start]
        while True:
            able = [
                player for player in following if player in self.alive and self.left[player] > 0
            ]
            for player in able:
                owes = self.bets[player] < self.highest
                if owes or (player not in self.seen and len(able) > 1):
                    self.to_act = player
                    return
            if self.street is Street.RIVER:
                self.finished = True
                return
            self.street = STREETS[STREETS.index(self.street) + 1]
            self.bets = dict.fromkeys(self.order, ZERO)
            self.highest, self.min_raise, self.seen = ZERO, BIG_BLIND, {}
            following = self.order


def settle(table: Table, strengths: Mapping[int, int]) -> dict[int, Decimal]:
    """Gain ou perte de chaque joueur, pots annexes compris et sans rake.

    `strengths` donne la force de chaque main à l'abattage. Une mise que personne n'a suivie
    revient à son auteur : il est seul à disputer ce pot-là.
    """
    collected = dict.fromkeys(table.order, ZERO)
    alive = table.alive
    paid = ZERO
    levels = sorted({table.invested[player] for player in alive})
    for rank, level in enumerate(levels):
        # Le dernier pot prend aussi ce qu'un joueur couché aurait mis de plus.
        top = max(table.invested.values()) if rank == len(levels) - 1 else level
        pot = sum(
            (min(amount, top) - min(amount, paid) for amount in table.invested.values()), ZERO
        )
        contenders = [player for player in alive if table.invested[player] >= level]
        if len(contenders) > 1:
            best = max(strengths[player] for player in contenders)
            contenders = [player for player in contenders if strengths[player] == best]
        share = (pot / len(contenders)).quantize(Decimal("0.0001"), ROUND_DOWN)
        for player in contenders:
            collected[player] += share
        # Le reste indivisible va au premier à parler, comme sur une vraie table.
        collected[contenders[0]] += pot - share * len(contenders)
        paid = top
    return {player: collected[player] - table.invested[player] for player in table.order}
