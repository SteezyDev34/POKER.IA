from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.parsers import find_parser
from app.parsers.base import Failed, HandError, HandSkipped, Skipped
from app.parsers.model import ActionType, ParsedHand, Street
from app.parsers.winamax import WinamaxParser
from tests.winamax_hands import (
    BOTH_BLINDS,
    EXPRESSO,
    NEWCOMER,
    NEWCOMER_SEATS,
    SHOWDOWN,
    SIDE_POT,
    SIDE_POT_SEATS,
    SPLIT_POT,
    TOURNAMENT,
    TWO_SIDE_POTS,
    TWO_SIDE_POTS_SEATS,
    UNCALLED_ALL_IN,
    WALK,
    make_hand,
)

parser = WinamaxParser()


def nets(hand: ParsedHand) -> dict[str, Decimal]:
    return {player.pseudo: player.net for player in hand.players}


def positions(hand: ParsedHand) -> dict[str, str]:
    return {player.pseudo: player.position for player in hand.players}


def test_showdown_hand() -> None:
    hand = parser.parse_hand(make_hand(SHOWDOWN, rank=7))

    assert hand.hand_number == "1001-7-1700000000"
    assert (hand.table_id, hand.table_hand_number) == ("1001", 7)
    assert hand.played_at == datetime(2026, 1, 10, 20, tzinfo=UTC)
    assert hand.table_name == "Table Test 1"
    assert hand.stakes == "0.01/0.02 EUR"
    assert hand.max_seats == 6
    assert hand.board == ("As", "9c", "4h", "2d", "Jc")
    assert (hand.pot, hand.rake) == (Decimal("1.50"), Decimal("0.08"))
    assert positions(hand) == {
        "Alice": "SB",
        "Bob.42": "BB",
        "Hero": "UTG",
        "Dan-_X": "HJ",
        "Eve": "CO",
        "Fay": "BTN",
    }
    assert nets(hand) == {
        "Alice": Decimal("-0.78"),
        "Bob.42": Decimal("-0.02"),
        "Hero": Decimal("0.72"),
        "Dan-_X": 0,
        "Eve": 0,
        "Fay": 0,
    }
    cards = {player.pseudo: player.cards for player in hand.players if player.cards}
    assert cards == {"Alice": ("Qs", "Qh"), "Hero": ("Ah", "Kd")}
    assert [player.pseudo for player in hand.players if player.is_hero] == ["Hero"]


def test_action_amounts() -> None:
    actions = parser.parse_hand(make_hand(SHOWDOWN)).actions

    # « raises 0.12€ to 0.18€ » après une petite blinde de 0.01 : 0.17 de plus au pot.
    three_bet = next(a for a in actions if a.type is ActionType.RAISE and a.pseudo == "Alice")
    assert (three_bet.amount, three_bet.street_total) == (Decimal("0.17"), Decimal("0.18"))
    # Les mises repartent de zéro à chaque street.
    flop = [action for action in actions if action.street is Street.FLOP]
    assert [(a.type, a.amount, a.street_total) for a in flop] == [
        (ActionType.BET, Decimal("0.20"), Decimal("0.20")),
        (ActionType.CALL, Decimal("0.20"), Decimal("0.20")),
    ]


def test_newcomer_and_absent_player() -> None:
    hand = parser.parse_hand(make_hand(NEWCOMER, seats=NEWCOMER_SEATS, button=1))

    # Fay est assise mais absente du coup.
    assert positions(hand) == {"Alice": "BTN", "Bob.42": "SB", "Hero": "BB", "Eve": "CO"}
    posted = [action for action in hand.actions if action.pseudo == "Eve"]
    assert posted[0].type is ActionType.EXTRA_BLIND
    # Sa blinde compte dans sa relance à 0.06.
    assert posted[1].amount == Decimal("0.04")


def test_uncalled_all_in_stays_in_pot() -> None:
    hand = parser.parse_hand(make_hand(UNCALLED_ALL_IN))

    assert hand.pot == Decimal("2.02")
    assert nets(hand)["Alice"] == Decimal("0.02")
    assert [action.pseudo for action in hand.actions if action.all_in] == ["Alice"]


def test_side_pot() -> None:
    hand = parser.parse_hand(make_hand(SIDE_POT, seats=SIDE_POT_SEATS, button=3))

    assert nets(hand) == {
        "Alice": Decimal("0.90"),
        "Bob.42": Decimal("-2.00"),
        "Hero": Decimal("0.90"),
    }
    assert len(hand.board) == 5


def test_two_side_pots_and_hidden_cards() -> None:
    hand = parser.parse_hand(make_hand(TWO_SIDE_POTS, seats=TWO_SIDE_POTS_SEATS, button=4))

    assert nets(hand) == {
        "Alice": Decimal("1.25"),
        "Bob.42": Decimal("-1"),
        "Hero": Decimal("1.50"),
        "Dan-_X": Decimal("-2"),
    }
    assert [action.pseudo for action in hand.actions if action.all_in] == [
        "Alice",
        "Bob.42",
        "Hero",
        "Dan-_X",
    ]
    assert {player.pseudo for player in hand.players if player.cards} == {"Alice", "Hero"}


def test_dead_small_blind_does_not_count_in_the_bet() -> None:
    hand = parser.parse_hand(make_hand(BOTH_BLINDS))

    eve = [action for action in hand.actions if action.pseudo == "Eve"]
    assert [action.type for action in eve] == [
        ActionType.EXTRA_BLIND,
        ActionType.EXTRA_BLIND,
        ActionType.RAISE,
    ]
    # Relance à 0.08 : seule la grosse blinde de 0.02 est déduite.
    assert (eve[2].amount, eve[2].street_total) == (Decimal("0.06"), Decimal("0.08"))
    assert nets(hand)["Eve"] == Decimal("0.05")


def test_split_pot() -> None:
    hand = parser.parse_hand(make_hand(SPLIT_POT))

    assert nets(hand)["Alice"] == nets(hand)["Bob.42"] == 0


def test_heads_up_button_pays_small_blind() -> None:
    body = """
*** ANTE/BLINDS ***
Alice posts small blind 0.01€
Bob.42 posts big blind 0.02€
*** PRE-FLOP ***
Alice folds
Bob.42 collected 0.03€ from pot
*** SUMMARY ***
Total pot 0.03€ | No rake
"""
    seats = [(1, "Alice", "2"), (2, "Bob.42", "2")]
    hand = parser.parse_hand(make_hand(body, seats=seats, button=1))

    assert positions(hand) == {"Alice": "BTN", "Bob.42": "BB"}


def test_pseudo_with_spaces_starting_like_another() -> None:
    seats = [(1, "Alice", "2"), (2, "Alice B", "2")]
    body = """
*** ANTE/BLINDS ***
Alice posts small blind 0.01€
Alice B posts big blind 0.02€
*** PRE-FLOP ***
Alice folds
Alice B collected 0.03€ from pot
*** SUMMARY ***
Total pot 0.03€ | No rake
"""
    hand = parser.parse_hand(make_hand(body, seats=seats, button=1))

    assert nets(hand) == {"Alice": Decimal("-0.01"), "Alice B": Decimal("0.01")}


@pytest.mark.parametrize(
    ("old", "new", "reason"),
    [
        ("Total pot 1.50€", "Total pot 1.40€", "différentes du pot"),
        ("Hero collected 1.50€", "Hero collected 1.40€", "différents du pot"),
        ("Hero calls 0.20€", "Hero dances", "ligne inconnue"),
        ("[As 9c 4h][2d]", "[As 9c 4h][Ah]", "carte en double"),
        ("*** SUMMARY ***", "", "ligne inconnue"),
        ("Seat 1: Alice (2€)", "Seat 1: Alice (0.50€)", "supérieure au stack"),
        ("Alice bets", "Bob.42 checks\nAlice bets", "un joueur couché agit"),
        ("20:00:00 UTC", "99:00:00 UTC", "date impossible"),
        ("Seat #6 is", "Seat #4 is", "bouton"),
    ],
)
def test_inconsistent_hand_is_rejected(old: str, new: str, reason: str) -> None:
    text = make_hand(SHOWDOWN)
    assert old in text

    with pytest.raises(HandError, match=reason):
        parser.parse_hand(text.replace(old, new, 1))


def test_truncated_hand_is_rejected() -> None:
    text = make_hand(SHOWDOWN).partition("*** TURN ***")[0]

    with pytest.raises(HandError, match="incomplète"):
        parser.parse_hand(text)


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        (TOURNAMENT, "tournoi"),
        (EXPRESSO, "Expresso"),
        (make_hand(WALK).replace("Holdem no limit", "Omaha pot limit"), "variante Omaha"),
        (make_hand(WALK).replace("real money", "play money"), "argent fictif"),
    ],
)
def test_out_of_scope_hands_are_skipped(text: str, reason: str) -> None:
    with pytest.raises(HandSkipped, match=reason):
        parser.parse_hand(text)


def test_file_continues_after_a_bad_hand() -> None:
    bad = make_hand(WALK, rank=2).replace("Eve folds", "Eve sings")
    text = make_hand(WALK, rank=1) + bad + TOURNAMENT + make_hand(SHOWDOWN, rank=3)

    first, second, third, fourth = parser.parse(text)

    assert isinstance(first, ParsedHand)
    assert isinstance(second, Failed)
    assert second.hand_number == "1001-2-1700000000"
    assert third == Skipped("tournoi")
    assert isinstance(fourth, ParsedHand)


def test_windows_line_endings() -> None:
    [hand] = parser.parse(make_hand(SHOWDOWN).replace("\n", "\r\n"))
    assert isinstance(hand, ParsedHand)


def test_find_parser() -> None:
    assert isinstance(find_parser(make_hand(WALK)), WinamaxParser)
    assert find_parser("PokerStars Hand #1") is None
