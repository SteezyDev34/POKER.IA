"""Historiques Winamax : cash game, Hold'em no limit, argent réel.

Vérifié sur de vraies mains. Restent à confirmer en réel, car jamais rencontrés : side pots,
all-in payé, pot partagé, petite blinde payée hors position et joueur qui cache ses cartes.
"""

import re
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal

from app.parsers.base import HandError, HandParser, HandSkipped
from app.parsers.checks import check_hand
from app.parsers.model import ActionType, ParsedAction, ParsedHand, ParsedPlayer, Street
from app.parsers.positions import assign_positions

AMOUNT = r"(\d+(?:\.\d+)?)€"
CARD = r"[2-9TJQKA][cdhs]"

HAND_START = re.compile(r"^(?=Winamax Poker - )", re.MULTILINE)
HAND_ID = re.compile(r"HandId: #(\S+)")
HEADER = re.compile(
    r"Winamax Poker - CashGame - HandId: #(?P<number>(?P<table>\d+)-(?P<rank>\d+)-\d+) - "
    r"(?P<variant>.+?) \((?P<stakes>.+)\) - (?P<date>\d{4}/\d\d/\d\d \d\d:\d\d:\d\d) UTC"
)
STAKES = re.compile(rf"{AMOUNT}/{AMOUNT}")
TABLE = re.compile(
    r"Table: '(?P<name>.+)' (?P<seats>\d+)-max \((?P<money>.+?)\) "
    r"Seat #(?P<button>\d+) is the button"
)
SEAT = re.compile(rf"Seat (\d+): (.+) \({AMOUNT}\)")
SECTION = re.compile(r"\*\*\* (.+?) \*\*\*(.*)")
DEALT = re.compile(rf"Dealt to (.+) \[({CARD} {CARD})\]")
TOTAL_POT = re.compile(rf"Total pot {AMOUNT}(?: \|.*)? \| (?:No rake|Rake {AMOUNT})")
LAST_CARDS = re.compile(rf"\[({CARD}(?: {CARD})*)\]$")

# Ce qui suit le pseudo sur une ligne.
POST = re.compile(
    rf"posts (small blind|big blind|ante) {AMOUNT}"
    r"(?P<out> out of position)?(?P<allin> and is all-in)?"
)
MOVE = re.compile(
    rf"(?:(folds|checks)|(calls|bets) {AMOUNT}|raises {AMOUNT} to {AMOUNT})( and is all-in)?"
)
SHOWS = re.compile(rf"shows \[({CARD} {CARD})\].*")
MUCKS = re.compile(r"mucks.*")
COLLECTED = re.compile(rf"collected {AMOUNT} from (?:pot|main pot|side pot(?: \d+)?)")

STREETS = {
    "ANTE/BLINDS": Street.PREFLOP,
    "PRE-FLOP": Street.PREFLOP,
    "FLOP": Street.FLOP,
    "TURN": Street.TURN,
    "RIVER": Street.RIVER,
}
MOVES = {
    "folds": ActionType.FOLD,
    "checks": ActionType.CHECK,
    "calls": ActionType.CALL,
    "bets": ActionType.BET,
}


class WinamaxParser(HandParser):
    site = "winamax"

    def recognizes(self, text: str) -> bool:
        return HAND_START.search(text) is not None

    def split(self, text: str) -> list[str]:
        # Ce qui précède le premier en-tête n'est pas une main.
        return [part.strip() for part in HAND_START.split(text)[1:]]

    def hand_number(self, text: str) -> str | None:
        found = HAND_ID.search(text.partition("\n")[0])
        return found[1] if found else None

    def parse_hand(self, text: str) -> ParsedHand:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        header = self._read_header(lines[0])
        table = TABLE.fullmatch(lines[1]) if len(lines) > 1 else None
        if table is None:
            raise HandError("ligne de table illisible")
        if table["money"] != "real money":
            raise HandSkipped("argent fictif")
        stakes = STAKES.fullmatch(header["stakes"])
        if stakes is None:
            raise HandError(f"blindes illisibles : {header['stakes']}")

        body = _Body()
        for line in lines[2:]:
            body.read(line)

        try:
            played_at = datetime.strptime(header["date"], "%Y/%m/%d %H:%M:%S")
        except ValueError as error:
            raise HandError(f"date impossible : {header['date']}") from error
        button_seat = int(table["button"])
        pot, rake = body.result()
        hand = ParsedHand(
            site=self.site,
            hand_number=header["number"],
            played_at=played_at.replace(tzinfo=UTC),
            format="cash",
            table_name=table["name"],
            max_seats=int(table["seats"]),
            currency="EUR",
            small_blind=Decimal(stakes[1]),
            big_blind=Decimal(stakes[2]),
            button_seat=button_seat,
            board=body.board,
            pot=pot,
            rake=rake,
            players=body.players(button_seat),
            actions=tuple(body.actions),
            raw_text=text,
            table_id=header["table"],
            table_hand_number=int(header["rank"]),
        )
        check_hand(hand)
        return hand

    @staticmethod
    def _read_header(line: str) -> re.Match[str]:
        if line.startswith("Winamax Poker - Tournament"):
            raise HandSkipped("Expresso" if "expresso" in line.lower() else "tournoi")
        if not line.startswith("Winamax Poker - CashGame - "):
            raise HandSkipped("autre format")
        header = HEADER.fullmatch(line)
        if header is None:
            raise HandError("en-tête illisible")
        if header["variant"] != "Holdem no limit":
            raise HandSkipped(f"variante {header['variant']}")
        return header


class _Body:
    """Lit une main ligne par ligne, après l'en-tête et la table."""

    def __init__(self) -> None:
        self.section: str | None = None
        self.stacks: dict[str, tuple[int, Decimal]] = {}
        self.actions: list[ParsedAction] = []
        self.board: tuple[str, ...] = ()
        self.hero: str | None = None
        self.cards: dict[str, tuple[str, ...]] = {}
        self.collected: defaultdict[str, Decimal] = defaultdict(Decimal)
        # Mise de chaque joueur sur la street en cours, sans les antes ni les blindes mortes.
        self.street_bets: defaultdict[str, Decimal] = defaultdict(Decimal)
        self.total: tuple[Decimal, Decimal] | None = None

    def read(self, line: str) -> None:
        if section := SECTION.fullmatch(line):
            self._open_section(section[1], section[2])
        elif self.section is None:
            self._read_seat(line)
        elif self.section == "SUMMARY":
            # Le reste du résumé répète ce qui a déjà été lu.
            if found := TOTAL_POT.fullmatch(line):
                self.total = Decimal(found[1]), Decimal(found[2] or 0)
        elif found := DEALT.fullmatch(line):
            self.hero = found[1]
            self.cards[found[1]] = tuple(found[2].split())
        else:
            self._read_player_line(line)

    def _open_section(self, name: str, rest: str) -> None:
        if name not in STREETS and name not in ("SHOW DOWN", "SUMMARY"):
            raise HandError(f"section inconnue : {name}")
        self.section = name
        if name in ("FLOP", "TURN", "RIVER"):
            # « [Td 9c Jh][9h] » : les nouvelles cartes sont entre les derniers crochets.
            found = LAST_CARDS.search(rest)
            if found is None:
                raise HandError(f"board illisible : {name}")
            self.board += tuple(found[1].split())
            self.street_bets.clear()

    def _read_seat(self, line: str) -> None:
        found = SEAT.fullmatch(line)
        if found is None:
            raise HandError(f"siège illisible : {line}")
        self.stacks[found[2]] = int(found[1]), Decimal(found[3])

    def _read_player_line(self, line: str) -> None:
        # Un pseudo peut contenir des espaces : on le cherche parmi les joueurs assis.
        owners = [pseudo for pseudo in self.stacks if line.startswith(f"{pseudo} ")]
        if not owners:
            raise HandError(f"ligne inconnue : {line}")
        pseudo = max(owners, key=len)
        rest = line[len(pseudo) + 1 :]

        if found := COLLECTED.fullmatch(rest):
            self.collected[pseudo] += Decimal(found[1])
        elif found := SHOWS.fullmatch(rest):
            self.cards[pseudo] = tuple(found[1].split())
        elif self.section == "SHOW DOWN" and MUCKS.fullmatch(rest):
            pass
        elif self.section == "ANTE/BLINDS" and (found := POST.fullmatch(rest)):
            self._post(pseudo, found)
        elif self.section in STREETS and (found := MOVE.fullmatch(rest)):
            self._move(pseudo, found)
        else:
            raise HandError(f"ligne inconnue : {line}")

    def _post(self, pseudo: str, found: re.Match[str]) -> None:
        amount = Decimal(found[2])
        if found[1] == "ante":
            kind = ActionType.ANTE
        elif found["out"]:
            kind = ActionType.EXTRA_BLIND
        else:
            kind = ActionType.SMALL_BLIND if found[1] == "small blind" else ActionType.BIG_BLIND
        # Une ante ou une petite blinde hors position va au pot sans compter dans la mise.
        dead = kind is ActionType.ANTE or (found["out"] and found[1] == "small blind")
        self._add(pseudo, kind, amount, bool(found["allin"]), dead=bool(dead))

    def _move(self, pseudo: str, found: re.Match[str]) -> None:
        passive, active, amount, _, raise_to, all_in = found.groups()
        if raise_to:
            kind, added = ActionType.RAISE, Decimal(raise_to) - self.street_bets[pseudo]
            if added <= 0:
                raise HandError("relance inférieure à la mise déjà faite")
        else:
            kind, added = MOVES[passive or active], Decimal(amount or 0)
        self._add(pseudo, kind, added, bool(all_in))

    def _add(
        self, pseudo: str, kind: ActionType, amount: Decimal, all_in: bool, dead: bool = False
    ) -> None:
        if not dead:
            self.street_bets[pseudo] += amount
        street = STREETS[self.section]
        self.actions.append(
            ParsedAction(street, pseudo, kind, amount, self.street_bets[pseudo], all_in)
        )

    def result(self) -> tuple[Decimal, Decimal]:
        """Pot après rake, et rake."""
        if self.section != "SUMMARY":
            raise HandError("main incomplète")
        if self.total is None:
            raise HandError("pot total illisible")
        return self.total

    def players(self, button_seat: int) -> tuple[ParsedPlayer, ...]:
        """Joueurs qui ont participé au coup, dans l'ordre des sièges.

        Un joueur listé peut attendre la blinde ou n'avoir plus de jetons : s'il n'a rien payé,
        jamais agi, rien reçu et rien gagné, il est absent du coup.
        """
        active = {action.pseudo for action in self.actions} | set(self.collected) | set(self.cards)
        if unknown := active - set(self.stacks):
            raise HandError(f"joueur non assis : {', '.join(sorted(unknown))}")

        def poster(kind: ActionType) -> int | None:
            pseudo = next((action.pseudo for action in self.actions if action.type is kind), None)
            return self.stacks[pseudo][0] if pseudo is not None else None

        big_blind_seat = poster(ActionType.BIG_BLIND)
        if big_blind_seat is None:
            raise HandError("aucune grosse blinde")
        positions = assign_positions(
            [self.stacks[pseudo][0] for pseudo in active],
            button_seat,
            poster(ActionType.SMALL_BLIND),
            big_blind_seat,
        )
        invested: defaultdict[str, Decimal] = defaultdict(Decimal)
        for action in self.actions:
            invested[action.pseudo] += action.amount
        players = []
        for pseudo in active:
            seat, stack = self.stacks[pseudo]
            players.append(
                ParsedPlayer(
                    pseudo=pseudo,
                    seat=seat,
                    position=positions[seat],
                    stack=stack,
                    cards=self.cards.get(pseudo, ()),
                    is_hero=pseudo == self.hero,
                    invested=invested[pseudo],
                    collected=self.collected[pseudo],
                )
            )
        return tuple(sorted(players, key=lambda player: player.seat))
