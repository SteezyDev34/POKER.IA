"""Ranges préflop de référence, lues dans ranges.json.

Ce fichier peut être remplacé sans toucher au code. Chaque ligne donne les mains d'une action pour
une position ; `versus` est la position du joueur qui a déjà relancé, ou null si personne ne l'a
fait. `percent` est la part des mains annoncée par la source : elle est comparée aux mains lues,
pour repérer une erreur de recopie.
"""

import enum
from functools import lru_cache
from pathlib import Path
from typing import Self

import eval7
from pydantic import BaseModel, ConfigDict, PositiveFloat, PositiveInt, model_validator

from app.equity.service import RANKS, parse_range

RANGES_FILE = Path(__file__).with_name("ranges.json")
ALL_COMBOS = 1326
# Les sources arrondissent au dixième.
MAX_PERCENT_GAP = 0.1


class RangePosition(enum.StrEnum):
    UTG = "UTG"
    HJ = "HJ"
    CO = "CO"
    BTN = "BTN"
    SB = "SB"
    BB = "BB"


class RangeAction(enum.StrEnum):
    OPEN = "open"
    CALL = "call"
    THREE_BET = "3bet"
    # Suivre ou sur-relancer, quand la source ne sépare pas les deux.
    DEFEND = "defend"


class RangeSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    url: str
    note: str


class StoredRange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: str
    players: PositiveInt
    stack_bb: PositiveInt
    position: RangePosition
    versus: RangePosition | None
    action: RangeAction
    # Taille totale de la relance, ou null pour un suivi.
    size_bb: PositiveFloat | None
    range: str
    percent: PositiveFloat
    source: str


class RangeFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Vrai tant que les ranges ne viennent pas des formations de l'utilisateur.
    provisional: bool
    sources: dict[str, RangeSource]
    ranges: list[StoredRange]

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        seen: set[tuple[str, int, int, str, str | None, str]] = set()
        for item in self.ranges:
            spot = (item.format, item.players, item.stack_bb, item.position, item.versus)
            name = f"{item.position} {item.action} contre {item.versus}"
            if item.source not in self.sources:
                raise ValueError(f"{name} : source inconnue « {item.source} »")
            combos = parse_range(item.range)
            percent = 100 * len(combos) / ALL_COMBOS
            if abs(percent - item.percent) > MAX_PERCENT_GAP:
                raise ValueError(f"{name} : {percent:.1f} % des mains au lieu de {item.percent} %")
            for hand in {hand_name(combo) for combo in combos}:
                if (*spot, hand) in seen:
                    raise ValueError(f"{name} : {hand} a déjà une action")
                seen.add((*spot, hand))
        return self


class RangeChart(BaseModel):
    """Une action dans une situation, avec ses mains telles qu'elles s'écrivent dans la grille."""

    players: int
    stack_bb: int
    position: RangePosition
    versus: RangePosition | None
    action: RangeAction
    size_bb: float | None
    range: str
    percent: float
    hands: list[str]
    source: RangeSource


class RangeBook(BaseModel):
    provisional: bool
    charts: list[RangeChart]


def hand_name(combo: tuple[eval7.Card, eval7.Card]) -> str:
    """Case de la grille : « AA », « AKs » (même couleur) ou « AKo » (couleurs différentes)."""
    high, low = sorted(map(str, combo), key=lambda card: RANKS.index(card[0]), reverse=True)
    if high[0] == low[0]:
        return high[0] + low[0]
    return high[0] + low[0] + ("s" if high[1] == low[1] else "o")


@lru_cache
def range_book() -> RangeBook:
    stored = RangeFile.model_validate_json(RANGES_FILE.read_text(encoding="utf-8"))
    return RangeBook(
        provisional=stored.provisional,
        charts=[
            RangeChart(
                **item.model_dump(exclude={"format", "source"}),
                hands=sorted({hand_name(combo) for combo in parse_range(item.range)}),
                source=stored.sources[item.source],
            )
            for item in stored.ranges
        ],
    )
