from datetime import UTC, datetime, timedelta
from decimal import Decimal
from math import sqrt
from statistics import stdev

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import PlaySession
from app.stats.counts import store_stats
from tests.played_hands import Table

FIRST_DAY = datetime(2026, 1, 10, 20, tzinfo=UTC)


def play_session(
    db: Session,
    table: Table,
    moves: list[str],
    results: list[int],
    date: datetime = FIRST_DAY,
    big_blind: str = "0.02",
) -> None:
    session = PlaySession(
        site="winamax", table_name="Test", date_debut=date, date_fin=date, stakes=""
    )
    for text, result in zip(moves, results, strict=True):
        hand = table.play(text, date=date, session=session)
        hand.big_blind = Decimal(big_blind)
        hero = next(p for p in hand.players if p.est_heros)
        hero.gain_bb = Decimal(result)
    store_stats(db)


RAISE = "Ann sb 0.5, Bob bb 1, Me raise 3, Ann fold, Bob fold"
FOLD = "Ann sb 0.5, Bob bb 1, Me fold, Ann call 0.5, Bob check"


def test_no_hero_hand(api: TestClient, db: Session) -> None:
    Table(db).play("Ann sb 0.5, Bob bb 1, Ann fold")
    store_stats(db)
    response = api.get("/hero/dashboard")
    assert (response.status_code, response.json()) == (200, None)


def test_results_and_filters(api: TestClient, db: Session) -> None:
    table = Table(db, hero="Me")
    play_session(db, table, [RAISE, FOLD], [10, -4])
    later = FIRST_DAY + timedelta(days=5)
    play_session(db, table, [FOLD], [-3], date=later, big_blind="0.10")

    everything = api.get("/hero/dashboard").json()
    assert (everything["profile"]["hands"], everything["sessions"]) == (3, 2)
    assert everything["result_bb"] == 3
    # 6 bb à 0,02 €, puis -3 bb à 0,10 €.
    assert everything["money"] == [{"currency": "EUR", "amount": pytest.approx(-0.18)}]
    assert everything["bb_per_100"] == pytest.approx(100)
    margin = 100 * 1.96 * stdev([10, -4, -3]) / sqrt(3)
    assert everything["bb_per_100_margin"] == pytest.approx(margin)
    vpip = everything["profile"]["stats"]["vpip"]
    assert (vpip["made"], vpip["chances"]) == (1, 3)

    one = api.get("/hero/dashboard", params={"first_day": "2026-01-14"}).json()
    assert (one["profile"]["hands"], one["sessions"], one["result_bb"]) == (1, 1, -3)
    assert one["bb_per_100_margin"] is None
    assert api.get("/hero/dashboard", params={"first_day": "2026-02-01"}).json() is None


def test_only_hands_played_as_hero_count(api: TestClient, db: Session) -> None:
    """Plusieurs pseudos s'additionnent, sans les mains où ils sont de simples adversaires."""
    table = Table(db, hero="Me")
    play_session(db, table, [RAISE, RAISE], [1, 1])
    table.hero = "Ann"
    play_session(db, table, [RAISE], [-1])

    dashboard = api.get("/hero/dashboard").json()
    assert (dashboard["profile"]["pseudo"], dashboard["profile"]["hands"]) == ("Me", 3)
    pfr = dashboard["profile"]["stats"]["pfr"]
    assert (pfr["made"], pfr["chances"]) == (2, 3)


def test_style_needs_enough_hands(api: TestClient, db: Session) -> None:
    table = Table(db, hero="Me")
    play_session(db, table, [FOLD] * 29, [0] * 29)
    before = api.get("/hero/dashboard").json()
    assert (before["profile"]["profile"], before["min_hands"]) == ("Indéterminé", 30)

    play_session(db, table, [FOLD] * 71, [0] * 71)
    after = api.get("/hero/dashboard").json()
    assert after["profile"]["profile"] == "Nit"
    assert after["profile"]["profile"] in [style["name"] for style in after["styles"]]
