"""Liste et détail des mains. L'API et le coach passent par ces fonctions."""

import enum
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.db.models import Hand, HandPlayer
from app.parsers.model import ActionType, Street
from app.stats.counts import HandFilter, HandMoment


class Result(enum.StrEnum):
    """Résultat du héros."""

    WON = "won"
    LOST = "lost"
    EVEN = "even"


@dataclass(frozen=True)
class HandSearch:
    """Critères de la liste. `position` et `result` sont ceux du héros."""

    hands: HandFilter = field(default_factory=HandFilter)
    position: str | None = None
    result: Result | None = None


class HandSummary(BaseModel):
    """Montants en big blinds. Position, cartes et résultat du héros, vides s'il n'a pas joué."""

    id: int
    date: datetime
    session_id: int | None
    table_name: str
    stakes: str
    position: str | None
    cards: str | None
    board: str
    pot_bb: float
    result_bb: float | None


class HandPage(BaseModel):
    total: int
    page: int
    page_size: int
    hands: list[HandSummary]


class HandPlayerDetail(BaseModel):
    player_id: int
    pseudo: str
    seat: int
    position: str
    stack_bb: float
    # Vides si elles n'ont pas été montrées.
    cards: str | None
    is_hero: bool
    result_bb: float


class HandAction(BaseModel):
    street: Street
    player_id: int
    pseudo: str
    type: ActionType
    # Jetons ajoutés au pot par l'action, puis mise totale du joueur sur la street.
    amount_bb: float
    street_total_bb: float
    all_in: bool
    # Juste avant l'action. À payer : vide pour une blinde ou un ante, qui ne sont pas un choix.
    pot_before_bb: float
    to_call_bb: float | None


class HandDetail(BaseModel):
    """Montants en big blinds, sauf les blindes, dans la devise de la main."""

    id: int
    site: str
    hand_number: str
    date: datetime
    session_id: int | None
    format: str
    table_name: str
    max_seats: int
    stakes: str
    currency: str
    small_blind: float
    big_blind: float
    button_seat: int
    board: str
    # Pot après rake.
    pot_bb: float
    rake_bb: float
    players: list[HandPlayerDetail]
    actions: list[HandAction]
    raw_text: str


def list_hands(
    db: Session, search: HandSearch | None = None, page: int = 1, page_size: int = 50
) -> HandPage:
    """Une page de mains, de la plus récente à la plus ancienne."""
    search = search or HandSearch()
    query = (
        select(Hand, HandPlayer)
        .outerjoin(HandPlayer, and_(HandPlayer.hand_id == Hand.id, HandPlayer.est_heros))
        .where(*search.hands.conditions())
    )
    if search.position is not None:
        query = query.where(HandPlayer.position == search.position)
    if search.result is Result.WON:
        query = query.where(HandPlayer.gain_bb > 0)
    elif search.result is Result.LOST:
        query = query.where(HandPlayer.gain_bb < 0)
    elif search.result is Result.EVEN:
        query = query.where(HandPlayer.gain_bb == 0)

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.execute(
        query.order_by(Hand.date.desc(), Hand.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    )
    return HandPage(
        total=total,
        page=page,
        page_size=page_size,
        hands=[
            HandSummary(
                id=hand.id,
                date=hand.date,
                session_id=hand.session_id,
                table_name=hand.table_name,
                stakes=hand.stakes,
                position=hero.position if hero else None,
                cards=hero.cartes if hero else None,
                board=hand.board,
                pot_bb=hand.pot_final,
                result_bb=hero.gain_bb if hero else None,
            )
            for hand, hero in rows
        ],
    )


FORCED = (ActionType.ANTE, ActionType.SMALL_BLIND, ActionType.BIG_BLIND, ActionType.EXTRA_BLIND)


def describe_actions(hand: Hand) -> list[HandAction]:
    """Actions de la main, avec le pot et le montant à payer au moment de chacune.

    Si le joueur n'a pas assez de jetons pour tout payer, les deux montants se limitent à ce qu'il
    peut payer et gagner : la cote du pot reste ainsi juste.
    """
    seats = {player.player_id: player for player in hand.players}
    invested = dict.fromkeys(seats, Decimal(0))
    bets: dict[tuple[Street, int], Decimal] = {}
    # Préflop, il faut payer au moins 1 bb, même si la grosse blinde est à tapis pour moins.
    highest = {street: Decimal(street is Street.PREFLOP) for street in Street}

    described = []
    for action in hand.actions:
        player_id, street = action.player_id, action.street
        pot = sum(invested.values(), Decimal(0))
        to_call = None
        if action.type not in FORCED:
            owed = max(highest[street] - bets.get((street, player_id), Decimal(0)), Decimal(0))
            to_call = min(owed, seats[player_id].stack_bb - invested[player_id])
            if to_call < owed:
                reachable = invested[player_id] + to_call
                pot = sum((min(amount, reachable) for amount in invested.values()), Decimal(0))
        described.append(
            HandAction(
                street=street,
                player_id=player_id,
                pseudo=seats[player_id].player.pseudo,
                type=action.type,
                amount_bb=action.montant_bb,
                street_total_bb=action.mise_totale_bb,
                all_in=action.all_in,
                pot_before_bb=pot,
                to_call_bb=to_call,
            )
        )
        invested[player_id] += action.montant_bb
        bets[street, player_id] = action.mise_totale_bb
        highest[street] = max(highest[street], action.mise_totale_bb)
    return described


class SessionHand(BaseModel):
    """Une main vue du côté d'un joueur. Montants en big blinds."""

    hand_id: int
    date: datetime
    players: int
    position: str
    stack_bb: float
    # Vides si elles n'ont pas été montrées.
    cards: str | None
    board: str
    # Choix du joueur, sans les blindes ni les antes.
    decisions: list[HandAction]
    invested_bb: float
    result_bb: float


def list_player_hands(
    db: Session, player_id: int, hands: HandFilter, limit: int
) -> tuple[int, list[SessionHand]]:
    """Nombre total de mains du joueur, puis les `limit` dernières, de la plus récente."""
    query = (
        select(Hand)
        .join(HandPlayer, HandPlayer.hand_id == Hand.id)
        .where(HandPlayer.player_id == player_id, *hands.conditions())
    )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Hand.date.desc(), Hand.id.desc())
        .limit(limit)
        .options(selectinload(Hand.players).options(joinedload(HandPlayer.player)))
        .options(selectinload(Hand.actions))
    )
    found = []
    for hand in rows:
        seat = next(player for player in hand.players if player.player_id == player_id)
        own = [action for action in describe_actions(hand) if action.player_id == player_id]
        found.append(
            SessionHand(
                hand_id=hand.id,
                date=hand.date,
                players=len(hand.players),
                position=seat.position,
                stack_bb=seat.stack_bb,
                cards=seat.cartes,
                board=hand.board,
                decisions=[action for action in own if action.type not in FORCED],
                invested_bb=sum(action.amount_bb for action in own),
                result_bb=seat.gain_bb,
            )
        )
    return total, found


def hand_moment(db: Session, hand_id: int) -> HandMoment | None:
    """Place de la main dans le temps, ou None si elle n'existe pas."""
    date = db.scalar(select(Hand.date).where(Hand.id == hand_id))
    return None if date is None else HandMoment(date, hand_id)


def get_hand(db: Session, hand_id: int) -> HandDetail | None:
    """Une main complète, ou None si elle n'existe pas."""
    hand = db.scalar(
        select(Hand)
        .where(Hand.id == hand_id)
        .options(selectinload(Hand.players).options(joinedload(HandPlayer.player)))
        .options(selectinload(Hand.actions))
    )
    if hand is None:
        return None
    return HandDetail(
        id=hand.id,
        site=hand.site,
        hand_number=hand.numero_main,
        date=hand.date,
        session_id=hand.session_id,
        format=hand.format,
        table_name=hand.table_name,
        max_seats=hand.nb_sieges,
        stakes=hand.stakes,
        currency=hand.devise,
        small_blind=hand.small_blind,
        big_blind=hand.big_blind,
        button_seat=hand.button_seat,
        board=hand.board,
        pot_bb=hand.pot_final,
        rake_bb=hand.rake,
        players=[
            HandPlayerDetail(
                player_id=player.player_id,
                pseudo=player.player.pseudo,
                seat=player.seat,
                position=player.position,
                stack_bb=player.stack_bb,
                cards=player.cartes,
                is_hero=player.est_heros,
                result_bb=player.gain_bb,
            )
            for player in hand.players
        ],
        actions=describe_actions(hand),
        raw_text=hand.texte_origine,
    )
