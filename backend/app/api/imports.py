from datetime import timedelta
from pathlib import Path
from typing import Self

from fastapi import APIRouter, HTTPException, UploadFile, status
from pydantic import BaseModel, Field

from app.coach.claude_code import (
    connection_problem,
    get_provider,
    get_speed,
    set_provider,
    set_speed,
)
from app.config import get_settings
from app.db.models import CoachProvider, CoachSpeed
from app.db.session import SessionDep
from app.imports.folder import (
    FolderError,
    check_folder,
    get_history_folder,
    history_files,
    scan_folder,
    set_history_folder,
    suggest_folders,
)
from app.imports.service import ImportReport, import_contents

router = APIRouter()


class FailedHand(BaseModel):
    file: str
    hand_number: str | None
    reason: str


class UnreadableFile(BaseModel):
    file: str
    reason: str


class ImportResult(BaseModel):
    """Bilan d'import."""

    files: int
    # Mains de cash game lues : nouvelles et doublons.
    read: int
    added: int
    duplicates: int
    # Mains hors cash game Hold'em, par raison.
    skipped: dict[str, int]
    failed: list[FailedHand]
    unreadable_files: list[UnreadableFile]
    gaps: list[str]

    @classmethod
    def from_report(cls, report: ImportReport) -> Self:
        return cls(
            files=report.files,
            read=report.read,
            added=report.added,
            duplicates=report.duplicates,
            skipped=dict(report.skipped),
            failed=[
                FailedHand(file=name, hand_number=hand.hand_number, reason=hand.reason)
                for name, hand in report.failed
            ],
            unreadable_files=[
                UnreadableFile(file=name, reason=reason) for name, reason in report.unreadable_files
            ],
            gaps=report.gaps,
        )


class SettingsResponse(BaseModel):
    history_folder: str | None
    # Le dossier est-il lisible en ce moment ?
    folder_ok: bool
    message: str
    # Emplacements connus qui existent sur cet ordinateur, à proposer sans les imposer.
    suggestions: list[str]
    coach_provider: CoachProvider
    coach_speed: CoachSpeed
    # Ce qui empêche le coach de répondre. Tout le reste fonctionne quand même.
    coach_problem: str | None
    coach_ready: bool


class SettingsUpdate(BaseModel):
    history_folder: str = Field(
        min_length=1, max_length=4096, examples=["~/Documents/winamax/accounts/COMPTE/history"]
    )


class CoachSettingsUpdate(BaseModel):
    # Seuls les choix envoyés changent.
    provider: CoachProvider | None = None
    speed: CoachSpeed | None = None


class FolderCheck(BaseModel):
    ok: bool
    # Nombre de fichiers trouvés, ou raison du refus.
    message: str


def session_gap() -> timedelta:
    return timedelta(minutes=get_settings().session_gap_minutes)


@router.post("/imports", tags=["import"])
def import_uploads(db: SessionDep, files: list[UploadFile]) -> ImportResult:
    """Importe un ou plusieurs fichiers d'historique envoyés à la main."""
    contents = ((file.filename or "sans nom", file.file.read()) for file in files)
    return ImportResult.from_report(import_contents(db, contents, session_gap()))


@router.post(
    "/imports/scan",
    tags=["import"],
    responses={status.HTTP_409_CONFLICT: {"description": "Dossier non réglé ou inaccessible"}},
)
def scan(db: SessionDep) -> ImportResult:
    """Importe les nouvelles mains du dossier réglé. Les mains déjà importées sont gardées."""
    folder = get_history_folder(db)
    if folder is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Aucun dossier d'historiques n'est réglé.")
    try:
        report = scan_folder(db, Path(folder), session_gap())
    except FolderError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
    return ImportResult.from_report(report)


@router.get("/settings", tags=["réglages"])
def read_settings(db: SessionDep) -> SettingsResponse:
    """Donne le dossier des historiques et son état actuel."""
    folder = get_history_folder(db)
    ok, message = False, "Aucun dossier d'historiques n'est réglé."
    if folder is not None:
        try:
            message = _found(len(history_files(Path(folder))))
            ok = True
        except FolderError as error:
            message = str(error)
    provider = get_provider(db)
    problem = connection_problem(provider)
    return SettingsResponse(
        history_folder=folder,
        folder_ok=ok,
        message=message,
        suggestions=suggest_folders(),
        coach_provider=provider,
        coach_speed=get_speed(db),
        coach_problem=problem,
        coach_ready=problem is None,
    )


def _found(files: int) -> str:
    return f"{files} fichier(s) trouvé(s)"


@router.post("/settings/test", tags=["réglages"])
def try_folder(update: SettingsUpdate) -> FolderCheck:
    """Contrôle un dossier sans rien enregistrer."""
    try:
        _, files = check_folder(update.history_folder)
    except FolderError as error:
        return FolderCheck(ok=False, message=str(error))
    return FolderCheck(ok=True, message=_found(files))


@router.put(
    "/settings",
    tags=["réglages"],
    responses={status.HTTP_400_BAD_REQUEST: {"description": "Dossier refusé"}},
)
def update_settings(db: SessionDep, update: SettingsUpdate) -> SettingsResponse:
    """Change le dossier des historiques, après avoir vérifié qu'il contient des mains Winamax."""
    try:
        set_history_folder(db, update.history_folder)
    except FolderError as error:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from error
    return read_settings(db)


@router.put("/settings/coach", tags=["réglages"])
def update_coach(db: SessionDep, update: CoachSettingsUpdate) -> SettingsResponse:
    """Choisit l'IA du coach (abonnement par Claude Code, ou API avec une clé) et sa vitesse."""
    if update.provider is not None:
        set_provider(db, update.provider)
    if update.speed is not None:
        set_speed(db, update.speed)
    return read_settings(db)
