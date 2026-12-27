from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.db.models import HandStats, PlaySession
from app.stats.counts import (
    Count,
    HandFilter,
    PlayerCounts,
    Stat,
    count_stats,
    population_counts,
    recompute_stats,
    store_stats,
)
from tests.played_hands import Table

BLINDS = "Ann sb 0.5, Bob bb 1"


@pytest.fixture
def table(db: Session) -> Table:
    return Table(db, hero="Hero")


def counts(db: Session, name: str, hands: HandFilter | None = None) -> PlayerCounts:
    store_stats(db)
    return next(player for player in count_stats(db, hands) if player.pseudo == name)


def pair(db: Session, name: str, stat: Stat) -> tuple[int, int]:
    count = counts(db, name).stats[stat]
    return count.made, count.chances


# Vingt mains de Hero. Le commentaire donne ce que chacune ajoute à ses stats.
TWENTY_HANDS = [
    # 1. Couché sans relance avant lui : aucune occasion de 3-bet.
    [f"{BLINDS}, Hero fold, Ann fold"],
    # 2. Relance que personne ne suit : VPIP, PFR.
    [f"{BLINDS}, Hero raise 3, Ann fold, Bob fold"],
    # 3. Relance, c-bet, adversaire couché : VPIP, PFR, c-bet, 1 mise.
    [f"{BLINDS}, Hero raise 3, Ann fold, Bob call 2", "Bob check, Hero bet 4, Bob fold"],
    # 4. Relance puis check au flop : c-bet manquée. Il se couche au turn.
    [
        f"{BLINDS}, Hero raise 3, Ann fold, Bob call 2",
        "Bob check, Hero check",
        "Bob bet 4, Hero fold",
    ],
    # 5. Bob mise le premier au flop : pas d'occasion de c-bet. 1 suivi, abattage.
    [
        f"{BLINDS}, Hero raise 3, Ann fold, Bob call 2",
        "Bob bet 3, Hero call 3",
        "Bob check, Hero check",
        "Bob check, Hero check",
    ],
    # 6. Couché face à une relance : occasion de 3-bet manquée.
    [f"{BLINDS}, Cat raise 3, Hero fold, Ann fold, Bob fold"],
    # 7. 3-bet que personne ne suit : VPIP, PFR, 3-bet.
    [f"{BLINDS}, Cat raise 3, Hero raise 9, Ann fold, Bob fold, Cat fold"],
    # 8. 3-bet suivi, c-bet, adversaire couché : dernier relanceur, c'est lui qui a la c-bet.
    [
        f"{BLINDS}, Cat raise 3, Hero raise 9, Ann fold, Bob fold, Cat call 6",
        "Cat check, Hero bet 8, Cat fold",
    ],
    # 9. Suit une relance (occasion de 3-bet), puis abandonne face à la c-bet.
    [
        f"{BLINDS}, Cat raise 3, Hero call 3, Ann fold, Bob fold",
        "Cat bet 4, Hero fold",
    ],
    # 10. Même début, mais il suit la c-bet et va à l'abattage : 1 suivi.
    [
        f"{BLINDS}, Cat raise 3, Hero call 3, Ann fold, Bob fold",
        "Cat bet 4, Hero call 4",
        "Cat check, Hero check",
        "Cat check, Hero check",
    ],
    # 11. Il relance la c-bet : 1 relance.
    [
        f"{BLINDS}, Cat raise 3, Hero call 3, Ann fold, Bob fold",
        "Cat bet 4, Hero raise 12, Cat fold",
    ],
    # 12. Il relance et abandonne face au 3-bet.
    [f"{BLINDS}, Hero raise 3, Ann fold, Bob raise 9, Hero fold"],
    # 13. Il relance et suit le 3-bet. Bob check : pas de c-bet. Hero mise : 1 mise.
    [
        f"{BLINDS}, Hero raise 3, Ann fold, Bob raise 9, Hero call 7",
        "Bob check, Hero bet 10, Bob fold",
    ],
    # 14. Deux relances avant lui : ni 3-bet (ce serait un 4-bet), ni abandon face à un 3-bet.
    [f"{BLINDS}, Cat raise 3, Dan raise 9, Hero fold, Ann fold, Bob fold, Cat fold"],
    # 15. Grosse blinde qui checke : pas de VPIP. Il se couche face à une mise ordinaire.
    ["Ann sb 0.5, Hero bb 1, Ann call 0.5, Hero check", "Ann bet 2, Hero fold"],
    # 16. Tout le monde se couche avant sa grosse blinde : il n'a rien eu à décider.
    ["Ann sb 0.5, Hero bb 1, Ann fold"],
    # 17. Complète la petite blinde : VPIP sans PFR. Il se couche au flop.
    ["Hero sb 0.5, Bob bb 1, Hero call 0.5, Bob check", "Hero check, Bob bet 2, Hero fold"],
    # 18. Petite blinde couchée face à une relance : la blinde n'est pas volontaire.
    ["Hero sb 0.5, Bob bb 1, Cat raise 3, Hero fold, Bob fold"],
    # 19. Suit sans relancer, puis surrelance celui qui l'isole : VPIP, PFR, 3-bet.
    [f"{BLINDS}, Hero call 1, Cat raise 5, Ann fold, Bob fold, Hero raise 14, Cat fold"],
    # 20. C-bet à deux adversaires, puis deux autres mises et l'abattage : 3 mises.
    [
        "Ann sb 0.5, Bob bb 1, Hero raise 3, Ann call 2.5, Bob call 2",
        "Ann check, Bob check, Hero bet 5, Ann call 5, Bob fold",
        "Ann check, Hero bet 10, Ann call 10",
        "Ann check, Hero bet 20, Ann call 20",
    ],
]


def test_twenty_hands_counted_by_hand(db: Session, table: Table) -> None:
    for streets in TWENTY_HANDS:
        table.play(*streets)

    hero = counts(db, "Hero")

    assert hero.is_hero
    assert hero.hands == 20
    assert hero.stats == {
        # Mains 2 à 5, 7 à 13, 17, 19 et 20. La main 16 n'offre aucune décision.
        Stat.VPIP: Count(14, 19),
        # Mains 2 à 5, 7, 8, 12, 13, 19 et 20.
        Stat.PFR: Count(10, 19),
        # Réussis : 7, 8 et 19. Manqués : 6, 9, 10, 11 et 18.
        Stat.THREE_BET: Count(3, 8),
        # Abandon en 12, suivi en 13.
        Stat.FOLD_TO_THREE_BET: Count(1, 2),
        # Réussies : 3, 8 et 20. Manquée : 4.
        Stat.C_BET: Count(3, 4),
        # Abandon en 9, suivi en 10, relance en 11.
        Stat.FOLD_TO_C_BET: Count(1, 3),
        # Mises et relances : 3, 8, 11, 13 et trois en 20. Suivis : 5 et 10.
        Stat.AGGRESSION: Count(7, 2),
        # Flop vu : 3, 4, 5, 8, 9, 10, 11, 13, 15, 17 et 20. Abattage : 5, 10 et 20.
        Stat.WTSD: Count(3, 11),
    }


def test_three_bet_needs_chips_behind(db: Session, table: Table) -> None:
    # Bob ne peut que suivre ou se coucher : son tapis ne dépasse pas la relance.
    table.play("Ann sb 0.5, Bob bb 1, Ann raise 19.5, Bob call 9", stacks={"Bob": 10}, cards=5)
    assert pair(db, "Bob", Stat.THREE_BET) == (0, 0)

    # Ann est à tapis et tous les autres sont couchés : relancer n'a plus d'effet.
    table.play(
        "Ann sb 0.5, Bob bb 1, Cat fold, Ann raise 9.5, Bob call 9", stacks={"Ann": 10}, cards=5
    )
    assert pair(db, "Bob", Stat.THREE_BET) == (0, 0)

    # Cat peut encore payer : Bob peut surrelancer.
    table.play("Bob sb 0.5, Cat bb 1, Ann raise 10, Bob fold, Cat fold", stacks={"Ann": 10})
    assert pair(db, "Bob", Stat.THREE_BET) == (0, 1)


def test_all_in_before_the_flop(db: Session, table: Table) -> None:
    table.play("Ann sb 0.5, Bob bb 1, Ann raise 99.5, Bob call 99", cards=5)

    # Le flop est distribué et la main va à l'abattage, mais aucune c-bet n'est possible.
    assert pair(db, "Ann", Stat.WTSD) == pair(db, "Bob", Stat.WTSD) == (1, 1)
    assert pair(db, "Ann", Stat.C_BET) == (0, 0)


def test_all_in_blind_is_not_a_decision(db: Session, table: Table) -> None:
    table.play("Ann sb 0.5, Bob bb 1, Ann call 0.5", stacks={"Bob": 1}, cards=5)

    assert counts(db, "Bob").hands == 1
    assert pair(db, "Bob", Stat.VPIP) == (0, 0)
    assert pair(db, "Bob", Stat.WTSD) == (1, 1)


def test_uncalled_river_bet_is_not_a_showdown(db: Session, table: Table) -> None:
    table.play(
        "Ann sb 0.5, Bob bb 1, Ann call 0.5, Bob check",
        "Ann check, Bob check",
        "Ann check, Bob check",
        "Ann bet 2, Bob fold",
    )
    assert pair(db, "Ann", Stat.WTSD) == pair(db, "Bob", Stat.WTSD) == (0, 1)


def test_extra_blind_is_not_voluntary(db: Session, table: Table) -> None:
    table.play("Ann sb 0.5, Bob bb 1, Cat extra 1, Cat check, Ann fold, Bob check", "Bob check")
    assert pair(db, "Cat", Stat.VPIP) == (0, 1)


def test_raised_c_bet_is_not_faced_by_the_next_player(db: Session, table: Table) -> None:
    table.play(
        "Ann sb 0.5, Bob bb 1, Cat raise 3, Ann call 2.5, Bob call 2",
        "Ann check, Bob check, Cat bet 4, Ann raise 12, Bob fold, Cat fold",
    )
    assert pair(db, "Ann", Stat.FOLD_TO_C_BET) == (0, 1)
    assert pair(db, "Bob", Stat.FOLD_TO_C_BET) == (0, 0)


def test_aggression_without_any_call(db: Session, table: Table) -> None:
    table.play("Ann sb 0.5, Bob bb 1, Ann call 0.5, Bob check", "Ann bet 2, Bob fold")

    aggression = counts(db, "Ann").stats[Stat.AGGRESSION]
    assert aggression == Count(1, 0)
    assert aggression.value is None


def test_filters(db: Session, table: Table) -> None:
    start = datetime(2026, 1, 10, 20, tzinfo=UTC)
    later = start + timedelta(days=1)
    evenings = [
        PlaySession(
            site="winamax", table_name="Test", date_debut=day, date_fin=day, stakes="0.01/0.02 EUR"
        )
        for day in (start, later)
    ]
    table.play(f"{BLINDS}, Ann fold", date=start, session=evenings[0])
    table.play(f"{BLINDS}, Ann raise 3, Bob fold", date=later, session=evenings[1])

    def vpip(hands: HandFilter) -> Count:
        return counts(db, "Ann", hands).stats[Stat.VPIP]

    assert vpip(HandFilter()) == Count(1, 2)
    assert vpip(HandFilter(session_id=evenings[0].id)) == Count(0, 1)
    assert vpip(HandFilter(since=later)) == Count(1, 1)
    assert vpip(HandFilter(until=later)) == Count(0, 1)

    [ann] = count_stats(db, player_id=counts(db, "Ann").player_id)
    assert ann == counts(db, "Ann")


def test_population_excludes_the_hero(db: Session, table: Table) -> None:
    table.play("Hero sb 0.5, Bob bb 1, Cat fold, Hero raise 3, Bob fold")

    store_stats(db)
    assert population_counts(count_stats(db))[Stat.VPIP] == Count(0, 2)


def test_stats_are_stored_once_and_can_be_recomputed(db: Session, table: Table) -> None:
    table.play(f"{BLINDS}, Ann raise 3, Bob fold")
    before = counts(db, "Ann")
    assert counts(db, "Ann") == before

    db.execute(update(HandStats).values(vpip_made=0))
    assert counts(db, "Ann").stats[Stat.VPIP] == Count(0, 1)
    recompute_stats(db)
    assert counts(db, "Ann") == before
