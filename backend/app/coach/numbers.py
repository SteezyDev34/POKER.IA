"""Repère, dans un texte du coach, les chiffres qui ne viennent d'aucun outil.

Le contrôle est volontairement simple : il lit les nombres suivis de « % », « bb » ou « points » et
cherche la même valeur, à l'arrondi près, dans les résultats des outils. Il attrape un chiffre
inventé, pas un chiffre exact cité au mauvais endroit.
"""

import re
from collections.abc import Iterable, Iterator
from typing import Any

QUANTITY = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:%|(?:bb|points?)\b)", re.IGNORECASE)
# Nombres qui ne sont pas des mesures : les accepter validerait n'importe quoi.
NOT_MEASURES = {"id", "number", "seat", "button_seat", "max_seats", "trials", "hand_number"}


def numbers_in(value: Any) -> Iterator[float]:
    """Tous les nombres d'un résultat JSON, sauf les identifiants."""
    if isinstance(value, dict):
        for key, item in value.items():
            if key not in NOT_MEASURES and not key.endswith("_id"):
                yield from numbers_in(item)
    elif isinstance(value, list):
        for item in value:
            yield from numbers_in(item)
    elif isinstance(value, int | float) and not isinstance(value, bool):
        yield abs(float(value))


def quantities(text: str) -> list[str]:
    return [match[1] for match in QUANTITY.finditer(text)]


def unverified_numbers(texts: Iterable[str], known: Iterable[float]) -> list[str]:
    """Chiffres des textes absents de `known`, tels qu'ils sont écrits, sans doublon."""
    known = set(known)
    missing: dict[str, None] = {}
    for text in texts:
        for written in quantities(text):
            value = float(written.replace(",", "."))
            decimals = len(re.split(r"[.,]", written)[1]) if re.search(r"[.,]", written) else 0
            margin = 0.5 * 10**-decimals + 1e-9
            if not any(abs(value - number) <= margin for number in known):
                missing[written] = None
    return list(missing)
