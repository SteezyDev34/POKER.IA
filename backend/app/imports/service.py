"""Enregistre dans la base les mains lues par les parsers."""

from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from itertools import pairwise
from pathlib import Path
from threading import Lock

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.models import Action, Hand, HandImportError, HandPlayer, Player
from app.imports.sessions import regroup_sessions
from app.parsers import find_parser
from app.parsers.base import Failed, Skipped
from app.parsers.model import ParsedHand
from app.stats.counts import store_stats

# Deux imports simultanés ajouteraient les mêmes mains : le second attend la fin du premier.
IMPORT_LOCK = Lock()


@dataclass
class ImportReport:
    """Bilan d'import."""

    files: int = 0
    # Mains de cash game lues correctement : nouvelles + doublons.
    read: int = 0
    added: int = 0
    duplicates: int = 0
    # Mains hors périmètre, par raison.
    skipped: Counter[str] = field(default_factory=Counter)
    # (fichier, main en erreur)
    failed: list[tuple[str, Failed]] = field(default_factory=list)
    # (fichier, raison) pour les fichiers qui n'ont pas pu être lus.
    unreadable_files: list[tuple[str, str]] = field(default_factory=list)
    # Mains absentes au milieu d'une session.
    gaps: list[str] = field(default_factory=list)


def find_files(paths: Iterable[Path]) -> list[Path]:
    """Développe les dossiers en fichiers .txt. Lève FileNotFoundError si un chemin n'existe pas."""
    files: list[Path] = []
    for path in paths:
        path = path.expanduser()
        if path.is_dir():
            # « ._* » : attributs que macOS range à côté des fichiers sur un disque exFAT.
            found = (file for file in path.rglob("*.txt") if not file.name.startswith("._"))
            files.extend(sorted(found))
        elif path.exists():
            files.append(path)
        else:
            raise FileNotFoundError(path)
    return list(dict.fromkeys(files))


def import_files(db: Session, files: Iterable[Path], session_gap: timedelta) -> ImportReport:
    """Importe des fichiers, un par transaction : un fichier refusé n'annule pas les autres."""

    def contents() -> Iterator[tuple[str, bytes | OSError]]:
        for path in files:
            try:
                yield path.name, path.read_bytes()
            except OSError as error:
                yield path.name, error

    return import_contents(db, contents(), session_gap)


def import_contents(
    db: Session, contents: Iterable[tuple[str, bytes | OSError]], session_gap: timedelta
) -> ImportReport:
    """Importe des fichiers déjà lus : (nom, contenu, ou l'erreur de lecture)."""
    report = ImportReport()
    seen: list[ParsedHand] = []
    with IMPORT_LOCK:
        for name, content in contents:
            report.files += 1
            if isinstance(content, OSError):
                reason = f"lecture impossible : {content.strerror}"
                report.unreadable_files.append((name, reason))
                continue
            try:
                # Le BOM éventuel est retiré ; PostgreSQL refuse le caractère nul.
                text = content.decode("utf-8-sig")
                if "\0" in text:
                    raise ValueError("caractère nul")
            except ValueError:
                report.unreadable_files.append((name, "ce n'est pas un texte UTF-8"))
                continue
            seen.extend(_import_text(db, name, text, session_gap, report))
            db.commit()
    report.gaps = find_gaps(seen, session_gap)
    return report


def _import_text(
    db: Session, file_name: str, text: str, session_gap: timedelta, report: ImportReport
) -> list[ParsedHand]:
    parser = find_parser(text)
    if parser is None:
        report.unreadable_files.append((file_name, "format non reconnu"))
        return []

    hands: list[ParsedHand] = []
    db.execute(
        delete(HandImportError).where(
            HandImportError.site == parser.site, HandImportError.fichier == file_name
        )
    )
    for outcome in parser.parse(text):
        if isinstance(outcome, ParsedHand):
            hands.append(outcome)
        elif isinstance(outcome, Skipped):
            report.skipped[outcome.reason] += 1
        else:
            report.failed.append((file_name, outcome))
            db.add(
                HandImportError(
                    site=parser.site,
                    fichier=file_name,
                    numero_main=outcome.hand_number,
                    raison=outcome.reason,
                    texte_origine=outcome.raw_text,
                )
            )

    unique = {hand.hand_number: hand for hand in hands}
    known = set(
        db.scalars(
            select(Hand.numero_main).where(
                Hand.site == parser.site, Hand.numero_main.in_(list(unique))
            )
        )
    )
    new = [hand for number, hand in unique.items() if number not in known]
    save_hands(db, new)
    for table_name in sorted({hand.table_name for hand in new}):
        regroup_sessions(db, parser.site, table_name, session_gap)
    store_stats(db)

    report.read += len(hands)
    report.added += len(new)
    report.duplicates += len(hands) - len(new)
    return hands


def save_hands(db: Session, hands: list[ParsedHand]) -> None:
    """Ajoute des mains absentes de la base, montants convertis en big blinds."""
    players = _get_players(db, {(hand.site, p.pseudo) for hand in hands for p in hand.players})
    for hand in hands:

        def bb(amount: Decimal, big_blind: Decimal = hand.big_blind) -> Decimal:
            return round(amount / big_blind, 4)

        row = Hand(
            site=hand.site,
            numero_main=hand.hand_number,
            date=hand.played_at,
            format=hand.format,
            table_name=hand.table_name,
            nb_sieges=hand.max_seats,
            stakes=hand.stakes,
            devise=hand.currency,
            small_blind=hand.small_blind,
            big_blind=hand.big_blind,
            button_seat=hand.button_seat,
            board=" ".join(hand.board),
            pot_final=bb(hand.pot),
            rake=bb(hand.rake),
            texte_origine=hand.raw_text,
        )
        row.players = [
            HandPlayer(
                player=players[hand.site, player.pseudo],
                seat=player.seat,
                position=player.position,
                stack_bb=bb(player.stack),
                cartes=" ".join(player.cards) or None,
                est_heros=player.is_hero,
                gain_bb=bb(player.net),
            )
            for player in hand.players
        ]
        db.add(row)
        # Les actions pointent vers hand_players : ces lignes doivent exister avant.
        db.flush()
        row.actions = [
            Action(
                ordre=order,
                street=action.street,
                player_id=players[hand.site, action.pseudo].id,
                type=action.type,
                montant_bb=bb(action.amount),
                mise_totale_bb=bb(action.street_total),
                all_in=action.all_in,
            )
            for order, action in enumerate(hand.actions, start=1)
        ]
    db.flush()


def _get_players(db: Session, wanted: set[tuple[str, str]]) -> dict[tuple[str, str], Player]:
    pseudos = {pseudo for _, pseudo in wanted}
    known = db.scalars(select(Player).where(Player.pseudo.in_(pseudos)))
    players = {(player.site, player.pseudo): player for player in known}
    for site, pseudo in sorted(wanted - set(players)):
        players[site, pseudo] = Player(site=site, pseudo=pseudo)
        db.add(players[site, pseudo])
    db.flush()
    return players


def find_gaps(hands: Iterable[ParsedHand], session_gap: timedelta) -> list[str]:
    """Signale les numéros de main qui manquent entre deux mains proches d'une même table."""
    tables: defaultdict[tuple[str, str], dict[int, ParsedHand]] = defaultdict(dict)
    for hand in hands:
        if hand.table_id is not None and hand.table_hand_number is not None:
            tables[hand.site, hand.table_id][hand.table_hand_number] = hand

    gaps = []
    for table in tables.values():
        for (before, first), (after, second) in pairwise(sorted(table.items())):
            if after - before > 1 and second.played_at - first.played_at < session_gap:
                missing = after - before - 1
                numbers = f"{before + 1} à {after - 1}" if missing > 1 else f"{before + 1}"
                gaps.append(f"{first.table_name} : {missing} main(s) absente(s), n° {numbers}")
    return gaps
