"""Liste et détail des mains. L'API et le coach passent par ces fonctions."""

import enum
from dataclasses import dataclass, field
from datetime import datetime

from pydantic import BaseModel
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.db.models import Hand, HandPlayer
from app.parsers.model import ActionType, Street
from app.stats.counts import HandFilter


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
    pseudos = {player.player_id: player.player.pseudo for player in hand.players}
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
        actions=[
            HandAction(
                street=action.street,
                player_id=action.player_id,
                pseudo=pseudos[action.player_id],
                type=action.type,
                amount_bb=action.montant_bb,
                street_total_bb=action.mise_totale_bb,
                all_in=action.all_in,
            )
            for action in hand.actions
        ],
        raw_text=hand.texte_origine,
    )
