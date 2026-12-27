from datetime import timedelta
from itertools import pairwise

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.db.models import Hand, PlaySession


def regroup_sessions(db: Session, site: str, table_name: str, gap: timedelta) -> int:
    """Regroupe les mains d'une table en sessions et renvoie le nombre de sessions.

    Deux mains espacées de moins de `gap` sont dans la même session. Tout est recalculé à partir
    des mains en base : l'ordre d'import des fichiers ne compte donc pas. Une session existante
    garde son identifiant tant qu'il lui reste des mains.
    """
    db.flush()
    hands = db.execute(
        select(Hand.id, Hand.date, Hand.stakes, Hand.session_id)
        .where(Hand.site == site, Hand.table_name == table_name)
        .order_by(Hand.date, Hand.id)
    ).all()

    groups = [[hand] for hand in hands[:1]]
    for previous, hand in pairwise(hands):
        if hand.date - previous.date < gap and hand.stakes == previous.stakes:
            groups[-1].append(hand)
        else:
            groups.append([hand])

    kept: set[int] = set()
    for group in groups:
        first, last = group[0], group[-1]
        known = (hand.session_id for hand in group)
        session_id = next((i for i in known if i is not None and i not in kept), None)
        if session_id is None:
            play_session = PlaySession(site=site, table_name=table_name)
            db.add(play_session)
        else:
            play_session = db.get_one(PlaySession, session_id)
        play_session.date_debut = first.date
        play_session.date_fin = last.date
        play_session.stakes = first.stakes
        db.flush()
        kept.add(play_session.id)

        moved = [hand.id for hand in group if hand.session_id != play_session.id]
        if moved:
            db.execute(update(Hand).where(Hand.id.in_(moved)).values(session_id=play_session.id))

    db.execute(
        delete(PlaySession).where(
            PlaySession.site == site,
            PlaySession.table_name == table_name,
            PlaySession.id.not_in(kept),
        )
    )
    return len(groups)
