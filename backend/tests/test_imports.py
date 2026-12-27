from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Action, Hand, HandImportError, HandPlayer, PlaySession
from app.imports.service import ImportReport, find_files, import_files
from app.stats.counts import Count, Stat, count_stats
from tests.winamax_hands import (
    EXPRESSO,
    NEWCOMER,
    NEWCOMER_SEATS,
    SHOWDOWN,
    TOURNAMENT,
    WALK,
    make_hand,
)

GAP = timedelta(minutes=30)


def count(db: Session, table: type) -> int:
    return db.scalar(select(func.count()).select_from(table)) or 0


def run(db: Session, folder: Path, **files: str) -> ImportReport:
    for name, text in files.items():
        (folder / f"{name}.txt").write_text(text, encoding="utf-8")
    return import_files(db, find_files([folder]), GAP)


def test_hand_is_stored_in_big_blinds(db: Session, tmp_path: Path) -> None:
    report = run(db, tmp_path, a=make_hand(SHOWDOWN))
    db.expire_all()

    assert (report.files, report.read, report.added) == (1, 1, 1)
    hand = db.scalars(select(Hand)).one()
    assert (hand.pot_final, hand.rake) == (75, 4)
    assert hand.board == "As 9c 4h 2d Jc"
    assert hand.session is not None
    assert hand.session.date_debut == hand.session.date_fin == hand.date

    hero = next(player for player in hand.players if player.est_heros)
    assert (hero.player.pseudo, hero.position, hero.cartes) == ("Hero", "UTG", "Ah Kd")
    assert (hero.stack_bb, hero.gain_bb) == (100, 36)

    assert [action.ordre for action in hand.actions] == list(range(1, 17))
    small_blind = hand.actions[0]
    assert (small_blind.type, small_blind.montant_bb) == ("small_blind", Decimal("0.5"))
    assert sum(action.montant_bb for action in hand.actions) == hand.pot_final + hand.rake


def test_stats_are_ready_after_an_import(db: Session, tmp_path: Path) -> None:
    run(db, tmp_path, a=make_hand(SHOWDOWN))
    alice = next(player for player in count_stats(db) if player.pseudo == "Alice")

    assert alice.stats == {
        Stat.VPIP: Count(1, 1),
        Stat.PFR: Count(1, 1),
        Stat.THREE_BET: Count(1, 1),
        Stat.FOLD_TO_THREE_BET: Count(0, 0),
        Stat.C_BET: Count(1, 1),
        Stat.FOLD_TO_C_BET: Count(0, 0),
        Stat.AGGRESSION: Count(1, 1),
        Stat.WTSD: Count(1, 1),
    }


def test_second_import_adds_only_new_hands(db: Session, tmp_path: Path) -> None:
    first = make_hand(WALK, rank=1)
    run(db, tmp_path, a=first)

    # Le fichier a grossi, et une copie traîne dans le dossier.
    grown = first + make_hand(SHOWDOWN, rank=2, date="2026/01/10 20:01:00")
    report = run(db, tmp_path, a=grown, copie=grown)

    assert (report.read, report.added, report.duplicates) == (4, 1, 3)
    assert count(db, Hand) == 2
    assert count(db, PlaySession) == 1


def test_absent_player_is_not_stored(db: Session, tmp_path: Path) -> None:
    run(db, tmp_path, a=make_hand(NEWCOMER, seats=NEWCOMER_SEATS, button=1))
    assert count(db, HandPlayer) == 4


def test_error_log_follows_the_file(db: Session, tmp_path: Path) -> None:
    bad = make_hand(WALK).replace("Eve folds", "Eve sings")
    report = run(db, tmp_path, a=bad + make_hand(WALK, rank=2))
    run(db, tmp_path)

    assert (report.added, len(report.failed)) == (1, 1)
    error = db.scalars(select(HandImportError)).one()
    assert error.numero_main == "1001-1-1700000000"
    assert error.raison == "ligne inconnue : Eve sings"

    # Une fois la main lisible, elle quitte le journal.
    assert run(db, tmp_path, a=make_hand(WALK)).added == 1
    assert count(db, HandImportError) == 0


def test_out_of_scope_and_unreadable_files(db: Session, tmp_path: Path) -> None:
    (tmp_path / "binaire.txt").write_bytes(b"\xff\xfe\x00")
    report = run(db, tmp_path, tournoi=TOURNAMENT, expresso=EXPRESSO, notes="Bonjour")

    assert report.files == 4
    assert report.skipped == {"tournoi": 1, "Expresso": 1}
    assert dict(report.unreadable_files) == {
        "binaire.txt": "ce n'est pas un texte UTF-8",
        "notes.txt": "format non reconnu",
    }
    assert count(db, Hand) == 0


def test_gaps_are_reported_within_a_session(db: Session, tmp_path: Path) -> None:
    text = (
        make_hand(WALK, rank=1)
        + make_hand(WALK, rank=4, date="2026/01/10 20:04:00")
        # Retour à la table deux heures plus tard : ce n'est pas un trou.
        + make_hand(WALK, rank=90, date="2026/01/10 22:04:00")
    )
    assert run(db, tmp_path, a=text).gaps == ["Table Test 1 : 2 main(s) absente(s), n° 2 à 3"]


def test_find_files(tmp_path: Path) -> None:
    folder = tmp_path / "avec espace"
    folder.mkdir()
    (folder / "b.txt").touch()
    (folder / "image.png").touch()
    (folder / "._b.txt").touch()

    assert find_files([tmp_path, folder / "b.txt"]) == [folder / "b.txt"]
    with pytest.raises(FileNotFoundError):
        find_files([tmp_path / "absent"])


def test_database_refuses_unknown_action_types(db: Session, tmp_path: Path) -> None:
    run(db, tmp_path, a=make_hand(WALK))
    with pytest.raises(IntegrityError, match="ck_actions_type"):
        db.execute(Action.__table__.update().values(type=func.lower("DANSE")))
