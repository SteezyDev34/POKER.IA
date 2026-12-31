import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.hands.opponents import Level, average_interval, average_stat
from app.stats.counts import Count, PlayerCounts, Stat, store_stats
from app.stats.profiles import load_config
from tests.played_hands import Table


def opponents(stat: Stat, *counts: tuple[int, int]) -> list[PlayerCounts]:
    return [
        PlayerCounts(
            player_id=number,
            pseudo=f"J{number}",
            is_hero=False,
            hands=chances,
            stats={other: Count() for other in Stat} | {stat: Count(made, chances)},
        )
        for number, (made, chances) in enumerate(counts, start=1)
    ]


def test_empty_database(api: TestClient) -> None:
    report = api.get("/opponents").json()
    average = report["average"]
    assert (average["hands"], average["players"], report["regulars"]) == (0, 0, [])
    assert report["most_seen_hands"] == 0
    assert {(stat["value"], stat["level"]) for stat in average["stats"]} == {(None, "too_few")}


def test_report_excludes_hero_and_hides_rare_players(api: TestClient, db: Session) -> None:
    table = Table(db, hero="Me")
    limit = load_config().opponents.regular_hands
    for _ in range(limit):
        table.play("Ann sb 0.5, Bob bb 1, Me raise 3, Ann call 2.5, Bob fold", "Ann check")
    table.play("Cat sb 0.5, Bob bb 1, Me fold, Cat fold")
    store_stats(db)

    report = api.get("/opponents").json()
    average = report["average"]
    assert (average["hands"], average["players"]) == (limit + 1, 3)
    assert report["most_seen_hands"] == limit + 1
    assert [(p["pseudo"], p["hands"]) for p in report["regulars"]] == [
        ("Bob", limit + 1),
        ("Ann", limit),
    ]
    vpip = next(stat for stat in average["stats"] if stat["stat"] == "vpip")
    # Bob gagne la dernière main sans rien avoir à décider.
    assert (vpip["made"], vpip["chances"]) == (limit, 2 * limit + 1)
    # Beaucoup de mains, mais trois joueurs ne disent rien des autres.
    assert (vpip["level"], vpip["low"], vpip["advice"]) == ("too_few", None, None)


@pytest.mark.parametrize(
    ("made", "level"),
    [(10, Level.ABOVE), (2, Level.BELOW), (6, Level.UNCLEAR)],
)
def test_trend_against_benchmark(made: int, level: Level) -> None:
    config = load_config()
    stat = average_stat(Stat.VPIP, opponents(Stat.VPIP, *[(made, 20)] * 10), config)
    benchmark = config.opponents.stats[Stat.VPIP]
    expected = {Level.ABOVE: benchmark.above, Level.BELOW: benchmark.below}.get(level)
    assert stat.level is level
    assert stat.value == pytest.approx(made * 5)
    assert stat.low < stat.value < stat.high
    assert stat.advice == (expected.advice if expected else None)


def test_normal_when_whole_interval_is_usual() -> None:
    stat = average_stat(Stat.VPIP, opponents(Stat.VPIP, *[(48, 200)] * 20), load_config())
    assert stat.level is Level.NORMAL


def test_aggression_is_a_ratio() -> None:
    # 5 mises pour 10 suivis chez chacun.
    counts = opponents(Stat.AGGRESSION, *[(5, 10)] * 20)
    stat = average_stat(Stat.AGGRESSION, counts, load_config())
    assert stat.value == pytest.approx(0.5)
    assert stat.low < 0.5 < stat.high < 1
    assert stat.level is Level.BELOW


def test_interval() -> None:
    # Joueurs identiques : intervalle de Wilson habituel pour 50 sur 100.
    low, high = average_interval([Count(5, 10)] * 10)
    assert (low, high) == (pytest.approx(0.4038, abs=1e-4), pytest.approx(0.5962, abs=1e-4))
    # Mêmes totaux, joueurs très différents : la moyenne est moins sûre.
    wide_low, wide_high = average_interval([Count(10, 10), Count(0, 10)] * 5)
    assert wide_low < low
    assert wide_high > high
    # Aucune réussite : la limite haute reste au-dessus de zéro.
    low, high = average_interval([Count(0, 10)] * 10)
    assert low == pytest.approx(0)
    assert 0 < high < 0.05
