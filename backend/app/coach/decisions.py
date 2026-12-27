"""Décisions du héros qui méritent une analyse, avec ce qu'il voyait à ce moment-là."""

from decimal import Decimal

from pydantic import BaseModel

from app.equity.service import RANKS, parse_cards, pot_odds
from app.hands.queries import FORCED, HandDetail
from app.parsers.model import ActionType, Street

BOARD_CARDS = {Street.PREFLOP: 0, Street.FLOP: 3, Street.TURN: 4, Street.RIVER: 5}


class Opponent(BaseModel):
    player_id: int
    pseudo: str
    position: str
    stack_left_bb: float


class Decision(BaseModel):
    """Montants en big blinds, au moment où le héros doit parler."""

    number: int
    street: Street
    board: str
    hero_cards: str | None
    hero_position: str
    hero_stack_left_bb: float
    pot_before_bb: float
    to_call_bb: float
    # Dernier adversaire à avoir misé ou relancé sur cette street. None : personne.
    aggressor_id: int | None
    # Adversaires qui ne se sont pas couchés.
    opponents: list[Opponent]
    played: ActionType
    # Mise totale du héros sur la street après son action.
    played_total_bb: float
    all_in: bool


def required_equity(decision: Decision) -> float | None:
    """Equity nécessaire pour payer, en %, ou None si personne n'a misé."""
    if decision.aggressor_id is None or not decision.to_call_bb:
        return None
    pot, to_call = Decimal(str(decision.pot_before_bb)), Decimal(str(decision.to_call_bb))
    return round(pot_odds(pot, to_call).required_equity, 2)


def key_decisions(hand: HandDetail) -> list[Decision]:
    """Tous les choix du héros, sauf un fold préflop évident."""
    hero = next((player for player in hand.players if player.is_hero), None)
    if hero is None:
        return []

    left = {player.player_id: player.stack_bb for player in hand.players}
    active = dict.fromkeys(left)
    aggressors: dict[Street, int] = {}
    board = hand.board.split()
    found: list[Decision] = []
    first = True
    for action in hand.actions:
        if action.player_id == hero.player_id and action.type not in FORCED:
            obvious = first and action.type is ActionType.FOLD and is_weak(hero.cards)
            first = False
            if not obvious:
                found.append(
                    Decision(
                        number=len(found) + 1,
                        street=action.street,
                        board=" ".join(board[: BOARD_CARDS[action.street]]),
                        hero_cards=hero.cards,
                        hero_position=hero.position,
                        hero_stack_left_bb=left[hero.player_id],
                        pot_before_bb=action.pot_before_bb,
                        to_call_bb=action.to_call_bb or 0,
                        aggressor_id=aggressors.get(action.street),
                        opponents=[
                            Opponent(
                                player_id=player.player_id,
                                pseudo=player.pseudo,
                                position=player.position,
                                stack_left_bb=left[player.player_id],
                            )
                            for player in hand.players
                            if player.player_id in active and not player.is_hero
                        ],
                        played=action.type,
                        played_total_bb=action.street_total_bb,
                        all_in=action.all_in,
                    )
                )
        left[action.player_id] = round(left[action.player_id] - action.amount_bb, 4)
        if action.type is ActionType.FOLD:
            active.pop(action.player_id, None)
        elif action.type in (ActionType.BET, ActionType.RAISE):
            aggressors[action.street] = action.player_id
    return found


def is_weak(cards: str | None) -> bool:
    """Main dont le fold préflop, dès la première décision, ne se discute pas.

    Volontairement prudent : ni paire, ni as, ni deux cartes au moins égales au 10, ni cartes
    assorties séparées d'un rang au plus.
    """
    if not cards:
        return False
    (high, suit), (low, other_suit) = sorted(
        ((RANKS.index(card[0]), card[1]) for card in parse_cards(cards)), reverse=True
    )
    ten, ace = RANKS.index("T"), RANKS.index("A")
    suited_and_close = suit == other_suit and high - low <= 2
    return not (high == low or high == ace or low >= ten or suited_and_close)
