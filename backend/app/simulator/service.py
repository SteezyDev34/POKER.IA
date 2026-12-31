"""Simulations enregistrées : création depuis une main, actions validées à la main, état affiché."""

import random
from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any, NamedTuple

import eval7
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Hand, HandPlayer, Simulation, SimulationMode
from app.equity.service import RANKS, SUITS, EquityError, parse_cards, pot_odds
from app.hands.queries import FORCED, HandAction, HandPlayerDetail, get_hand
from app.parsers.base import HandError
from app.parsers.model import ActionType, Street
from app.parsers.positions import assign_positions
from app.simulator.engine import PRECISION, IllegalAction, Move, Seat, Table, settle

# Flop, turn et river dans l'ordre. None : carte à tirer au hasard.
Board = Sequence[str | None]


class PreparedBoard(NamedTuple):
    label: str
    cards: Board


BOARD_CARDS = {Street.PREFLOP: 0, Street.FLOP: 3, Street.TURN: 4, Street.RIVER: 5}
RAISE_SIZES = (("×2,5", Decimal("2.5")), ("×3", Decimal(3)), ("×4", Decimal(4)))
BET_SIZES = (
    ("1/3 pot", Decimal(1) / 3),
    ("1/2 pot", Decimal("0.5")),
    ("3/4 pot", Decimal("0.75")),
    ("Pot", Decimal(1)),
)


class SimulatedPlayer(HandPlayerDetail):
    # Cartes de la vraie main. Sinon, elles ont été tirées au hasard.
    real_cards: bool


class SeatState(BaseModel):
    player_id: int
    stack_bb: float
    # Mise devant le joueur, sur la street en cours.
    bet_bb: float
    folded: bool


class Size(BaseModel):
    label: str
    total_bb: float


class Turn(BaseModel):
    """Le joueur qui doit parler, et tout ce que les règles lui permettent."""

    player_id: int
    is_hero: bool
    can_check: bool
    to_call_bb: float
    # Equity minimale pour payer, en %. Vide s'il n'y a rien à payer.
    required_equity: float | None
    # `bet`, `raise`, ou vide s'il ne peut pas miser. Montants : mise totale sur la street.
    aggression: ActionType | None
    min_total_bb: float
    max_total_bb: float
    sizes: list[Size]


class SimulationDetail(BaseModel):
    """Montants en big blinds. Les cartes adverses n'apparaissent qu'à l'abattage."""

    id: int
    hand_id: int
    session_id: int | None
    mode: SimulationMode
    created_at: datetime
    table_name: str
    stakes: str
    # Pour afficher les montants dans la devise de la main.
    big_blind: float
    currency: str
    max_seats: int
    button_seat: int
    players: list[SimulatedPlayer]
    actions: list[HandAction]
    # Nombre d'actions posées au départ, qu'on ne peut pas annuler.
    start: int
    street: Street
    # Cartes communes visibles.
    board: str
    # Exercice : son nom, les noms des boards préparés et le rang de celui qui se joue.
    title: str | None
    boards: list[str]
    board_index: int | None
    # Le flop arrive : il faut choisir un des boards préparés.
    needs_board: bool
    pot_bb: float
    seats: list[SeatState]
    turn: Turn | None
    finished: bool
    showdown: bool


class SimulationSummary(BaseModel):
    id: int
    hand_id: int
    mode: SimulationMode
    created_at: datetime
    table_name: str
    stakes: str
    position: str
    cards: str
    board: str
    finished: bool
    # Nom de l'exercice d'où vient la donne.
    title: str | None


def create_simulation(
    db: Session,
    hand_id: int,
    mode: SimulationMode,
    played: int = 0,
    cards: str | None = None,
    button_seat: int | None = None,
    board: Board | None = None,
) -> Simulation | None:
    """Part d'une main importée. `played` : nombre d'actions du vrai coup à garder.

    `cards`, `button_seat` et `board` : cartes du héros, siège du bouton et cartes communes, pour
    une nouvelle donne. Ce qui manque est tiré au hasard.

    None : la main n'existe pas.
    """
    hand = get_hand(db, hand_id)
    if hand is None:
        return None
    if not any(player.is_hero for player in hand.players):
        raise IllegalAction("Tu ne joues pas dans cette main : choisis-en une autre.")
    if len(hand.players) < 2:
        raise IllegalAction("Il faut au moins deux joueurs.")
    # Lu en base plutôt que dans le détail, qui arrondit les montants à des flottants.
    row = db.get_one(Hand, hand_id)

    if mode is SimulationMode.DEAL:
        if button_seat is None:
            occupied = sorted(player.seat for player in row.players)
            # Siège du bouton vide : le dernier joueur avant les blindes en joue le rôle.
            before = [seat for seat in occupied if seat <= row.button_seat]
            button_seat = before[-1] if before else occupied[-1]
        held, slots = check_cards(cards, board)
        return deal(db, row, button_seat, held, [PreparedBoard("", slots)])
    if not (cards is None and button_seat is None and board is None):
        raise IllegalAction("Pour choisir les cartes ou le bouton, lance une nouvelle donne.")

    moves = [
        Move(
            street=action.street,
            player_id=action.player_id,
            type=action.type,
            amount=action.montant_bb,
            total=action.mise_totale_bb,
            all_in=action.all_in,
        )
        for action in row.actions
    ]
    forced = sum(move.type in FORCED for move in moves)
    kept = moves[: max(played, forced)]
    known = {player.player_id: player.cartes for player in row.players if player.cartes}
    simulation = _add(
        db,
        row,
        mode,
        row.button_seat,
        _positions(row),
        kept,
        known,
        [PreparedBoard("", row.board.split())],
    )
    if _table(simulation).to_act is None:
        raise IllegalAction("Le coup est déjà fini à ce moment : reviens plus tôt dans la main.")
    db.commit()
    return simulation


def next_deal(
    db: Session,
    simulation: Simulation,
    cards: str | None = None,
    button_seat: int | None = None,
    board: Board | None = None,
) -> Simulation:
    """Nouvelle donne avec les mêmes joueurs et leurs stacks de départ.

    Le bouton avance d'un joueur, sauf si `button_seat` dit où le mettre.
    """
    if button_seat is None:
        occupied = sorted(player["seat"] for player in simulation.players)
        after = [seat for seat in occupied if seat > simulation.button_seat]
        button_seat = after[0] if after else occupied[0]
    held, slots = check_cards(cards, board)
    hand = db.get_one(Hand, simulation.hand_id)
    return deal(db, hand, button_seat, held, [PreparedBoard("", slots)])


def _chosen(cards: str) -> list[str]:
    try:
        chosen = parse_cards(cards)
    except EquityError as error:
        raise IllegalAction(str(error)) from error
    return list(chosen)


def check_cards(cards: str | None, board: Board | None) -> tuple[list[str], list[str | None]]:
    """Vérifie les cartes choisies et rend celles du héros, puis celles du board.

    Le board se choisit avant la donne seulement : saisi au fil du coup, il ferait du simulateur
    une aide en temps réel.
    """
    held = [] if cards is None else _chosen(cards)
    common = [None if card is None else _chosen(card) for card in board or []]
    if (cards is not None and not 1 <= len(held) <= 2) or len(common) > 5:
        raise IllegalAction("Choisis au plus deux cartes pour toi et cinq pour le board.")
    if any(card is not None and len(card) != 1 for card in common):
        raise IllegalAction("Il faut une seule carte par case du board.")
    slots = [card and card[0] for card in common]
    picked = [*held, *(card for card in slots if card)]
    if len(set(picked)) != len(picked):
        raise IllegalAction("La même carte est choisie deux fois.")
    return held, slots


def deal(
    db: Session,
    hand: Hand,
    button: int,
    held: list[str],
    boards: Sequence[PreparedBoard],
    title: str | None = None,
) -> Simulation:
    """Distribue une nouvelle donne. Avec plusieurs boards, il faudra en choisir un au flop."""
    hero = next(player.player_id for player in hand.players if player.est_heros)
    known = {hero: " ".join(held)} if held else {}
    seats = {player.seat: player for player in hand.players}
    if button not in seats:
        raise IllegalAction("Le bouton doit être un joueur de la table.")
    occupied = sorted(seats, key=lambda seat: (seat <= button, seat))
    # En duel, le bouton paie la petite blinde.
    small, big = (button, occupied[0]) if len(occupied) == 2 else occupied[:2]
    antes = [action.montant_bb for action in hand.actions if action.type is ActionType.ANTE]
    posts = [(seat, ActionType.ANTE, max(antes)) for seat in occupied] if antes else []
    posts += [
        (small, ActionType.SMALL_BLIND, round(hand.small_blind / hand.big_blind, 4)),
        (big, ActionType.BIG_BLIND, Decimal(1)),
    ]
    left = {seat: player.stack_bb for seat, player in seats.items()}
    moves = []
    for seat, kind, wanted in posts:
        amount = min(wanted, left[seat])
        if amount <= 0:
            continue
        left[seat] -= amount
        moves.append(
            Move(
                street=Street.PREFLOP,
                player_id=seats[seat].player_id,
                type=kind,
                amount=amount,
                total=Decimal(0) if kind is ActionType.ANTE else amount,
                all_in=left[seat] == 0,
            )
        )
    try:
        by_seat = assign_positions(list(seats), button, small, big)
    except HandError as error:
        raise IllegalAction(f"Donne impossible : {error}.") from error
    positions = {seats[seat].player_id: position for seat, position in by_seat.items()}
    simulation = _add(db, hand, SimulationMode.DEAL, button, positions, moves, known, boards, title)
    db.commit()
    return simulation


def _positions(hand: Hand) -> dict[int, str]:
    return {player.player_id: player.position for player in hand.players}


def _add(
    db: Session,
    hand: Hand,
    mode: SimulationMode,
    button: int,
    positions: dict[int, str],
    moves: list[Move],
    known: dict[int, str],
    boards: Sequence[PreparedBoard],
    title: str | None = None,
) -> Simulation:
    """Tire les cartes inconnues et enregistre la simulation, sans la valider."""
    # Aucun joueur ne reçoit une carte d'un des boards.
    deck = _shuffled(
        {
            *(card for board in boards for card in board.cards if card),
            *(card for cards in known.values() for card in cards.split()),
        }
    )

    def described(player: HandPlayer) -> dict[str, Any]:
        cards = known.get(player.player_id, "").split()
        real = len(cards) == 2 and mode is SimulationMode.REPLAY
        while len(cards) < 2:
            cards.append(deck.pop())
        return {
            "player_id": player.player_id,
            "pseudo": player.player.pseudo,
            "seat": player.seat,
            "position": positions[player.player_id],
            "stack_bb": str(player.stack_bb),
            "cards": " ".join(cards),
            "is_hero": player.est_heros,
            "real_cards": real,
        }

    players = [described(player) for player in hand.players]
    complete = [{"label": board.label, "cards": _fill(board.cards, players)} for board in boards]
    simulation = Simulation(
        hand_id=hand.id,
        mode=mode,
        button_seat=button,
        players=players,
        title=title,
        boards=[] if title is None else complete,
        board=complete[0]["cards"] if len(complete) == 1 else "",
        actions=[move.model_dump(mode="json") for move in moves],
        start=len(moves),
    )
    db.add(simulation)
    db.flush()
    return simulation


def _shuffled(used: set[str]) -> list[str]:
    deck = [rank + suit for rank in RANKS for suit in SUITS if rank + suit not in used]
    random.SystemRandom().shuffle(deck)
    return deck


def _fill(board: Board, players: list[dict[str, Any]]) -> str:
    """Complète un board au hasard, sans les cartes des joueurs."""
    held = {card for player in players for card in player["cards"].split()}
    deck = _shuffled({*held, *(card for card in board if card)})
    return " ".join(card or deck.pop() for card in [*board, *[None] * (5 - len(board))])


def choose_board(db: Session, simulation: Simulation, index: int | None) -> Simulation:
    """Choisit un des boards préparés, par son rang, quand le flop arrive.

    Si le board est déjà connu, rejoue le coup avec un autre à partir du flop, dans une nouvelle
    simulation : les conseils déjà donnés ne valent pas pour lui. None : un board au hasard. Les
    cartes d'un nouveau board ne se saisissent pas ici, sinon l'outil servirait pendant une partie.
    """
    if index is not None and not 0 <= index < len(simulation.boards):
        raise IllegalAction("Ce board n'a pas été préparé.")
    if simulation.mode is not SimulationMode.DEAL:
        raise IllegalAction("Le board d'un vrai coup ne change pas.")
    table = _table(simulation)
    if table.street is Street.PREFLOP:
        raise IllegalAction("Le coup n'est pas allé jusqu'au flop.")
    if index is None:
        board = _fill([], simulation.players)
    else:
        board = simulation.boards[index]["cards"]
    if not simulation.board:
        simulation.board = board
        db.commit()
        return simulation
    again = Simulation(
        hand_id=simulation.hand_id,
        mode=simulation.mode,
        button_seat=simulation.button_seat,
        players=simulation.players,
        title=simulation.title,
        boards=simulation.boards,
        board=board,
        actions=[
            action for action in simulation.actions if action["street"] == Street.PREFLOP.value
        ],
        start=simulation.start,
    )
    db.add(again)
    db.commit()
    return again


def _needs_board(simulation: Simulation, table: Table) -> bool:
    return not simulation.board and table.street is not Street.PREFLOP


def find_simulation(db: Session, simulation_id: int, lock: bool = False) -> Simulation | None:
    query = select(Simulation).where(Simulation.id == simulation_id)
    return db.scalar(
        query.with_for_update().execution_options(populate_existing=True) if lock else query
    )


def play(
    db: Session, simulation: Simulation, kind: ActionType, total: Decimal | None = None
) -> None:
    """Valide l'action du joueur dont c'est le tour."""
    table = _table(simulation)
    if _needs_board(simulation, table):
        raise IllegalAction("Choisis d'abord le board.")
    move = table.play(kind, total)
    simulation.actions = [*simulation.actions, move.model_dump(mode="json")]
    db.commit()


def rewind(db: Session, simulation: Simulation, keep: int) -> None:
    """Annule les dernières actions pour n'en garder que `keep`, mises de départ comprises."""
    if not simulation.start <= keep <= len(simulation.actions):
        raise IllegalAction("Impossible de revenir avant le début de la simulation.")
    simulation.actions = simulation.actions[:keep]
    db.commit()


def moves_of(simulation: Simulation) -> list[Move]:
    return [Move.model_validate(action) for action in simulation.actions]


def _table(simulation: Simulation) -> Table:
    return _run(simulation)[0]


def _run(simulation: Simulation) -> tuple[Table, list[HandAction]]:
    """Refait la main depuis le début, et décrit chaque action comme celles des vraies mains."""
    names = {player["player_id"]: player["pseudo"] for player in simulation.players}
    table = Table(
        (
            Seat(player["player_id"], player["seat"], Decimal(player["stack_bb"]))
            for player in simulation.players
        ),
        simulation.button_seat,
    )
    moves = moves_of(simulation)
    forced = [move for move in moves if move.type in FORCED]
    described = []

    def describe(move: Move, pot: Decimal, to_call: Decimal | None) -> None:
        described.append(
            HandAction(
                street=move.street,
                player_id=move.player_id,
                pseudo=names[move.player_id],
                type=move.type,
                amount_bb=move.amount,
                street_total_bb=move.total,
                all_in=move.all_in,
                pot_before_bb=pot,
                to_call_bb=to_call,
            )
        )

    posted = Decimal(0)
    for move in forced:
        describe(move, posted, None)
        posted += move.amount
    table.post(forced)
    for move in moves[len(forced) :]:
        if table.to_act is not None:
            describe(move, _reachable_pot(table), table.choices().to_call)
        table.replay(move)
    return table, described


def _reachable_pot(table: Table) -> Decimal:
    """Pot que peut gagner le joueur s'il paie : limité s'il n'a pas assez pour tout payer."""
    player = table.to_act
    assert player is not None
    to_call = table.choices().to_call
    if table.bets[player] + to_call >= table.highest:
        return table.pot
    limit = table.invested[player] + to_call
    return sum((min(amount, limit) for amount in table.invested.values()), Decimal(0))


def _turn(table: Table, hero_id: int, big_blind: Decimal) -> Turn:
    player, choices, pot = table.to_act, table.choices(), _reachable_pot(table)
    assert player is not None
    required = None
    if 0 < choices.to_call <= pot:
        required = round(pot_odds(pot, choices.to_call).required_equity, 2)
    return Turn(
        player_id=player,
        is_hero=player == hero_id,
        can_check=choices.can_check,
        to_call_bb=choices.to_call,
        required_equity=required,
        aggression=choices.aggression,
        min_total_bb=choices.min_total,
        max_total_bb=choices.max_total,
        sizes=_sizes(table, big_blind) if choices.aggression else [],
    )


def _sizes(table: Table, big_blind: Decimal) -> list[Size]:
    """Montants proposés d'un clic. N'importe quel autre montant permis reste possible."""
    choices = table.choices()
    if choices.aggression is ActionType.BET:
        wanted = [(label, table.pot * share) for label, share in BET_SIZES]
    else:
        wanted = [(label, table.highest * factor) for label, factor in RAISE_SIZES]
    sizes: dict[Decimal, str] = {}
    for label, total in wanted:
        # Un montant rond en bb, puis un nombre entier de centimes.
        cents = round(round(total, 1) * big_blind, 2)
        total = (cents / big_blind).quantize(PRECISION)
        if choices.min_total <= total < choices.max_total:
            sizes.setdefault(total, label)
    sizes[choices.max_total] = "Tapis"
    return [Size(label=label, total_bb=total) for total, label in sizes.items()]


def hero_of(simulation: Simulation) -> int:
    return next(player["player_id"] for player in simulation.players if player["is_hero"])


def describe_simulation(db: Session, simulation: Simulation) -> SimulationDetail:
    hand = db.get_one(Hand, simulation.hand_id)
    table, actions = _run(simulation)
    # En attente d'un board : la suite, même un abattage, reste à venir.
    waiting = _needs_board(simulation, table)
    finished, showdown = table.finished and not waiting, table.showdown and not waiting
    board = simulation.board.split()[: BOARD_CARDS[table.street]]
    results = dict.fromkeys(table.order, Decimal(0))
    if finished:
        strengths = {}
        if showdown:
            strengths = {
                player["player_id"]: eval7.evaluate(
                    [eval7.Card(card) for card in [*player["cards"].split(), *board]]
                )
                for player in simulation.players
            }
        results = settle(table, strengths)
    return SimulationDetail(
        id=simulation.id,
        hand_id=hand.id,
        session_id=hand.session_id,
        mode=simulation.mode,
        created_at=simulation.created_at,
        table_name=hand.table_name,
        stakes=hand.stakes,
        big_blind=hand.big_blind,
        currency=hand.devise,
        max_seats=hand.nb_sieges,
        button_seat=simulation.button_seat,
        players=[
            SimulatedPlayer.model_validate(
                player
                | {
                    "result_bb": results[player["player_id"]],
                    "cards": player["cards"]
                    if player["is_hero"] or (showdown and player["player_id"] not in table.folded)
                    else None,
                }
            )
            for player in simulation.players
        ],
        actions=actions,
        start=simulation.start,
        street=Street.PREFLOP if waiting else table.street,
        board=" ".join(board),
        title=simulation.title,
        boards=[prepared["label"] for prepared in simulation.boards],
        board_index=next(
            (
                index
                for index, prepared in enumerate(simulation.boards)
                if prepared["cards"] == simulation.board
            ),
            None,
        ),
        needs_board=waiting,
        pot_bb=table.pot,
        seats=[
            SeatState(
                player_id=player,
                stack_bb=table.left[player],
                bet_bb=table.bets[player],
                folded=player in table.folded,
            )
            for player in table.order
        ],
        turn=None
        if waiting or table.to_act is None
        else _turn(table, hero_of(simulation), hand.big_blind),
        finished=finished,
        showdown=showdown,
    )


def list_simulations(db: Session, limit: int) -> list[SimulationSummary]:
    """Dernières simulations, de la plus récente à la plus ancienne."""
    rows = db.execute(
        select(Simulation, Hand)
        .join(Hand, Hand.id == Simulation.hand_id)
        .order_by(Simulation.id.desc())
        .limit(limit)
    )
    found = []
    for simulation, hand in rows:
        hero = next(player for player in simulation.players if player["is_hero"])
        table = _table(simulation)
        found.append(
            SimulationSummary(
                id=simulation.id,
                hand_id=hand.id,
                mode=simulation.mode,
                created_at=simulation.created_at,
                table_name=hand.table_name,
                stakes=hand.stakes,
                position=hero["position"],
                cards=hero["cards"],
                board=" ".join(simulation.board.split()[: BOARD_CARDS[table.street]]),
                finished=table.finished and not _needs_board(simulation, table),
                title=simulation.title,
            )
        )
    return found
