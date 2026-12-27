"""Equity d'une main contre une range, et cote du pot."""

import enum
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from itertools import combinations

import eval7
from eval7.rangestring import RangeStringError

DEFAULT_TRIALS = 1_000_000
RANKS = "23456789TJQKA"
SUITS = "cdhs"

Combo = tuple[eval7.Card, eval7.Card]


class EquityError(ValueError):
    """Entrée invalide. Le message est destiné à l'utilisateur."""


class Method(enum.StrEnum):
    EXACT = "exact"
    SIMULATION = "simulation"


@dataclass(frozen=True)
class Equity:
    # Part du pot gagnée en moyenne, en % : un pot partagé compte pour moitié.
    equity: float
    method: Method
    # Mains adverses possibles, une fois retirées celles qui utilisent une carte déjà visible.
    villain_combos: int
    # Nombre de tirages, ou None si le calcul est exact.
    trials: int | None


@dataclass(frozen=True)
class PotOdds:
    # Cote « ratio contre 1 » : 3 veut dire 3 à gagner pour 1 à payer.
    ratio: float
    # Equity minimale, en %, pour qu'un suivi soit rentable.
    required_equity: float


def parse_cards(text: str) -> list[str]:
    """Lit des cartes, avec ou sans espaces : « AhKd » ou « Ah Kd »."""
    compact = "".join(text.split())
    cards = [compact[i : i + 2] for i in range(0, len(compact), 2)]
    cards = [card[:1].upper() + card[1:].lower() for card in cards]
    for card in cards:
        if len(card) != 2 or card[0] not in RANKS or card[1] not in SUITS:
            raise EquityError(f"Carte illisible : « {card} ». Exemple attendu : Ah, Td, 9c.")
    return cards


def parse_range(text: str) -> list[Combo]:
    """Lit une range, par exemple « QQ+, AKs, ATo-A8o », et renvoie ses mains sans doublon."""
    if not text.strip():
        raise EquityError("La range adverse est vide.")
    try:
        weighted = eval7.HandRange(text).hands
    except RangeStringError as error:
        raise EquityError(
            f"Range illisible : « {text} ». Exemple attendu : QQ+, AKs, ATo-A8o."
        ) from error
    if any(weight != 1 for _, weight in weighted):
        raise EquityError("Les ranges pondérées (« 50%(KK) ») ne sont pas gérées.")
    return list({frozenset(map(str, combo)): combo for combo, _ in weighted}.values())


def calc_equity(
    hero: str, villain_range: str, board: str = "", trials: int = DEFAULT_TRIALS
) -> Equity:
    """Chances de gagner de `hero` contre les mains de `villain_range`, toutes aussi probables.

    Dès le flop, toutes les suites possibles sont essayées : le résultat est exact. Préflop, il y
    en a trop : `trials` tirages au hasard donnent une valeur à environ 0,1 point près.
    """
    if trials < 1:
        raise EquityError("Le nombre de tirages doit être positif.")
    hero_cards, board_cards = parse_cards(hero), parse_cards(board)
    if len(hero_cards) != 2:
        raise EquityError(f"Il faut 2 cartes en main, pas {len(hero_cards)}.")
    if len(board_cards) not in (0, 3, 4, 5):
        raise EquityError(f"Un board a 0, 3, 4 ou 5 cartes, pas {len(board_cards)}.")
    visible = hero_cards + board_cards
    if duplicates := sorted({card for card in visible if visible.count(card) > 1}):
        raise EquityError(f"Carte en double : {', '.join(duplicates)}.")

    combos = [
        combo for combo in parse_range(villain_range) if not {str(c) for c in combo} & set(visible)
    ]
    if not combos:
        raise EquityError("Range adverse impossible : chaque main utilise une carte déjà visible.")

    hand = [eval7.Card(card) for card in hero_cards]
    table = [eval7.Card(card) for card in board_cards]
    if board_cards:
        share, method = _exact(hand, combos, table), Method.EXACT
    else:
        share, method = _simulate(hand, combos, trials), Method.SIMULATION
    return Equity(
        equity=share * 100,
        method=method,
        villain_combos=len(combos),
        trials=trials if method is Method.SIMULATION else None,
    )


def _exact(hand: list[eval7.Card], combos: Iterable[Combo], board: list[eval7.Card]) -> float:
    """Essaie toutes les fins de board.

    `eval7.py_hand_vs_range_exact` ne convient pas : il ne distribue pas les cartes manquantes et
    n'est donc juste qu'à la river.
    """
    evaluate = eval7.evaluate
    known = {card.mask for card in hand + board}
    deck = [card for card in eval7.Deck().cards if card.mask not in known]
    villains = [(list(combo), combo[0].mask | combo[1].mask) for combo in combos]

    # En demi-pots : 2 pour un coup gagné, 1 pour un partage.
    won = total = 0
    for missing in combinations(deck, 5 - len(board)):
        final = [*board, *missing]
        dealt = 0
        for card in missing:
            dealt |= card.mask
        own = evaluate(hand + final)
        for cards, mask in villains:
            if mask & dealt:
                continue
            other = evaluate(cards + final)
            won += 2 if own > other else own == other
            total += 2
    return won / total


def _simulate(hand: list[eval7.Card], combos: list[Combo], trials: int) -> float:
    villain = eval7.HandRange("")
    villain.hands = [(combo, 1.0) for combo in combos]
    return eval7.py_hand_vs_range_monte_carlo(hand, villain, [], trials)


def pot_odds(pot: Decimal, to_call: Decimal) -> PotOdds:
    """Cote du pot. `pot` comprend déjà la mise adverse ; toute unité convient, la même partout."""
    if to_call <= 0:
        raise EquityError("Le montant à payer doit être positif.")
    if pot < to_call:
        raise EquityError("Le pot doit comprendre la mise adverse : il est trop petit.")
    return PotOdds(
        ratio=float(pot / to_call), required_equity=float(100 * to_call / (pot + to_call))
    )
