import json

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.main import app
from app.ranges.service import RANGES_FILE, RangeFile


def test_every_position_has_a_chart() -> None:
    response = TestClient(app).get("/ranges")

    assert response.status_code == 200
    book = response.json()
    assert book["provisional"] is True
    charts = {(c["position"], c["versus"], c["action"]): c for c in book["charts"]}
    assert {position for position, _, _ in charts} == {"UTG", "HJ", "CO", "BTN", "SB", "BB"}

    utg = charts["UTG", None, "open"]["hands"]
    # Une paire, une main assortie et une dépareillée, de part et d'autre de la limite.
    assert {"44", "A3s", "AJo"} <= set(utg)
    assert not {"33", "A2s", "ATo", "AJ"} & set(utg)


def _changed(**changes: object) -> dict:
    stored = json.loads(RANGES_FILE.read_text(encoding="utf-8"))
    stored["ranges"][0] |= changes
    return stored


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"range": "44+, A3s+"}, "au lieu de 16.4 %"),
        ({"source": "ailleurs"}, "source inconnue"),
        ({"position": "HJ"}, "a déjà une action"),
    ],
)
def test_copy_mistakes_are_refused(changes: dict, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        RangeFile.model_validate(_changed(**changes))
