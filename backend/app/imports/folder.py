"""Dossier des historiques : réglage enregistré en base, contrôle et lecture.

Les fichiers de la salle sont seulement lus, jamais modifiés ni supprimés.
"""

import os
import time
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from app.db.models import AppSettings
from app.imports.service import ImportReport, find_files, import_files
from app.parsers import find_parser

# Emplacements habituels de Winamax sur Mac, à partir du dossier personnel.
KNOWN_FOLDERS = (
    "Documents/winamax/accounts/*/history",
    "Documents/Winamax Poker/accounts/*/history",
    "Library/Application Support/winamax/documents/accounts/*/history",
)
DOCKER_MARKER = Path("/.dockerenv")


class FolderError(Exception):
    """Dossier absent, illisible ou sans historique. Le message est destiné à l'utilisateur."""


@dataclass
class ScanReport:
    imported: ImportReport
    # Fichiers modifiés trop récemment : la session est peut-être encore en cours.
    waiting: list[str] = field(default_factory=list)


def suggest_folders(home: Path | None = None) -> list[str]:
    """Emplacements connus qui existent sur cet ordinateur."""
    home = home or Path.home()
    return [
        str(path)
        for pattern in KNOWN_FOLDERS
        for path in sorted(home.glob(pattern))
        if path.is_dir()
    ]


def get_history_folder(db: Session) -> str | None:
    row = db.get(AppSettings, 1)
    return row.history_folder if row else None


def check_folder(folder: str) -> tuple[Path, int]:
    """Chemin complet et nombre d'historiques. Lève FolderError si le dossier ne va pas."""
    path = Path(folder.strip()).expanduser()
    if not path.is_absolute():
        raise FolderError("Indiquer le chemin complet du dossier, qui commence par / ou ~.")
    return path, len(history_files(path))


def set_history_folder(db: Session, folder: str) -> str:
    """Contrôle puis enregistre le dossier. Lève FolderError sans rien changer s'il ne va pas."""
    path, _ = check_folder(folder)
    # Un lien symbolique est gardé tel quel : il peut pointer ailleurs plus tard.
    db.merge(AppSettings(id=1, history_folder=str(path)))
    db.commit()
    return str(path)


def history_files(folder: Path) -> list[Path]:
    """Historiques du dossier et de ses sous-dossiers. Lève FolderError s'il n'y en a pas."""
    try:
        os.listdir(folder)
    except PermissionError as error:
        raise _access_denied(folder) from error
    except NotADirectoryError as error:
        raise FolderError(f"Ce n'est pas un dossier : {folder}") from error
    except (OSError, ValueError) as error:
        message = f"Dossier introuvable : {folder}"
        if DOCKER_MARKER.exists():
            message += (
                ". L'API tourne dans Docker, qui ne voit pas les dossiers de l'ordinateur : "
                "la lancer hors de Docker (voir le README)."
            )
        raise FolderError(message) from error

    found, denied = [], []
    for path in find_files([folder]):
        try:
            if _is_history(path):
                found.append(path)
        except OSError:
            denied.append(path)
    if not found:
        if denied:
            raise _access_denied(folder)
        raise FolderError(f"Aucun fichier Winamax trouvé dans {folder}")
    # Les fichiers refusés restent dans la liste : l'import les signalera un par un.
    return found + denied


def _is_history(path: Path) -> bool:
    with path.open("rb") as file:
        start = file.read(1024)
    return find_parser(start.decode("utf-8-sig", errors="ignore")) is not None


def _access_denied(folder: Path) -> FolderError:
    return FolderError(
        f"Accès refusé : {folder}. Sur Mac, ouvrir Réglages Système > Confidentialité et sécurité "
        "> Fichiers et dossiers, autoriser l'application qui lance le backend (par exemple "
        "Terminal), puis relancer le backend."
    )


def scan_folder(db: Session, folder: Path, session_gap: timedelta, quiet: timedelta) -> ScanReport:
    """Importe les nouvelles mains du dossier.

    Un fichier modifié depuis moins de `quiet` est laissé pour plus tard : l'outil sert après la
    session, jamais pendant.
    """
    limit = time.time() - quiet.total_seconds()
    ready, waiting = [], []
    for path in history_files(folder):
        try:
            recent = path.stat().st_mtime > limit
        except OSError:
            # Disparu entre-temps : l'import le signalera.
            recent = False
        if recent:
            waiting.append(path.name)
        else:
            ready.append(path)
    return ScanReport(import_files(db, ready, session_gap), waiting)
