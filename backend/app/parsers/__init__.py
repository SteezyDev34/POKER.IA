"""Lecture des historiques de mains : du texte d'une salle à l'objet commun `ParsedHand`.

Pour ajouter une salle : écrire une classe `HandParser` et l'ajouter à `PARSERS`.
"""

from app.parsers.base import HandParser
from app.parsers.winamax import WinamaxParser

PARSERS: tuple[HandParser, ...] = (WinamaxParser(),)


def find_parser(text: str) -> HandParser | None:
    """Trouve la salle d'un historique, ou None si le format est inconnu."""
    return next((parser for parser in PARSERS if parser.recognizes(text)), None)
