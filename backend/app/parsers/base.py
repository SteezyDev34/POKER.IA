import logging
from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass

from app.parsers.model import ParsedHand

logger = logging.getLogger(__name__)


class HandError(Exception):
    """La main est illisible ou incohérente : elle va dans le journal d'erreurs."""


class HandSkipped(Exception):
    """La main est lisible mais hors périmètre : tournoi, autre variante, argent fictif."""


@dataclass(frozen=True)
class Failed:
    hand_number: str | None
    reason: str
    raw_text: str


@dataclass(frozen=True)
class Skipped:
    reason: str


class HandParser(ABC):
    """Lit les historiques d'une salle. Ne touche jamais à la base."""

    site: str

    @abstractmethod
    def recognizes(self, text: str) -> bool:
        """Indique si le texte est un historique de cette salle."""

    @abstractmethod
    def split(self, text: str) -> list[str]:
        """Découpe un fichier en mains."""

    @abstractmethod
    def hand_number(self, text: str) -> str | None:
        """Numéro de la main, s'il est lisible."""

    @abstractmethod
    def parse_hand(self, text: str) -> ParsedHand:
        """Lit une main. Lève HandError ou HandSkipped."""

    def parse(self, text: str) -> Iterator[ParsedHand | Skipped | Failed]:
        """Lit toutes les mains d'un fichier, sans s'arrêter à une main illisible."""
        for hand_text in self.split(text):
            try:
                yield self.parse_hand(hand_text)
            except HandSkipped as skipped:
                yield Skipped(str(skipped))
            except HandError as error:
                yield Failed(self.hand_number(hand_text), str(error), hand_text)
            except Exception as error:
                logger.exception("Erreur inattendue pendant la lecture d'une main")
                reason = f"erreur inattendue : {error!r}"
                yield Failed(self.hand_number(hand_text), reason, hand_text)
