"""Compte, pour chaque joueur, les réussites et les occasions de chaque stat.

Le détail est enregistré par main dans `hand_stats`, pour filtrer ensuite par période ou session
sans relire toutes les actions. Après un changement de définition : `recompute_stats`.
"""

import enum
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Self

from sqlalchemy import ColumnElement, and_, delete, func, select, text, tuple_
from sqlalchemy.orm import Session

from app.db.models import Hand, HandPlayer, HandStats, Player


class Stat(enum.StrEnum):
    VPIP = "vpip"
    PFR = "pfr"
    THREE_BET = "three_bet"
    FOLD_TO_THREE_BET = "fold_to_three_bet"
    C_BET = "c_bet"
    FOLD_TO_C_BET = "fold_to_c_bet"
    # Rapport (mises + relances) / suivis après le flop, et non une fréquence.
    AGGRESSION = "aggression"
    WTSD = "wtsd"


@dataclass(frozen=True)
class Count:
    """Réussites et occasions. Pour l'agressivité : mises et relances, puis suivis."""

    made: int = 0
    chances: int = 0

    @property
    def value(self) -> float | None:
        """Rapport brut, ou None s'il n'est pas calculable."""
        return self.made / self.chances if self.chances else None

    def __add__(self, other: "Count") -> "Count":
        return Count(self.made + other.made, self.chances + other.chances)


@dataclass(frozen=True)
class PlayerCounts:
    player_id: int
    pseudo: str
    is_hero: bool
    # Mains où le joueur a reçu des cartes.
    hands: int
    stats: dict[Stat, Count]


@dataclass(frozen=True)
class HandMoment:
    """Place d'une main dans le temps. L'identifiant départage deux mains de la même seconde."""

    date: datetime
    hand_id: int


@dataclass(frozen=True)
class HandFilter:
    """Mains à prendre en compte. Sans critère : toutes."""

    session_id: int | None = None
    except_session_id: int | None = None
    # Seulement les mains jouées avant celle-ci, elle-même exclue.
    before: HandMoment | None = None
    # Dates avec fuseau : `since` compris, `until` exclu.
    since: datetime | None = None
    until: datetime | None = None

    @classmethod
    def for_days(
        cls, session_id: int | None = None, first: date | None = None, last: date | None = None
    ) -> Self:
        """Du premier au dernier jour compris, à l'heure de l'ordinateur."""

        def midnight(day: date) -> datetime:
            return datetime.combine(day, time()).astimezone()

        return cls(
            session_id=session_id,
            since=midnight(first) if first else None,
            until=midnight(last + timedelta(days=1)) if last else None,
        )

    def conditions(self) -> list[ColumnElement[bool]]:
        """Conditions SQL sur la table des mains."""
        conditions = []
        if self.session_id is not None:
            conditions.append(Hand.session_id == self.session_id)
        if self.except_session_id is not None:
            conditions.append(Hand.session_id.is_distinct_from(self.except_session_id))
        if self.before is not None:
            moment = tuple_(self.before.date, self.before.hand_id)
            conditions.append(tuple_(Hand.date, Hand.id) < moment)
        if self.since is not None:
            conditions.append(Hand.date >= self.since)
        if self.until is not None:
            conditions.append(Hand.date < self.until)
        return conditions


# Une ligne par joueur et par main, pour les mains qui n'en ont pas encore.
# `raises`, `inactive`, `highest`, `own_bet` et `invested` : situation juste avant l'action.
STORE_SQL = """
INSERT INTO hand_stats (hand_id, player_id, {columns})
WITH selected AS (
    SELECT h.id, h.board FROM hands h
    WHERE NOT EXISTS (SELECT 1 FROM hand_stats s WHERE s.hand_id = h.id)
),
seats AS (
    SELECT hp.hand_id, hp.player_id, hp.stack_bb, s.board,
           count(*) OVER (PARTITION BY hp.hand_id) AS players
    FROM hand_players hp JOIN selected s ON s.id = hp.hand_id
),
moves AS (
    SELECT a.hand_id, a.player_id, a.street, a.ordre, a.type,
           a.type IN ('bet', 'raise') AS aggressive,
           a.type IN ('fold', 'check', 'call', 'bet', 'raise') AS decision,
           count(*) FILTER (WHERE a.type IN ('bet', 'raise')) OVER street_before AS raises,
           count(*) FILTER (WHERE a.type = 'fold' OR a.all_in) OVER hand_before AS inactive,
           coalesce(max(a.mise_totale_bb) OVER street_before, 0) AS highest,
           coalesce(max(a.mise_totale_bb) OVER own_street_before, 0) AS own_bet,
           coalesce(sum(a.montant_bb) OVER own_hand_before, 0) AS invested
    FROM actions a JOIN selected s ON s.id = a.hand_id
    WINDOW
        hand_before AS (PARTITION BY a.hand_id ORDER BY a.ordre
            ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING),
        street_before AS (PARTITION BY a.hand_id, a.street ORDER BY a.ordre
            ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING),
        own_hand_before AS (PARTITION BY a.hand_id, a.player_id ORDER BY a.ordre
            ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING),
        own_street_before AS (PARTITION BY a.hand_id, a.player_id, a.street ORDER BY a.ordre
            ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING)
),
raisers AS (
    SELECT hand_id,
           (array_agg(player_id ORDER BY ordre))[1] AS opener,
           (array_agg(player_id ORDER BY ordre DESC))[1] AS last_raiser
    FROM moves WHERE street = 'preflop' AND aggressive GROUP BY hand_id
),
c_bets AS (
    -- Première mise du flop, si elle vient du dernier relanceur préflop.
    SELECT m.hand_id, m.player_id
    FROM moves m JOIN raisers r ON r.hand_id = m.hand_id AND r.last_raiser = m.player_id
    WHERE m.street = 'flop' AND m.aggressive AND m.raises = 0
),
survivors AS (
    SELECT hand_id, max(players) - count(*) FILTER (WHERE type = 'fold') AS remaining
    FROM moves JOIN seats USING (hand_id, player_id) GROUP BY hand_id
),
situations AS (
    SELECT s.hand_id, s.player_id, s.board, v.remaining, c.player_id AS c_bettor,
           m.type, m.street, m.aggressive, m.decision, m.raises,
           m.street = 'preflop' AND m.decision AS preflop,
           -- Occasion de 3-bet : une seule relance, faite par un autre, et de quoi surrelancer.
           -- Le joueur doit avoir plus que le montant à payer (0.01 bb absorbe les arrondis) et
           -- au moins un adversaire doit encore avoir des jetons à jouer.
           m.street = 'preflop' AND m.decision AND m.raises = 1 AND r.opener <> s.player_id
               AND s.stack_bb - m.invested > m.highest - m.own_bet + 0.01
               AND s.players - m.inactive > 1 AS can_three_bet,
           m.street = 'preflop' AND m.decision AND m.raises = 2 AND r.opener = s.player_id
               AS faces_three_bet,
           m.street = 'flop' AND m.raises = 0 AND r.last_raiser = s.player_id AS can_c_bet,
           m.street = 'flop' AND m.raises = 1 AND c.player_id <> s.player_id AS faces_c_bet
    FROM seats s
    JOIN survivors v ON v.hand_id = s.hand_id
    LEFT JOIN moves m ON m.hand_id = s.hand_id AND m.player_id = s.player_id
    LEFT JOIN raisers r ON r.hand_id = s.hand_id
    LEFT JOIN c_bets c ON c.hand_id = s.hand_id
),
per_hand AS (
    SELECT hand_id, player_id,
           coalesce(bool_or(preflop), false) AS decided,
           coalesce(bool_or(preflop AND type IN ('call', 'bet', 'raise')), false) AS vpip,
           coalesce(bool_or(preflop AND aggressive), false) AS pfr,
           coalesce(bool_or(can_three_bet), false) AS three_bet_chance,
           coalesce(bool_or(can_three_bet AND aggressive), false) AS three_bet,
           coalesce(bool_or(faces_three_bet), false) AS fold_to_three_bet_chance,
           coalesce(bool_or(faces_three_bet AND type = 'fold'), false) AS fold_to_three_bet,
           coalesce(bool_or(can_c_bet), false) AS c_bet_chance,
           coalesce(bool_or(can_c_bet AND aggressive), false) AS c_bet,
           coalesce(bool_or(faces_c_bet), false) AS fold_to_c_bet_chance,
           coalesce(bool_or(faces_c_bet AND type = 'fold'), false) AS fold_to_c_bet,
           count(*) FILTER (WHERE street <> 'preflop' AND aggressive) AS aggression,
           count(*) FILTER (WHERE street <> 'preflop' AND type = 'call') AS aggression_chance,
           board <> '' AND NOT coalesce(bool_or(street = 'preflop' AND type = 'fold'), false)
               AS wtsd_chance,
           -- Abattage : board complet et au moins deux joueurs non couchés.
           length(board) = 14 AND remaining > 1 AND NOT coalesce(bool_or(type = 'fold'), false)
               AS wtsd
    FROM situations
    GROUP BY hand_id, player_id, board, remaining
)
SELECT hand_id, player_id,
       vpip::int, decided::int,
       pfr::int, decided::int,
       three_bet::int, three_bet_chance::int,
       fold_to_three_bet::int, fold_to_three_bet_chance::int,
       c_bet::int, c_bet_chance::int,
       fold_to_c_bet::int, fold_to_c_bet_chance::int,
       aggression, aggression_chance,
       wtsd::int, wtsd_chance::int
FROM per_hand
"""


def store_stats(db: Session) -> None:
    """Enregistre les stats des mains qui n'en ont pas encore."""
    db.flush()
    # Même ordre que le SELECT final : celui de `Stat`, réussites puis occasions.
    columns = ", ".join(f"{stat}_made, {stat}_chances" for stat in Stat)
    db.execute(text(STORE_SQL.format(columns=columns)))


def recompute_stats(db: Session) -> None:
    """Refait les stats de toutes les mains."""
    db.execute(delete(HandStats))
    store_stats(db)


def count_stats(
    db: Session,
    hands: HandFilter | None = None,
    player_id: int | None = None,
    hero_only: bool = False,
) -> list[PlayerCounts]:
    """Stats de chaque joueur vu dans les mains choisies, du plus au moins observé.

    `hero_only` ne garde que les mains où le joueur est le héros.
    """
    hands = hands or HandFilter()
    is_hero = func.bool_or(HandPlayer.est_heros).label("is_hero")
    hand_count = func.count().label("hands")
    totals = [
        func.sum(getattr(HandStats, f"{stat}_{part}")).label(f"{stat}_{part}")
        for stat in Stat
        for part in ("made", "chances")
    ]
    query = (
        select(Player.id, Player.pseudo, is_hero, hand_count, *totals)
        .join(HandStats, HandStats.player_id == Player.id)
        .join(
            HandPlayer,
            and_(
                HandPlayer.hand_id == HandStats.hand_id,
                HandPlayer.player_id == HandStats.player_id,
            ),
        )
        .join(Hand, Hand.id == HandStats.hand_id)
        .group_by(Player.id)
        .order_by(hand_count.desc(), Player.pseudo)
    )
    if player_id is not None:
        query = query.where(Player.id == player_id)
    if hero_only:
        query = query.where(HandPlayer.est_heros)
    query = query.where(*hands.conditions())
    return [
        PlayerCounts(
            player_id=row["id"],
            pseudo=row["pseudo"],
            is_hero=row["is_hero"],
            hands=row["hands"],
            stats={stat: Count(row[f"{stat}_made"], row[f"{stat}_chances"]) for stat in Stat},
        )
        for row in db.execute(query).mappings()
    ]


def population_counts(players: Iterable[PlayerCounts]) -> dict[Stat, Count]:
    """Total des adversaires. Le héros, présent dans toutes les mains, fausserait la moyenne."""
    opponents = [player for player in players if not player.is_hero]
    return {stat: sum((p.stats[stat] for p in opponents), Count()) for stat in Stat}
