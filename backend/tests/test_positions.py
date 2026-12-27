import pytest

from app.parsers.positions import assign_positions


@pytest.mark.parametrize(
    ("count", "expected"),
    [
        (3, "SB BB BTN"),
        (4, "SB BB CO BTN"),
        (5, "SB BB HJ CO BTN"),
        (6, "SB BB UTG HJ CO BTN"),
        (7, "SB BB UTG LJ HJ CO BTN"),
        (9, "SB BB UTG UTG+1 UTG+2 LJ HJ CO BTN"),
    ],
)
def test_full_tables(count: int, expected: str) -> None:
    seats = list(range(1, count + 1))
    positions = assign_positions(seats, button_seat=count, small_blind_seat=1, big_blind_seat=2)
    assert [positions[seat] for seat in seats] == expected.split()


def test_empty_button_seat() -> None:
    # Bouton au siège 3, vide : le siège 2 parle en dernier.
    positions = assign_positions([1, 2, 4, 5], 3, small_blind_seat=4, big_blind_seat=5)
    assert positions == {4: "SB", 5: "BB", 1: "CO", 2: "BTN"}


def test_missing_small_blind() -> None:
    positions = assign_positions([1, 3, 4], 1, small_blind_seat=None, big_blind_seat=3)
    assert positions == {3: "BB", 4: "CO", 1: "BTN"}
