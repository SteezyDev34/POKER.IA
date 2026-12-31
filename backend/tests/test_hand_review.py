"""Ce que l'écran de revue demande à l'API : joueurs, état du coach, suivi et questions."""

import json
from collections.abc import Iterator
from contextlib import nullcontext
from datetime import UTC, datetime
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api import coach as coach_api
from app.api.coach import client_factory
from app.db.models import CoachRun, Player
from app.db.session import session_factory
from app.main import app
from tests.fake_claude import FakeClaude, text, tool
from tests.test_coach import add_hand, answer, equity_calls, review
from tests.winamax_hands import SHOWDOWN, WALK, make_hand


@pytest.fixture
def coach(api: TestClient, db: Session) -> Iterator[Any]:
    def plug(*replies: Any) -> FakeClaude:
        fake = FakeClaude(*replies)
        app.dependency_overrides[client_factory] = lambda: lambda _: fake.client
        app.dependency_overrides[session_factory] = lambda: lambda: nullcontext(db)
        return fake

    yield plug


@pytest.fixture
def hand_ids(api: TestClient, db: Session) -> list[int]:
    """Trois mains de la même session, la deuxième allant à l'abattage."""
    bodies = [WALK, SHOWDOWN, WALK]
    return [
        add_hand(api, db, make_hand(body, rank=rank, date=f"2026/01/10 20:0{rank}:00"))
        for rank, body in enumerate(bodies, start=1)
    ]


@pytest.fixture
def alice(db: Session, hand_ids: list[int]) -> int:
    return db.scalar(select(Player.id).where(Player.pseudo == "Alice"))


def follow(api: TestClient, path: str, body: dict[str, Any]) -> list[dict[str, Any]]:
    response = api.post(path, json=body)
    assert response.status_code == 200, response.text
    return [json.loads(line) for line in response.text.splitlines()]


# Joueurs


def test_players_are_shown_as_they_were_before_the_hand(
    api: TestClient, hand_ids: list[int], alice: int
) -> None:
    def alice_at(hand_id: int, **params: Any) -> dict[str, Any]:
        players = api.get(f"/hands/{hand_id}/players", params=params).json()
        assert len(players) == 6
        return next(player for player in players if player["player_id"] == alice)

    first = alice_at(hand_ids[0])
    assert (first["general"], first["session"], first["previous_hands"]) == (None, None, [])

    third = alice_at(hand_ids[2])
    assert (third["general"]["hands"], third["session"]["session_hands"]) == (2, 2)
    assert [hand["hand_id"] for hand in third["previous_hands"]] == [hand_ids[1], hand_ids[0]]
    assert third["previous_total"] == 2

    everything = alice_at(hand_ids[0], all_hands=True)
    assert (everything["general"]["hands"], everything["session"]["session_hands"]) == (3, 3)
    assert everything["previous_total"] == 0
    assert api.get("/hands/999999999/players").status_code == 404


# État du coach


def test_decisions_and_odds_need_no_analysis(api: TestClient, hand_ids: list[int]) -> None:
    state = api.get(f"/hands/{hand_ids[1]}/coach").json()
    assert [item["required_equity"] for item in state["decisions"]] == [
        None,
        31.58,
        25.64,
        None,
        None,
    ]
    assert (state["analysis"], state["analysis_running"], state["exchanges"]) == (None, False, [])
    assert api.get(f"/hands/{hand_ids[0]}/coach").json()["decisions"] == []
    assert api.get("/hands/999999999/coach").status_code == 404


def test_requests_in_progress_are_visible(
    api: TestClient, db: Session, hand_ids: list[int]
) -> None:
    for kind, question in (("hand", None), ("question", "Et la river ?")):
        db.add(
            CoachRun(
                kind=kind,
                hand_id=hand_ids[1],
                question=question,
                model="m",
                prompt_version="1",
                status="running",
                started_at=datetime.now(UTC),
            )
        )
    db.flush()
    state = api.get(f"/hands/{hand_ids[1]}/coach").json()
    assert (state["analysis_running"], state["pending_question"]) == (True, "Et la river ?")
    assert api.get(f"/hands/{hand_ids[2]}/coach").json()["analysis_running"] is False


# Suivi en direct


def test_analysis_can_be_followed(
    api: TestClient, coach: Any, hand_ids: list[int], alice: int
) -> None:
    coach(equity_calls(), answer(review(alice)))
    path = f"/hands/{hand_ids[1]}/analysis/stream"
    *events, last = follow(api, path, {})
    # Le texte s'affiche pendant l'écriture, sans le JSON qui l'entoure.
    steps = [event for event in events if event["type"] == "step"]
    drafts = [event["text"] for event in events if event["type"] == "draft"]
    assert len(drafts) == 2 and drafts[0].startswith("Décision 1 : ")
    assert len(drafts[0]) < len(drafts[1]) and drafts[1].endswith("Main bien jouée.")
    assert "{" not in drafts[1] and events[len(steps) :] == events[-2:]
    assert [event["tool"] for event in steps] == [
        "pot_odds",
        "pot_odds",
        "get_hand",
        *["get_player_profile"] * 5,
        "get_average_opponent",
        None,
        *["calc_equity"] * 4,
        None,
    ]
    assert last["type"] == "done"
    assert last["result"] == api.get(f"/hands/{hand_ids[1]}/coach").json()["analysis"]
    # Déjà enregistrée : aucune étape, aucun appel payant.
    assert [event["type"] for event in follow(api, path, {})] == ["done"]


def test_answer_is_written_piece_by_piece(api: TestClient, coach: Any) -> None:
    coach([text("Je regarde."), tool("pot_odds", pot=15, to_call=5)], [text("Il faut 25 %.")])
    events = follow(api, "/coach/questions/stream", {"question": "Quelle cote ?"})
    assert [(event["type"], event.get("text") or event.get("tool")) for event in events[:-1]] == [
        ("step", None),
        ("text", "Je regarde."),
        ("step", "pot_odds"),
        ("step", None),
        ("text", "Il faut 25 %."),
    ]
    assert events[-1]["result"]["answer"] == "Il faut 25 %."
    assert events[-1]["result"]["unverified_numbers"] == []


@pytest.mark.parametrize(
    ("path", "body", "status"),
    [
        ("/hands/999999999/analysis/stream", {}, 404),
        ("/coach/questions/stream", {"question": "?", "hand_id": 999_999_999}, 404),
        ("/coach/questions/stream", {"question": "?"}, 503),
    ],
)
def test_failures_end_the_stream(
    api: TestClient, coach: Any, path: str, body: dict[str, Any], status: int
) -> None:
    coach(httpx2.ConnectError("coupé"))
    last = follow(api, path, body)[-1]
    assert (last["type"], last["status"]) == ("error", status)


def test_an_unexpected_crash_stays_private(
    api: TestClient, coach: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    def crash(*_: Any) -> None:
        raise RuntimeError("secret")

    coach()
    monkeypatch.setattr(coach_api, "answer_question", crash)
    (last,) = follow(api, "/coach/questions/stream", {"question": "?"})
    assert last["status"] == 500 and "secret" not in last["detail"]


def test_a_web_page_cannot_spend_money(api: TestClient, coach: Any, hand_ids: list[int]) -> None:
    fake = coach()
    plain = {"content-type": "text/plain"}
    for path in (f"/hands/{hand_ids[1]}/analysis/stream", "/coach/questions/stream"):
        body = '{"question": "?"}'
        assert api.post(path, content=body, headers=plain).status_code == 422
    assert fake.requests == []


# Questions sur une main


def test_questions_keep_the_context_of_the_hand(
    api: TestClient, coach: Any, hand_ids: list[int], alice: int
) -> None:
    hand_id = hand_ids[1]
    coach(equity_calls(), answer(review(alice, summary="Bien joué au flop.")))
    follow(api, f"/hands/{hand_id}/analysis/stream", {})

    def ask(question: str) -> dict[str, Any]:
        response = api.post("/coach/questions", json={"question": question, "hand_id": hand_id})
        assert response.status_code == 200, response.text
        return response.json()

    fake = coach(
        [tool("calc_equity", hero="Ah Kd", villain_range="KK", board="")],
        [text("Contre KK, tu as 30 %.")],
        [text("Oui, 25,64 % suffisent, et 12 bb.")],
    )
    ask("Et contre KK ?")
    second = ask("Le call au flop était bon ?")
    # La cote vient de l'analyse affichée ; 12 bb ne vient de nulle part.
    assert second["unverified_numbers"] == ["12"]

    [asked] = fake.requests[-1]["messages"]
    for expected in ("Bien joué au flop.", "Et contre KK ?", "Contre KK, tu as 30 %."):
        assert expected in asked["content"]
    assert asked["content"].endswith("Question : Le call au flop était bon ?")
    # La fin du coup reste cachée.
    sent = json.dumps(fake.requests[-1]["messages"])
    assert "Qs Qh" not in sent and "result_bb" not in sent

    shown = api.get(f"/hands/{hand_id}/coach").json()["exchanges"]
    assert [item["question"] for item in shown] == ["Et contre KK ?", "Le call au flop était bon ?"]
    assert api.get(f"/hands/{hand_ids[2]}/coach").json()["exchanges"] == []


def test_a_failed_question_is_not_remembered(
    api: TestClient, coach: Any, hand_ids: list[int]
) -> None:
    fake = coach("refusal", "refusal", [text("Voilà.")])
    body = {"question": "Première ?", "hand_id": hand_ids[1]}
    assert api.post("/coach/questions", json=body).status_code == 502
    assert api.post("/coach/questions", json=body | {"question": "Seconde ?"}).status_code == 200
    assert "Première ?" not in json.dumps(fake.requests[-1]["messages"], ensure_ascii=False)
