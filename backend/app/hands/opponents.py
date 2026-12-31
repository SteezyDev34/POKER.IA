"""Adversaires : tendances de tous les joueurs réunis, et profils des habitués."""

import enum
from math import sqrt

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Hand
from app.stats.counts import (
    Count,
    HandFilter,
    PlayerCounts,
    Stat,
    count_stats,
    population_counts,
)
from app.stats.profiles import PlayerProfile, ProfileConfig, build_profile, load_config

# Écarts-types couvrant 95 % des cas.
Z_95 = 1.96


class Level(enum.StrEnum):
    """Place de la moyenne des adversaires par rapport aux repères."""

    ABOVE = "above"
    BELOW = "below"
    NORMAL = "normal"
    # La fourchette déborde des repères sans en sortir : impossible de trancher.
    UNCLEAR = "unclear"
    TOO_FEW = "too_few"


class OpponentStat(BaseModel):
    """Valeurs en %, sauf pour l'agressivité, qui est un rapport."""

    stat: Stat
    made: int
    chances: int
    value: float | None
    # Fourchette à 95 %, vide s'il y a trop peu de cas ou de joueurs.
    low: float | None
    high: float | None
    usual_min: float
    usual_max: float
    level: Level
    # Seulement pour une tendance nette.
    meaning: str | None
    advice: str | None


class AverageOpponent(BaseModel):
    """Tous les adversaires réunis, comme s'ils n'étaient qu'un seul joueur."""

    hands: int
    players: int
    stats: list[OpponentStat]


class OpponentsReport(BaseModel):
    average: AverageOpponent
    # Du plus au moins croisé.
    regulars: list[PlayerProfile]
    regular_hands: int
    # Mains du joueur le plus croisé, pour situer le seuil des habitués.
    most_seen_hands: int


def opponents_report(db: Session) -> OpponentsReport:
    config = load_config()
    everyone = count_stats(db)
    population = population_counts(everyone)
    opponents = [player for player in everyone if not player.is_hero]
    regular_hands = config.opponents.regular_hands
    return OpponentsReport(
        average=_average(db, opponents, HandFilter(), config),
        regulars=[
            build_profile(player, population, config)
            for player in opponents
            if player.hands >= regular_hands
        ],
        regular_hands=regular_hands,
        most_seen_hands=max((player.hands for player in opponents), default=0),
    )


def average_opponent(db: Session, hands: HandFilter) -> AverageOpponent:
    """Adversaire moyen sur les mains choisies."""
    opponents = [player for player in count_stats(db, hands) if not player.is_hero]
    return _average(db, opponents, hands, load_config())


def _average(
    db: Session, opponents: list[PlayerCounts], hands: HandFilter, config: ProfileConfig
) -> AverageOpponent:
    return AverageOpponent(
        hands=db.scalar(select(func.count(Hand.id)).where(*hands.conditions())) or 0,
        players=len(opponents),
        stats=[average_stat(stat, opponents, config) for stat in Stat],
    )


def average_stat(stat: Stat, opponents: list[PlayerCounts], config: ProfileConfig) -> OpponentStat:
    ratio = stat is Stat.AGGRESSION
    counts = [player.stats[stat] for player in opponents]
    total = sum(counts, Count())
    # Pour l'agressivité, la fourchette porte sur la part des mises parmi mises et suivis.
    trials = [Count(c.made, c.made + c.chances) if ratio else c for c in counts]
    seen = [count for count in trials if count.chances]

    def to_value(share: float) -> float:
        return share / (1 - share) if ratio else 100 * share

    benchmark = config.opponents.stats[stat]
    low = high = trend = None
    level = Level.TOO_FEW
    if total.chances >= config.min_population and len(seen) >= config.opponents.min_players:
        low, high = map(to_value, average_interval(seen))
        if low > benchmark.max:
            level, trend = Level.ABOVE, benchmark.above
        elif high < benchmark.min:
            level, trend = Level.BELOW, benchmark.below
        elif benchmark.min <= low and high <= benchmark.max:
            level = Level.NORMAL
        else:
            level = Level.UNCLEAR
    return OpponentStat(
        stat=stat,
        made=total.made,
        chances=total.chances,
        value=None if total.value is None else total.value * (1 if ratio else 100),
        low=low,
        high=high,
        usual_min=benchmark.min,
        usual_max=benchmark.max,
        level=level,
        meaning=trend.meaning if trend else None,
        advice=trend.advice if trend else None,
    )


def average_interval(players: list[Count]) -> tuple[float, float]:
    """Fourchette à 95 % de la moyenne, entre 0 et 1, pour au moins deux joueurs.

    Les mains d'un même joueur se ressemblent : 100 mains d'un seul joueur renseignent moins sur
    les autres que 100 mains de 20 joueurs. Le nombre d'occasions est donc réduit d'autant que les
    joueurs diffèrent entre eux, puis sert à un intervalle de Wilson.
    """
    total = sum(players, Count())
    mean = total.made / total.chances
    size = float(total.chances)
    if 0 < mean < 1:
        spread = sum((player.made - mean * player.chances) ** 2 for player in players)
        between = len(players) / (len(players) - 1) * spread
        size /= max(1.0, between / (total.chances * mean * (1 - mean)))
    weight = Z_95**2 / size
    center = (mean + weight / 2) / (1 + weight)
    half = Z_95 * sqrt(mean * (1 - mean) / size + weight / (4 * size)) / (1 + weight)
    return max(0.0, center - half), min(1.0, center + half)
