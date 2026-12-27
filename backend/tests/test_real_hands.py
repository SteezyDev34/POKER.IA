"""Contrôle du parser sur de vraies mains, gardées hors du dépôt, qui est public.

Déposer les fichiers dans `historiques/`, à la racine du projet, ou indiquer un autre dossier dans
la variable REAL_HANDS_DIR. Sans fichier, ces tests sont ignorés.
"""

import os
from pathlib import Path

import pytest

from app.imports.service import find_files
from app.parsers import find_parser
from app.parsers.base import Failed, Skipped
from app.parsers.checks import check_hand

FOLDER = Path(os.environ.get("REAL_HANDS_DIR", Path(__file__).parents[2] / "historiques"))
FILES = find_files([FOLDER]) if FOLDER.is_dir() else []


@pytest.mark.skipif(not FILES, reason="aucune vraie main disponible")
@pytest.mark.parametrize("path", FILES, ids=range(len(FILES)))
def test_every_real_hand_is_consistent(path: Path) -> None:
    text = path.read_text(encoding="utf-8-sig")
    parser = find_parser(text)
    assert parser is not None

    outcomes = list(parser.parse(text))
    # Le message ne montre que la raison : jamais le texte de la main.
    assert [outcome.reason for outcome in outcomes if isinstance(outcome, Failed)] == []
    for hand in outcomes:
        if not isinstance(hand, Skipped):
            check_hand(hand)
            assert sum(player.net for player in hand.players) == -hand.rake
