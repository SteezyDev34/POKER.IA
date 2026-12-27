from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.db.models import Hand, PlaySession
from app.stats.counts import Count, HandMoment, PlayerCounts, Stat, store_stats
from app.stats.profiles import Confidence, load_config
from app.stats.session_profile import (
    SessionProfile,
    chance_of_gap,
    compare_session,
    session_profile,
)
from tests.played_hands import Table

START = datetime(2026, 1, 10, 20, tzinfo=UTC)
# VPIP 30 %, PFR 18 %, les autres stats à 50 %.
POPULATION = {stat: Count(500, 1000) for stat in Stat} | {
    Stat.VPIP: Count(300, 1000),
    Stat.PFR: Count(180, 1000),
}


def counts(hands: int, **stats: tuple[int, int]) -> PlayerCounts:
    known = {Stat(name): Count(*count) for name, count in stats.items()}
    return PlayerCounts(1, "Ann", False, hands, {stat: Count() for stat in Stat} | known)


def compare(session: PlayerCounts, usual: PlayerCounts | None) -> SessionProfile:
    return compare_session(7, session, usual, POPULATION, load_config())


USUAL = counts(1000, vpip=(250, 1000), pfr=(200, 1000), aggression=(200, 200))


def test_much_looser_session_is_reported() -> None:
    result = compare(counts(60, vpip=(33, 60), pfr=(12, 60)), USUAL)

    [gap] = result.gaps
    assert (gap.stat, gap.chances) == (Stat.VPIP, 60)
    assert gap.session == pytest.approx(55)
    assert gap.usual == pytest.approx(25.1, abs=0.1)
    assert gap.luck < 0.01
    assert result.summary == "Pendant cette session, ce joueur joue plus de mains que d'habitude."
    assert (result.session_hands, result.session_confidence) == (60, Confidence.LOW)
    # Lissée vers l'habitude du joueur (25 %) et non vers la population (30 %).
    smoothed = result.session_stats[Stat.VPIP].smoothed
    assert smoothed == pytest.approx(100 * (33 + 20 * 0.251) / 80, abs=0.1)


def test_tilt_is_only_a_possibility() -> None:
    looser_and_wilder = counts(60, vpip=(33, 60), pfr=(30, 60))
    assert "tilt possible, à confirmer" in compare(looser_and_wilder, USUAL).summary

    tighter = compare(counts(100, vpip=(5, 100), pfr=(3, 100)), USUAL)
    assert [gap.stat for gap in tighter.gaps] == [Stat.VPIP, Stat.PFR]
    assert "joue moins de mains" in tighter.summary
    assert "tilt" not in tighter.summary


def test_aggression_gap() -> None:
    result = compare(counts(60, vpip=(15, 60), aggression=(28, 4)), USUAL)
    [gap] = result.gaps
    assert (gap.stat, gap.session, gap.chances) == (Stat.AGGRESSION, 7, 32)
    # Habitude : 200/200, lissée vers le rapport 0,5 de la population.
    assert gap.usual == pytest.approx((200 + 20 * 0.5) / 220)

    # Jamais suivi : rapport non calculable, mais l'écart existe.
    assert compare(counts(60, aggression=(30, 0)), USUAL).gaps[0].session is None


@pytest.mark.parametrize(
    ("session", "usual", "reason"),
    [
        # Cinq mains jouées sur cinq ne disent rien.
        (counts(5, vpip=(5, 5), pfr=(5, 5)), USUAL, "Session trop courte"),
        (counts(29, vpip=(29, 29)), USUAL, "Session trop courte"),
        (counts(60, vpip=(33, 60)), counts(99, vpip=(10, 99)), "Habitudes mal connues"),
        (counts(60, vpip=(33, 60)), None, "habitudes sont inconnues"),
        # 33 % au lieu de 25 % : banal sur 60 mains.
        (counts(60, vpip=(20, 60)), USUAL, "Aucun écart notable"),
        # Assez de mains, mais trop peu d'occasions pour cette stat.
        (
            counts(60, c_bet=(9, 9)),
            counts(1000, c_bet=(10, 200)),
            "Aucun écart notable",
        ),
        (
            counts(60, c_bet=(20, 20)),
            counts(1000, c_bet=(2, 49)),
            "Aucun écart notable",
        ),
    ],
)
def test_no_alert(session: PlayerCounts, usual: PlayerCounts | None, reason: str) -> None:
    result = compare(session, usual)
    assert result.gaps == []
    assert reason in result.summary


def test_chance_of_gap() -> None:
    # Habitudes parfaitement connues : loi binomiale. Trois succès sur trois à 50 % : 1/8.
    assert chance_of_gap(3, 3, 1e6, 1e6, above=True) == pytest.approx(1 / 8, abs=1e-4)
    assert chance_of_gap(0, 3, 1e6, 1e6, above=False) == pytest.approx(1 / 8, abs=1e-4)
    assert chance_of_gap(0, 3, 1e6, 1e6, above=True) == pytest.approx(1)
    # Habitudes inconnues (loi uniforme) : chacun des 4 résultats a la même probabilité.
    assert chance_of_gap(3, 3, 1, 1, above=True) == pytest.approx(1 / 4)
    # Jamais vu jusqu'ici : très improbable, mais pas impossible.
    assert 0 < chance_of_gap(3, 3, 0, 100, above=True) < 0.001


def add_session(db: Session, start: datetime) -> PlaySession:
    session = PlaySession(
        site="winamax",
        table_name="Test",
        date_debut=start,
        date_fin=start + timedelta(hours=3),
        stakes="0.01/0.02 EUR",
    )
    db.add(session)
    db.flush()
    return session


def test_session_is_compared_with_the_other_hands(db: Session) -> None:
    table = Table(db)
    usual, today = add_session(db, START), add_session(db, START + timedelta(days=1))

    def play(session: PlaySession, count: int, move: str) -> list[Hand]:
        return [
            table.play(
                f"Cat sb 0.5, Bob bb 1, Ann {move}, Cat fold, Bob fold",
                session=session,
                date=session.date_debut + timedelta(minutes=minute),
            )
            for minute in range(count)
        ]

    play(usual, 120, "fold")
    hands = play(today, 40, "raise 3")
    store_stats(db)
    ann = hands[0].players[2].player_id

    result = session_profile(db, ann, today.id)
    assert (result.session_hands, result.usual.hands) == (40, 120)
    # La session en cours ne compte pas dans les habitudes.
    assert result.usual.stats[Stat.VPIP].made == 0
    assert {gap.stat for gap in result.gaps} == {Stat.VPIP, Stat.PFR}

    # Avant la 6e main, seules 5 mains de la session sont connues : aucune alerte.
    sixth = HandMoment(hands[5].date, hands[5].id)
    early = session_profile(db, ann, today.id, sixth)
    assert (early.session_hands, early.usual.hands, early.gaps) == (5, 120, [])

    # Vue depuis la première session, la seconde n'existe pas encore.
    first_day = HandMoment(START + timedelta(hours=5), 0)
    assert session_profile(db, ann, usual.id, first_day).usual is None
    assert session_profile(db, ann, today.id, first_day) is None
    assert session_profile(db, -1, today.id) is None
