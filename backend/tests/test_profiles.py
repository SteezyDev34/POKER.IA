import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.stats.__main__ import format_player, format_table
from app.stats.counts import Count, HandFilter, PlayerCounts, Stat, store_stats
from app.stats.profiles import (
    UNDETERMINED,
    Confidence,
    PlayerProfile,
    ProfileConfig,
    build_profile,
    load_config,
    player_profiles,
    smooth,
)
from tests.played_hands import Table

# Population de référence : VPIP 30 %, PFR 18 %, les autres stats à 50 %.
POPULATION = {stat: Count(500, 1000) for stat in Stat} | {
    Stat.VPIP: Count(300, 1000),
    Stat.PFR: Count(180, 1000),
}


def profile(
    hands: int, vpip: int, pfr: int, population: dict[Stat, Count] = POPULATION
) -> PlayerProfile:
    """Profil d'un joueur qui a mis `vpip` fois de l'argent et relancé `pfr` fois."""
    stats = {stat: Count() for stat in Stat} | {
        Stat.VPIP: Count(vpip, hands),
        Stat.PFR: Count(pfr, hands),
    }
    player = PlayerCounts(player_id=1, pseudo="Ann", is_hero=False, hands=hands, stats=stats)
    return build_profile(player, population, load_config())


def test_smoothing() -> None:
    # Sans occasion : la moyenne. À `prior` occasions : à mi-chemin. Ensuite, la vraie valeur.
    assert smooth(Count(), 0.3, 20) == pytest.approx(0.3)
    assert smooth(Count(20, 20), 0.3, 20) == pytest.approx(0.65)
    assert smooth(Count(10_000, 10_000), 0.3, 20) == pytest.approx(1, abs=0.01)


@pytest.mark.parametrize(
    ("vpip", "pfr", "expected"),
    [
        (100, 80, "Nit"),
        (220, 180, "TAG (serré-agressif)"),
        (450, 50, "Calling station"),
        (600, 450, "Maniaque"),
        # Trous dans les règles.
        (160, 120, UNDETERMINED),
        (300, 200, UNDETERMINED),
        # Trop large pour un TAG passif, trop passif pour un maniaque.
        (450, 200, UNDETERMINED),
    ],
)
def test_profiles_on_a_large_sample(vpip: int, pfr: int, expected: str) -> None:
    result = profile(1000, vpip, pfr)
    assert (result.profile, result.confidence) == (expected, Confidence.HIGH)
    assert (result.advice is None) == (expected == UNDETERMINED)


def test_three_hands_do_not_make_a_maniac() -> None:
    result = profile(3, vpip=3, pfr=3)

    assert result.stats[Stat.VPIP].raw == 100
    assert result.stats[Stat.VPIP].smoothed == pytest.approx(39.1, abs=0.1)
    assert (result.hands, result.profile, result.confidence) == (3, UNDETERMINED, Confidence.LOW)


def test_wild_population_does_not_classify_an_unknown_player() -> None:
    wild = POPULATION | {Stat.VPIP: Count(600, 1000), Stat.PFR: Count(450, 1000)}

    assert profile(29, vpip=17, pfr=13, population=wild).profile == UNDETERMINED
    assert profile(30, vpip=18, pfr=14, population=wild).profile == "Maniaque"


@pytest.mark.parametrize(
    ("hands", "expected"),
    [(99, Confidence.LOW), (100, Confidence.MEDIUM), (200, Confidence.HIGH)],
)
def test_confidence_follows_the_sample(hands: int, expected: Confidence) -> None:
    assert profile(hands, hands // 5, hands // 6).confidence == expected


def test_unknown_population_average() -> None:
    tiny = POPULATION | {Stat.FOLD_TO_THREE_BET: Count(1, 1), Stat.VPIP: Count(20, 49)}
    result = profile(1000, vpip=100, pfr=80, population=tiny)

    assert result.stats[Stat.FOLD_TO_THREE_BET].smoothed is None
    # Sans moyenne fiable, la stat ne sert pas au classement.
    assert result.stats[Stat.VPIP].smoothed is None
    assert result.profile == UNDETERMINED


def test_aggression_is_a_ratio() -> None:
    player = PlayerCounts(1, "Ann", False, 10, {s: Count() for s in Stat})
    player.stats[Stat.AGGRESSION] = Count(30, 0)
    aggression = build_profile(player, POPULATION, load_config()).stats[Stat.AGGRESSION]

    # Jamais suivi : brut non calculable, mais (30 + 20 × 0,5) / 20 après lissage.
    assert (aggression.raw, aggression.smoothed) == (None, 2)


@pytest.mark.parametrize(
    "change",
    [
        {"min_hand": 10},
        {"stats": {}},
        {
            "profiles": [
                {"name": "X", "description": "", "advice": "", "rules": {"vpipp": {"min": 1}}}
            ]
        },
        {"profiles": [{"name": "X", "description": "", "advice": "", "rules": {"vpip": {}}}]},
    ],
)
def test_mistakes_in_the_config_are_refused(change: dict) -> None:
    with pytest.raises(ValidationError):
        ProfileConfig.model_validate(load_config().model_dump(exclude_unset=True) | change)


def test_profiles_from_the_database(db: Session) -> None:
    table = Table(db, hero="Hero")
    for _ in range(40):
        table.play("Hero sb 0.5, Bob bb 1, Ann raise 3, Hero fold, Bob fold")
    store_stats(db)
    ann, bob, hero = player_profiles(db)

    # Population : Ann 40/40 et Bob 0/40, soit 50 % de VPIP.
    assert ann.stats[Stat.VPIP].smoothed == pytest.approx(100 * (40 + 10) / 60)
    assert (ann.profile, bob.profile) == ("Maniaque", UNDETERMINED)
    assert hero.is_hero

    # Sur une période vide pour elle, Ann n'apparaît pas.
    assert player_profiles(db, HandFilter(session_id=-1), ann.player_id) == []

    assert "Hero (moi)" in format_table([ann, bob, hero])
    assert "40 main(s), confiance faible" in format_player(ann)
    assert "40/40" in format_player(ann)
