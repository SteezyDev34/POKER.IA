"""Ce que le coach fait pendant qu'il travaille, pour l'afficher au fur et à mesure."""

from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel


class StepEvent(BaseModel):
    """Début d'une étape. Le texte déjà reçu n'était qu'un brouillon."""

    type: Literal["step"] = "step"
    # Nom de l'outil appelé. None : le modèle réfléchit.
    tool: str | None


class TextEvent(BaseModel):
    """Suite de la réponse en cours d'écriture."""

    type: Literal["text"] = "text"
    text: str


class DraftEvent(BaseModel):
    """Analyse ou conseil en cours d'écriture : tout le texte déjà lisible.

    Ses chiffres ne sont pas encore vérifiés.
    """

    type: Literal["draft"] = "draft"
    text: str


Listener = Callable[[StepEvent | TextEvent | DraftEvent], None]


def ignore_events(_: StepEvent | TextEvent | DraftEvent) -> None:
    """Pour une demande dont personne ne suit l'avancement."""
