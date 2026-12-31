"""Tableau de bord du héros : résultat, stats et style de jeu."""

from math import sqrt

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Hand, HandPlayer
from app.stats.counts import (
    Count,
    HandFilter,
    PlayerCounts,
    Stat,
    count_stats,
    population_counts,
)
from app.stats.profiles import PlayerProfile, ProfileRule, build_profile, load_config

# Écarts-types couvrant 95 % des cas.
MARGIN_95 = 1.96


class MoneyResult(BaseModel):
    currency: str
    amount: float


class HeroDashboard(BaseModel):
    """Ne compte que les mains où le joueur est le héros, tous pseudos confondus."""

    sessions: int
    result_bb: float
    # Un montant par devise jouée.
    money: list[MoneyResult]
    # Gain moyen pour 100 mains, et marge d'erreur à 95 %, vide avec une seule main.
    bb_per_100: float
    bb_per_100_margin: float | None
    # Contient le nombre de mains, les stats et le style.
    profile: PlayerProfile
    # Styles possibles, dans l'ordre où ils sont essayés, et mains nécessaires pour en donner un.
    styles: list[ProfileRule]
    min_hands: int


def hero_dashboard(db: Session, hands: HandFilter | None = None) -> HeroDashboard | None:
    """Tableau de bord sur les mains choisies, ou None si le héros n'en a joué aucune.

    La moyenne de référence du style vient toujours de toute la base.
    """
    hands = hands or HandFilter()
    names = count_stats(db, hands, hero_only=True)
    if not names:
        return None

    config = load_config()
    player = PlayerCounts(
        # Pseudo le plus joué.
        player_id=names[0].player_id,
        pseudo=names[0].pseudo,
        is_hero=True,
        hands=sum(name.hands for name in names),
        stats={stat: sum((name.stats[stat] for name in names), Count()) for stat in Stat},
    )

    hero_hands = (
        select(
            Hand.session_id, Hand.devise, HandPlayer.gain_bb, HandPlayer.gain_bb * Hand.big_blind
        )
        .join(HandPlayer, HandPlayer.hand_id == Hand.id)
        .where(HandPlayer.est_heros, *hands.conditions())
        .subquery()
    )
    session_id, currency, gain_bb, gain = hero_hands.c
    sessions, result_bb, deviation = db.execute(
        select(func.count(session_id.distinct()), func.sum(gain_bb), func.stddev_samp(gain_bb))
    ).one()
    money = db.execute(select(currency, func.sum(gain)).group_by(currency).order_by(currency))

    return HeroDashboard(
        sessions=sessions,
        result_bb=result_bb,
        money=[MoneyResult(currency=name, amount=amount) for name, amount in money],
        bb_per_100=100 * result_bb / player.hands,
        bb_per_100_margin=(
            None if deviation is None else 100 * MARGIN_95 * float(deviation) / sqrt(player.hands)
        ),
        profile=build_profile(player, population_counts(count_stats(db)), config),
        styles=config.profiles,
        min_hands=config.min_hands,
    )
