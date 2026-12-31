import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.imports import folder as folder_module
from app.imports.folder import FolderError, history_files, suggest_folders
from tests.winamax_hands import SHOWDOWN, WALK, make_hand

SECOND = {"rank": 2, "date": "2026/01/10 20:01:00"}


def write(path: Path, text: str, minutes_ago: int = 60) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    modified = time.time() - minutes_ago * 60
    os.utime(path, (modified, modified))
    return path


@pytest.fixture(autouse=True)
def home(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Dossier personnel vide : les tests ne lisent jamais celui de l'ordinateur."""
    path = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(path))
    return path


def test_folder_is_remembered_and_scanned(api: TestClient, tmp_path: Path) -> None:
    history = tmp_path / "avec espace" / "history"
    file = write(history / "a.txt", make_hand(WALK))

    before = api.get("/settings").json()
    assert (before["history_folder"], before["folder_ok"]) == (None, False)
    assert api.post("/imports/scan").status_code == 409

    saved = api.put("/settings", json={"history_folder": f"  {history} "})
    assert saved.status_code == 200
    # Dépend de l'ordinateur.
    assert saved.json()["coach_ready"] is (saved.json()["coach_problem"] is None)
    assert saved.json() | {"coach_ready": False, "coach_problem": None} == {
        "history_folder": str(history),
        "folder_ok": True,
        "message": "1 fichier(s) trouvé(s)",
        "suggestions": [],
        "coach_provider": "claude_code",
        "coach_speed": "fast",
        "coach_problem": None,
        "coach_ready": False,
    }
    assert api.get("/settings").json() == saved.json()

    content = file.read_bytes()
    first, second = (api.post("/imports/scan").json() for _ in range(2))
    assert (first["added"], first["duplicates"]) == (1, 0)
    assert (second["added"], second["duplicates"]) == (0, 1)
    assert file.read_bytes() == content

    # Le fichier a grossi : seule la nouvelle main est ajoutée.
    write(file, make_hand(WALK) + make_hand(SHOWDOWN, **SECOND))
    grown = api.post("/imports/scan").json()
    assert (grown["added"], grown["duplicates"]) == (1, 1)


def test_recent_file_is_imported_then_completed(api: TestClient, tmp_path: Path) -> None:
    second = make_hand(SHOWDOWN, **SECOND)
    interrupted = second.partition("*** SUMMARY ***")[0]
    file = write(tmp_path / "a.txt", make_hand(WALK) + interrupted, minutes_ago=0)
    api.put("/settings", json={"history_folder": str(tmp_path)})

    first = api.post("/imports/scan").json()
    assert (first["files"], first["added"]) == (1, 1)
    assert [hand["reason"] for hand in first["failed"]] == ["main incomplète"]

    write(file, make_hand(WALK) + second, minutes_ago=0)
    completed = api.post("/imports/scan").json()
    assert (completed["added"], completed["duplicates"], completed["failed"]) == (1, 1, [])


def test_changing_folder_creates_no_duplicate(api: TestClient, tmp_path: Path) -> None:
    for name in ("ancien", "nouveau"):
        write(tmp_path / name / "a.txt", make_hand(WALK))
        api.put("/settings", json={"history_folder": str(tmp_path / name)})
        api.post("/imports/scan")
    assert api.get("/hands").json()["total"] == 1


def test_bad_folder_keeps_the_previous_one(api: TestClient, tmp_path: Path) -> None:
    good = tmp_path / "bon"
    write(good / "a.txt", make_hand(WALK))
    notes = write(tmp_path / "notes" / "notes.txt", "Bonjour")
    api.put("/settings", json={"history_folder": str(good)})

    for bad, message in [
        (tmp_path / "absent", "Dossier introuvable"),
        (notes, "Ce n'est pas un dossier"),
        (notes.parent, "Aucun fichier Winamax trouvé"),
        ("bon", "chemin complet"),
    ]:
        response = api.put("/settings", json={"history_folder": str(bad)})
        assert response.status_code == 400
        assert message in response.json()["detail"]
    assert api.get("/settings").json()["history_folder"] == str(good)


def test_folder_that_disappears_keeps_imported_hands(api: TestClient, tmp_path: Path) -> None:
    history = tmp_path / "history"
    write(history / "a.txt", make_hand(WALK))
    api.put("/settings", json={"history_folder": str(history)})
    api.post("/imports/scan")
    history.rename(tmp_path / "ailleurs")

    settings = api.get("/settings").json()
    assert (settings["history_folder"], settings["folder_ok"]) == (str(history), False)
    assert "Dossier introuvable" in settings["message"]
    assert api.post("/imports/scan").status_code == 409
    assert api.get("/hands").json()["total"] == 1


def test_home_shortcut_and_symbolic_link(api: TestClient, tmp_path: Path, home: Path) -> None:
    write(tmp_path / "reel" / "a.txt", make_hand(WALK))
    (home / "lien").symlink_to(tmp_path / "reel")

    saved = api.put("/settings", json={"history_folder": "~/lien"}).json()
    assert (saved["history_folder"], saved["folder_ok"]) == (str(home / "lien"), True)


def test_access_denied_explains_what_to_do(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def denied(*_: object) -> None:
        raise PermissionError(1, "Operation not permitted")

    file = write(tmp_path / "a.txt", make_hand(WALK))
    # Dossier visible mais fichiers interdits, puis dossier lui-même interdit.
    with monkeypatch.context() as patch:
        patch.setattr(folder_module, "_is_history", denied)
        with pytest.raises(FolderError, match="Accès refusé.*Réglages Système"):
            history_files(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(folder_module.os, "listdir", denied)
        with pytest.raises(FolderError, match="Accès refusé"):
            history_files(tmp_path)
    assert history_files(tmp_path) == [file]


def test_docker_is_explained(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    marker = tmp_path / "dockerenv"
    monkeypatch.setattr(folder_module, "DOCKER_MARKER", marker)
    with pytest.raises(FolderError) as outside:
        history_files(tmp_path / "absent")
    assert "Docker" not in str(outside.value)

    marker.touch()
    with pytest.raises(FolderError, match="hors de Docker"):
        history_files(tmp_path / "absent")


def test_known_locations_are_suggested(home: Path) -> None:
    folders = [
        home / "Documents/winamax/accounts/Test/history",
        home / "Library/Application Support/winamax/documents/accounts/Test/history",
    ]
    for folder in folders:
        folder.mkdir(parents=True)
    assert suggest_folders() == [str(folder) for folder in folders]


def test_a_folder_can_be_tried_without_saving(api: TestClient, tmp_path: Path) -> None:
    empty = api.post("/settings/test", json={"history_folder": str(tmp_path)}).json()
    assert not empty["ok"] and "Aucun fichier Winamax" in empty["message"]

    (tmp_path / "table.txt").write_text(make_hand(WALK), encoding="utf-8")
    found = api.post("/settings/test", json={"history_folder": str(tmp_path)}).json()
    assert found == {"ok": True, "message": "1 fichier(s) trouvé(s)"}
    assert api.get("/settings").json()["history_folder"] is None
