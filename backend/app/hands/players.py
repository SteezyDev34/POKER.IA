"""Joueurs d'une main : profil général, profil de session et mains précédentes à la table."""

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.hands.queries import SessionHand, get_hand, list_player_hands
from app.stats.counts import HandFilter, HandMoment, count_stats, population_counts
from app.stats.profiles import PlayerProfile, build_profile, load_config
from app.stats.session_profile import SessionProfile, compare_session

MAX_PREVIOUS_HANDS = 10


class TablePlayer(BaseModel):
    player_id: int
    # Vides si aucune main du joueur ne compte.
    general: PlayerProfile | None
    session: SessionProfile | None
    # Mains jouées avant celle-ci pendant la session : leur nombre, puis les dernières.
    previous_total: int
    previous_hands: list[SessionHand]


def table_players(db: Session, hand_id: int, all_hands: bool = False) -> list[TablePlayer] | None:
    """Joueurs de la main, dans l'ordre des sièges, ou None si elle n'existe pas.

    Les profils s'arrêtent juste avant la main, comme ceux que voit le coach. `all_hands` y compte
    aussi cette main et les suivantes.
    """
    hand = get_hand(db, hand_id)
    if hand is None:
        return None
    config = load_config()
    population = population_counts(count_stats(db))
    moment = HandMoment(hand.date, hand.id)
    limit = None if all_hands else moment

    found = []
    for player in hand.players:
        player_id = player.player_id
        total = count_stats(db, HandFilter(before=limit), player_id)
        session, previous_total, previous = None, 0, []
        if hand.session_id is not None:
            here = HandFilter(session_id=hand.session_id, before=limit)
            elsewhere = HandFilter(except_session_id=hand.session_id, before=limit)
            played = count_stats(db, here, player_id)
            if played:
                usual = count_stats(db, elsewhere, player_id)
                session = compare_session(
                    hand.session_id, played[0], usual[0] if usual else None, population, config
                )
            earlier = HandFilter(session_id=hand.session_id, before=moment)
            previous_total, previous = list_player_hands(db, player_id, earlier, MAX_PREVIOUS_HANDS)
        found.append(
            TablePlayer(
                player_id=player_id,
                general=build_profile(total[0], population, config) if total else None,
                session=session,
                previous_total=previous_total,
                previous_hands=previous,
            )
        )
    return found
