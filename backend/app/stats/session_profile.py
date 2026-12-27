"""Compare le jeu d'un joueur pendant une session avec ses habitudes, vues dans ses autres sessions.

Une session compte peu de mains : un écart n'est signalé que si le hasard l'explique mal.
"""

from dataclasses import dataclass
from math import exp, lgamma

from sqlalchemy.orm import Session

from app.stats.counts import (
    Count,
    HandFilter,
    HandMoment,
    PlayerCounts,
    Stat,
    count_stats,
    population_counts,
)
from app.stats.profiles import (
    Confidence,
    PlayerProfile,
    ProfileConfig,
    ProfileStat,
    build_profile,
    build_stat,
    confidence_level,
    load_config,
    population_mean,
    smooth,
)

# Ce que veut dire un écart vers le haut, puis vers le bas.
MEANINGS = {
    Stat.VPIP: ("joue plus de mains que d'habitude", "joue moins de mains que d'habitude"),
    Stat.PFR: (
        "relance plus souvent préflop que d'habitude",
        "relance moins souvent préflop que d'habitude",
    ),
    Stat.THREE_BET: (
        "surrelance plus souvent préflop que d'habitude",
        "surrelance moins souvent préflop que d'habitude",
    ),
    Stat.FOLD_TO_THREE_BET: (
        "se couche plus souvent que d'habitude face à une surrelance",
        "se couche moins souvent que d'habitude face à une surrelance",
    ),
    Stat.C_BET: (
        "fait plus de c-bets que d'habitude",
        "fait moins de c-bets que d'habitude",
    ),
    Stat.FOLD_TO_C_BET: (
        "se couche plus souvent que d'habitude face à une c-bet",
        "se couche moins souvent que d'habitude face à une c-bet",
    ),
    Stat.AGGRESSION: (
        "est plus agressif que d'habitude après le flop",
        "est plus passif que d'habitude après le flop",
    ),
    Stat.WTSD: (
        "va plus souvent à l'abattage que d'habitude",
        "va moins souvent à l'abattage que d'habitude",
    ),
}
TILT = (
    "Plus large et plus agressif que d'habitude : tilt possible, à confirmer. Une table avec "
    "moins de joueurs ou une série de bonnes cartes peut aussi l'expliquer."
)


@dataclass(frozen=True)
class Gap:
    """Écart notable entre la session et les habitudes."""

    stat: Stat
    meaning: str
    # En %, sauf pour l'agressivité, qui est un rapport. La session est vide si non calculable.
    session: float | None
    usual: float
    # Occasions dans la session.
    chances: int
    # Part des sessions, en %, où le hasard seul donnerait un écart au moins aussi grand.
    luck: float


@dataclass(frozen=True)
class SessionProfile:
    player_id: int
    pseudo: str
    is_hero: bool
    session_id: int
    session_hands: int
    # Selon le nombre de mains dans la session.
    session_confidence: Confidence
    # Lissées vers les habitudes du joueur ou, s'il n'a pas d'autre main, vers la population.
    session_stats: dict[Stat, ProfileStat]
    # Toutes ses mains hors de cette session. None : il n'en a pas.
    usual: PlayerProfile | None
    gaps: list[Gap]
    # Ce qu'il faut retenir, y compris pourquoi rien n'est signalé.
    summary: str


def session_profile(
    db: Session, player_id: int, session_id: int, before: HandMoment | None = None
) -> SessionProfile | None:
    """Session d'un joueur face à ses habitudes, ou None s'il n'y a pas de main.

    Avec `before`, ne compte que les mains jouées avant ce moment, dans la session comme ailleurs.
    La moyenne de la population vient toujours de toute la base.
    """
    in_session = count_stats(db, HandFilter(session_id=session_id, before=before), player_id)
    if not in_session:
        return None
    elsewhere = HandFilter(except_session_id=session_id, before=before)
    usual = count_stats(db, elsewhere, player_id)
    population = population_counts(count_stats(db))
    return compare_session(
        session_id, in_session[0], usual[0] if usual else None, population, load_config()
    )


def compare_session(
    session_id: int,
    session: PlayerCounts,
    usual: PlayerCounts | None,
    population: dict[Stat, Count],
    config: ProfileConfig,
) -> SessionProfile:
    # Valeur attendue de chaque stat : l'habitude du joueur, elle-même lissée vers la population.
    expected = {}
    for stat in Stat:
        mean = population_mean(stat, population, config)
        if mean is not None and usual is not None:
            mean = smooth(usual.stats[stat], mean, config.stats[stat].prior)
        expected[stat] = mean

    limits = config.session
    gaps: list[Gap] = []
    if usual is None:
        summary = "Aucune main de ce joueur hors de cette session : ses habitudes sont inconnues."
    elif session.hands < limits.min_hands:
        summary = (
            f"Session trop courte pour comparer : {session.hands} main(s), "
            f"il en faut au moins {limits.min_hands}."
        )
    elif usual.hands < limits.min_usual_hands:
        summary = (
            f"Habitudes mal connues : {usual.hands} main(s) hors de cette session, "
            f"il en faut au moins {limits.min_usual_hands}."
        )
    else:
        for stat in Stat:
            gap = _find_gap(stat, session.stats[stat], usual.stats[stat], population, config)
            if gap is not None:
                gaps.append(gap)
        summary = _summarize(gaps)

    return SessionProfile(
        player_id=session.player_id,
        pseudo=session.pseudo,
        is_hero=session.is_hero,
        session_id=session_id,
        session_hands=session.hands,
        session_confidence=confidence_level(session.hands, config.stats[Stat.VPIP]),
        session_stats={
            stat: build_stat(stat, session.stats[stat], expected[stat], config) for stat in Stat
        },
        usual=None if usual is None else build_profile(usual, population, config),
        gaps=gaps,
        summary=summary,
    )


def _find_gap(
    stat: Stat,
    session: Count,
    usual: Count,
    population: dict[Stat, Count],
    config: ProfileConfig,
) -> Gap | None:
    mean = population_mean(stat, population, config)
    limits = config.session
    trials = _trials(stat, session)
    if (
        mean is None
        or trials < limits.min_chances
        or _trials(stat, usual) < limits.min_usual_chances
    ):
        return None

    prior = config.stats[stat].prior
    habit = smooth(usual, mean, prior)
    difference = 100 * (_proportion(stat, smooth(session, habit, prior)) - _proportion(stat, habit))
    if abs(difference) < limits.min_gap:
        return None

    # Réussites et échecs habituels, lissage compris.
    made = usual.made + prior * mean
    missed = usual.chances + prior - (0 if stat is Stat.AGGRESSION else made)
    luck = 100 * chance_of_gap(session.made, trials, made, missed, above=difference > 0)
    if luck > limits.max_luck:
        return None

    scale = 1 if stat is Stat.AGGRESSION else 100
    return Gap(
        stat=stat,
        meaning=MEANINGS[stat][0 if difference > 0 else 1],
        session=None if session.value is None else session.value * scale,
        usual=habit * scale,
        chances=trials,
        luck=luck,
    )


def _trials(stat: Stat, count: Count) -> int:
    """Occasions. Pour l'agressivité : toutes les mises, relances et suivis."""
    return count.made + count.chances if stat is Stat.AGGRESSION else count.chances


def _proportion(stat: Stat, value: float) -> float:
    """Ramène l'agressivité, un rapport, à une part entre 0 et 1."""
    return value / (1 + value) if stat is Stat.AGGRESSION else value


def chance_of_gap(
    made: int, trials: int, usual_made: float, usual_missed: float, above: bool
) -> float:
    """Probabilité d'obtenir au moins (ou au plus) `made` réussites sans changement de jeu.

    Loi bêta-binomiale : elle tient compte du hasard de la session et de ce qu'on ignore encore
    des habitudes du joueur.
    """
    # Une stat toujours ou jamais réussie jusqu'ici n'est pas pour autant certaine.
    a, b = max(usual_made, 0.5), max(usual_missed, 0.5)

    def log_beta(x: float, y: float) -> float:
        return lgamma(x) + lgamma(y) - lgamma(x + y)

    def probability(k: int) -> float:
        ways = lgamma(trials + 1) - lgamma(k + 1) - lgamma(trials - k + 1)
        return exp(ways + log_beta(k + a, trials - k + b) - log_beta(a, b))

    outcomes = range(made, trials + 1) if above else range(made + 1)
    return min(sum(map(probability, outcomes)), 1.0)


def _summarize(gaps: list[Gap]) -> str:
    if not gaps:
        return "Aucun écart notable avec ses habitudes."
    summary = f"Pendant cette session, ce joueur {', '.join(gap.meaning for gap in gaps)}."
    higher = {gap.stat for gap in gaps if gap.meaning == MEANINGS[gap.stat][0]}
    if Stat.VPIP in higher and higher & {Stat.PFR, Stat.THREE_BET, Stat.AGGRESSION}:
        summary += f" {TILT}"
    return summary
