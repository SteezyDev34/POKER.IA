from decimal import Decimal
from itertools import product

import pytest
from fastapi.testclient import TestClient

from app.equity.service import EquityError, Method, calc_equity, parse_cards, parse_range, pot_odds


@pytest.mark.parametrize(
    ("hero", "villain", "expected"),
    # Valeurs de référence connues, pour des mains tirées au hasard dans la range.
    [("AsAh", "KK", 81.9), ("AhKh", "QQ", 46.0), ("7c2d", "AA", 11.8)],
)
def test_preflop_known_values(hero: str, villain: str, expected: float) -> None:
    result = calc_equity(hero, villain)

    assert result.method is Method.SIMULATION
    assert result.trials == 1_000_000
    assert result.equity == pytest.approx(expected, abs=0.6)


def test_river_is_exact() -> None:
    board = "As 9c 4h 2d Jc"
    assert calc_equity("Ah Kd", "QQ", board).equity == 100
    assert calc_equity("Ah Kd", "99", board).equity == 0
    # AK partage avec les 6 AK restants : 2 as × 3 rois.
    split = calc_equity("Ah Kd", "AK", board)
    assert (split.equity, split.villain_combos) == (50, 6)


def test_turn_counts_every_river() -> None:
    # Tirage couleur seul contre un brelan : 9 cœurs, moins les 2 qui doublent le board.
    result = calc_equity("Ah Kh", "7s7d", "7c 2h 9h 4s")
    assert result.method is Method.EXACT
    assert result.trials is None
    assert result.equity == pytest.approx(100 * 7 / 44)


def test_flop_exact_agrees_with_eval7_simulation() -> None:
    import eval7

    board = ["As", "9c", "4h"]
    exact = calc_equity("Kh Qh", "JJ-99, A9s, JTs", " ".join(board))
    simulated = eval7.py_hand_vs_range_monte_carlo(
        [eval7.Card("Kh"), eval7.Card("Qh")],
        eval7.HandRange("JJ-99, A9s, JTs"),
        [eval7.Card(card) for card in board],
        1_000_000,
    )
    assert exact.equity == pytest.approx(simulated * 100, abs=0.3)


def test_visible_cards_leave_the_range() -> None:
    # 6 paires d'as, dont une seule sans l'as du héros ni celui du board.
    assert calc_equity("As Kd", "AA", "Ah 9c 4h").villain_combos == 1


def test_overlapping_ranges_count_once() -> None:
    assert len(parse_range("KK+, KK, KsKh")) == 12


def test_cards_are_read_with_or_without_spaces() -> None:
    assert parse_cards("ahKD") == parse_cards(" Ah Kd ") == ["Ah", "Kd"]
    every_card = "".join(rank + suit for rank, suit in product("23456789TJQKA", "cdhs"))
    assert len(parse_cards(every_card)) == 52


@pytest.mark.parametrize(
    ("hero", "villain", "board", "message"),
    [
        ("Ah Ah", "KK", "", "Carte en double : Ah"),
        ("Ah Kd", "QQ", "Ah 9c 4h", "Carte en double : Ah"),
        ("Ah", "KK", "", "Il faut 2 cartes"),
        ("Ah Kx", "KK", "", "Carte illisible"),
        ("Ah Kd", "QQ", "As 9c", "0, 3, 4 ou 5 cartes"),
        ("Ah Kd", " ", "", "vide"),
        ("Ah Kd", "ZZ", "", "Range illisible"),
        ("Ah Kd", "50%(QQ)", "", "pondérées"),
        ("Ah Kd", "AhKh", "", "Range adverse impossible"),
    ],
)
def test_clear_errors(hero: str, villain: str, board: str, message: str) -> None:
    with pytest.raises(EquityError, match=message):
        calc_equity(hero, villain, board)


def test_pot_odds() -> None:
    odds = pot_odds(Decimal(15), Decimal(5))
    assert (odds.ratio, odds.required_equity) == (3, 25)


@pytest.mark.parametrize(("pot", "to_call"), [(15, 0), (15, -5), (4, 5)])
def test_impossible_pot_odds(pot: int, to_call: int) -> None:
    with pytest.raises(EquityError):
        pot_odds(Decimal(pot), Decimal(to_call))


def test_equity_route(client: TestClient) -> None:
    request = {"hero": "Ah Kd", "villain_range": "QQ", "board": "As 9c 4h 2d Jc"}

    assert client.post("/equity", json=request).json() == {
        "equity": {"equity": 100, "method": "exact", "villain_combos": 6, "trials": None},
        "pot_odds": None,
    }
    with_pot = client.post("/equity", json=request | {"pot": 15, "to_call": 5})
    assert with_pot.json()["pot_odds"] == {"ratio": 3, "required_equity": 25}

    duplicate = client.post("/equity", json=request | {"hero": "As Kd"})
    assert duplicate.status_code == 400
    assert duplicate.json() == {"detail": "Carte en double : As."}
    assert client.post("/equity", json=request | {"pot": 15}).status_code == 422
