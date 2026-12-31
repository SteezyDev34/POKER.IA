"""Donne un profil à chaque joueur, à partir de stats lissées selon la taille de l'échantillon."""

import enum
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, PositiveInt, model_validator
from sqlalchemy.orm import Session

from app.stats.counts import (
    Count,
    HandFilter,
    PlayerCounts,
    Stat,
    count_stats,
    population_counts,
)

CONFIG_FILE = Path(__file__).with_name("profiles.toml")
UNDETERMINED = "Indéterminé"


class Confidence(enum.StrEnum):
    LOW = "faible"
    MEDIUM = "moyenne"
    HIGH = "élevée"


class _Config(BaseModel):
    # Une faute de frappe dans le fichier doit se voir, pas être ignorée.
    model_config = ConfigDict(extra="forbid", frozen=True)


class Range(_Config):
    min: float | None = None
    max: float | None = None
    above: float | None = None
    below: float | None = None

    @model_validator(mode="after")
    def _not_empty(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("limite manquante : min, max, above ou below")
        return self

    def contains(self, value: float) -> bool:
        return (
            (self.min is None or value >= self.min)
            and (self.max is None or value <= self.max)
            and (self.above is None or value > self.above)
            and (self.below is None or value < self.below)
        )


class ProfileRule(_Config):
    name: str
    # Le style lui-même, puis comment jouer contre lui.
    description: str
    advice: str
    rules: dict[Stat, Range] = Field(min_length=1)


class StatSettings(_Config):
    prior: PositiveFloat
    medium: PositiveInt
    high: PositiveInt


class SessionSettings(_Config):
    min_hands: PositiveInt
    min_chances: PositiveInt
    min_usual_hands: PositiveInt
    min_usual_chances: PositiveInt
    max_luck: float = Field(gt=0, lt=100)
    min_gap: PositiveFloat


class Trend(_Config):
    # Ce que veut dire l'écart, puis comment en profiter.
    meaning: str
    advice: str


class Benchmark(_Config):
    min: PositiveFloat
    max: PositiveFloat
    above: Trend
    below: Trend


class OpponentSettings(_Config):
    regular_hands: PositiveInt
    min_players: PositiveInt
    stats: dict[Stat, Benchmark]


class ProfileConfig(_Config):
    min_hands: PositiveInt
    min_population: PositiveInt
    session: SessionSettings
    opponents: OpponentSettings
    stats: dict[Stat, StatSettings]
    profiles: list[ProfileRule]

    @model_validator(mode="after")
    def _all_stats(self) -> Self:
        if missing := set(Stat) - (set(self.stats) & set(self.opponents.stats)):
            raise ValueError(f"réglages manquants : {', '.join(sorted(missing))}")
        return self


@lru_cache
def load_config(path: Path = CONFIG_FILE) -> ProfileConfig:
    return ProfileConfig.model_validate(tomllib.loads(path.read_text(encoding="utf-8")))


@dataclass(frozen=True)
class ProfileStat:
    """Valeurs en %, sauf pour l'agressivité, qui est un rapport."""

    made: int
    chances: int
    # None : non calculable, faute d'occasions.
    raw: float | None
    # None : trop peu d'occasions dans toute la base pour connaître la moyenne.
    smoothed: float | None
    confidence: Confidence


@dataclass(frozen=True)
class PlayerProfile:
    player_id: int
    pseudo: str
    is_hero: bool
    hands: int
    profile: str
    advice: str | None
    confidence: Confidence
    stats: dict[Stat, ProfileStat]


def smooth(count: Count, mean: float, prior: float) -> float:
    """Rapproche la valeur de la moyenne, d'autant plus que les occasions sont rares."""
    return (count.made + prior * mean) / (count.chances + prior)


def population_mean(
    stat: Stat, population: dict[Stat, Count], config: ProfileConfig
) -> float | None:
    """Moyenne des adversaires, ou None si elle repose sur trop peu d'occasions."""
    count = population[stat]
    return count.value if count.chances >= config.min_population else None


def build_stat(stat: Stat, count: Count, mean: float | None, config: ProfileConfig) -> ProfileStat:
    """Stat lissée vers `mean`, qui est une proportion (ou un rapport pour l'agressivité)."""
    settings = config.stats[stat]
    scale = 1 if stat is Stat.AGGRESSION else 100
    return ProfileStat(
        made=count.made,
        chances=count.chances,
        raw=None if count.value is None else count.value * scale,
        smoothed=None if mean is None else smooth(count, mean, settings.prior) * scale,
        confidence=confidence_level(count.chances, settings),
    )


def build_profile(
    player: PlayerCounts, population: dict[Stat, Count], config: ProfileConfig
) -> PlayerProfile:
    stats = {
        stat: build_stat(stat, count, population_mean(stat, population, config), config)
        for stat, count in player.stats.items()
    }

    # Avec trop peu de mains, les stats lissées décrivent la population et non le joueur.
    rule = _find_rule(stats, config) if player.hands >= config.min_hands else None
    # Un « Indéterminé » vaut ce que valent les stats de toutes les règles essayées.
    used = {stat for tried in ([rule] if rule else config.profiles) for stat in tried.rules}
    levels = list(Confidence)
    return PlayerProfile(
        player_id=player.player_id,
        pseudo=player.pseudo,
        is_hero=player.is_hero,
        hands=player.hands,
        profile=rule.name if rule else UNDETERMINED,
        advice=rule.advice if rule else None,
        confidence=min(
            (stats[stat].confidence for stat in used), key=levels.index, default=Confidence.LOW
        ),
        stats=stats,
    )


def confidence_level(chances: int, settings: StatSettings) -> Confidence:
    if chances >= settings.high:
        return Confidence.HIGH
    return Confidence.MEDIUM if chances >= settings.medium else Confidence.LOW


def _find_rule(stats: dict[Stat, ProfileStat], config: ProfileConfig) -> ProfileRule | None:
    def matches(rule: ProfileRule) -> bool:
        values = ((stats[stat].smoothed, limits) for stat, limits in rule.rules.items())
        return all(value is not None and limits.contains(value) for value, limits in values)

    return next((rule for rule in config.profiles if matches(rule)), None)


def player_profiles(
    db: Session, hands: HandFilter | None = None, player_id: int | None = None
) -> list[PlayerProfile]:
    """Profils sur les mains choisies. La moyenne de référence vient toujours de toute la base."""
    config = load_config()
    everyone = count_stats(db)
    population = population_counts(everyone)
    if hands is None or hands == HandFilter():
        players = [p for p in everyone if player_id in (None, p.player_id)]
    else:
        players = count_stats(db, hands, player_id)
    return [build_profile(player, population, config) for player in players]
