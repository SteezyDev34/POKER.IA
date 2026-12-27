from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Hand, PlaySession
from app.imports.sessions import regroup_sessions

START = datetime(2026, 1, 10, 20, tzinfo=UTC)
GAP = timedelta(minutes=30)


def add_hand(db: Session, table: str, minutes: int, stakes: str = "0.01/0.02 EUR") -> Hand:
    hand = Hand(
        site="winamax",
        numero_main=f"{table}-{minutes}",
        date=START + timedelta(minutes=minutes),
        format="cash",
        table_name=table,
        nb_sieges=6,
        stakes=stakes,
        devise="EUR",
        small_blind=Decimal("0.01"),
        big_blind=Decimal("0.02"),
        button_seat=1,
        board="",
        pot_final=Decimal("1.5"),
        rake=Decimal(0),
        texte_origine="",
    )
    db.add(hand)
    return hand


def sessions(db: Session) -> list[tuple[str, int, int]]:
    """(table, minute de début, minute de fin)"""
    rows = db.scalars(select(PlaySession).order_by(PlaySession.table_name, PlaySession.date_debut))
    return [
        (
            row.table_name,
            *((d - START) // timedelta(minutes=1) for d in (row.date_debut, row.date_fin)),
        )
        for row in rows
    ]


def test_two_tables_and_a_long_break(db: Session) -> None:
    for minutes in (0, 10, 39, 69):
        add_hand(db, "A", minutes)
    add_hand(db, "B", 5)

    assert regroup_sessions(db, "winamax", "A", GAP) == 2
    assert regroup_sessions(db, "winamax", "B", GAP) == 1
    # 29 minutes de pause : même session. 30 minutes : nouvelle session.
    assert sessions(db) == [("A", 0, 39), ("A", 69, 69), ("B", 5, 5)]


def test_late_file_merges_sessions(db: Session) -> None:
    first, last = add_hand(db, "A", 0), add_hand(db, "A", 50)
    regroup_sessions(db, "winamax", "A", GAP)
    db.expire_all()
    kept_id = first.session_id
    assert last.session_id != kept_id

    add_hand(db, "A", 25)
    regroup_sessions(db, "winamax", "A", GAP)

    assert sessions(db) == [("A", 0, 50)]
    assert set(db.scalars(select(Hand.session_id))) == {kept_id}


def test_shorter_delay_splits_a_session(db: Session) -> None:
    add_hand(db, "A", 0)
    add_hand(db, "A", 20)
    assert regroup_sessions(db, "winamax", "A", GAP) == 1

    assert regroup_sessions(db, "winamax", "A", timedelta(minutes=10)) == 2
    assert sessions(db) == [("A", 0, 0), ("A", 20, 20)]


def test_other_stakes_open_another_session(db: Session) -> None:
    add_hand(db, "A", 0)
    add_hand(db, "A", 1, stakes="0.02/0.05 EUR")
    assert regroup_sessions(db, "winamax", "A", GAP) == 2
