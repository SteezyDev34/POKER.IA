"""Mains fabriquées, écrites en abrégé et ajoutées directement en base."""

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Action, Hand, HandPlayer, Player, PlaySession
from app.parsers.model import Street

BOARD = "As 9c 4h 2d Jc".split()
BLINDS = {"sb": "small_blind", "bb": "big_blind", "extra": "extra_blind"}


class Table:
    """Ajoute des mains. Exemple : `play("Ann sb 0.5, Bob bb 1, Ann raise 2.5, Bob fold")`.

    Chaque montant est ce que le joueur ajoute au pot, en big blinds. Un joueur qui a mis tout
    son stack est à tapis.
    """

    def __init__(self, db: Session, hero: str | None = None) -> None:
        self.db = db
        self.hero = hero
        self.count = 0

    def play(
        self,
        *streets: str,
        stacks: dict[str, int] | None = None,
        cards: int | None = None,
        date: datetime = datetime(2026, 1, 10, 20, tzinfo=UTC),
        session: PlaySession | None = None,
    ) -> Hand:
        """`cards` : cartes au board, à préciser si tout le monde est à tapis avant la river."""
        self.count += 1
        moves = [
            (street, *move.split())
            for street, text in zip(Street, streets, strict=False)
            for move in text.split(", ")
        ]
        names = list(dict.fromkeys(move[1] for move in moves))
        if cards is None:
            cards = len(streets) + 1 if len(streets) > 1 else 0
        hand = Hand(
            site="winamax",
            numero_main=f"test-{self.count}",
            session=session,
            date=date,
            format="cash",
            table_name="Test",
            nb_sieges=6,
            stakes="0.01/0.02 EUR",
            devise="EUR",
            small_blind=Decimal("0.01"),
            big_blind=Decimal("0.02"),
            button_seat=1,
            board=" ".join(BOARD[:cards]),
            pot_final=0,
            rake=0,
            texte_origine="",
        )
        left = {name: Decimal((stacks or {}).get(name, 100)) for name in names}
        ids = {name: self._player(name) for name in names}
        hand.players = [
            HandPlayer(
                player_id=ids[name],
                seat=seat,
                position="",
                stack_bb=left[name],
                est_heros=name == self.hero,
                gain_bb=0,
            )
            for seat, name in enumerate(names, start=1)
        ]
        self.db.add(hand)
        self.db.flush()

        bets: dict[tuple[Street, str], Decimal] = {}
        for order, (street, name, kind, *amount) in enumerate(moves, start=1):
            added = Decimal(amount[0]) if amount else Decimal(0)
            left[name] -= added
            assert left[name] >= 0
            bets[street, name] = bets.get((street, name), Decimal(0)) + added
            hand.actions.append(
                Action(
                    ordre=order,
                    street=street,
                    player_id=ids[name],
                    type=BLINDS.get(kind, kind),
                    montant_bb=added,
                    mise_totale_bb=bets[street, name],
                    all_in=added > 0 and left[name] == 0,
                )
            )
        self.db.flush()
        return hand

    def _player(self, name: str) -> int:
        player = self.db.scalar(select(Player).where(Player.pseudo == name))
        if player is None:
            player = Player(site="winamax", pseudo=name)
            self.db.add(player)
            self.db.flush()
        return player.id
