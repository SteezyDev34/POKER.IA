import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.coach import client_factory
from app.coach import agent, claude_code
from app.coach.agent import BRIEF, PROMPT
from app.coach.claude_code import ANSWER_TOOL, ClaudeCode
from app.coach.decisions import is_weak, key_decisions
from app.coach.numbers import numbers_in, unverified_numbers
from app.coach.review import SCHEMA, saved_analysis
from app.coach.tools import tool_definitions
from app.config import get_settings
from app.db.models import CoachRun, CoachSpeed, Hand, HandPlayer, Player, RunStatus
from app.hands.queries import get_hand
from app.main import app
from tests.fake_claude import FakeClaude, HttpError, text, tool
from tests.winamax_hands import SHOWDOWN, WALK, make_hand

RANGE = "QQ+, AKs, AKo"
BOARDS = ["", "", "As 9c 4h", "As 9c 4h 2d", "As 9c 4h 2d Jc"]


def add_hand(api: TestClient, db: Session, content: str) -> int:
    response = api.post("/imports", files=[("files", ("main.txt", content))])
    assert response.json()["added"] == 1
    return db.scalars(select(Hand.id).order_by(Hand.id.desc())).first()


@pytest.fixture
def hand_id(api: TestClient, db: Session) -> int:
    return add_hand(api, db, make_hand(SHOWDOWN))


@pytest.fixture
def alice(db: Session, hand_id: int) -> int:
    return db.scalar(select(Player.id).where(Player.pseudo == "Alice"))


def equity_calls() -> list[dict[str, Any]]:
    """Un calcul par décision, sauf l'ouverture, où personne n'a encore relancé."""
    return [
        tool("calc_equity", hero="Ah Kd", villain_range=RANGE, board=board) for board in BOARDS[1:]
    ]


def review(alice: int, **changes: Any) -> dict[str, Any]:
    """Réponse complète et valide pour la main SHOWDOWN."""
    moves = [("raise", 3), ("call", None), ("call", None), ("check", None), ("bet", 20)]
    return {
        "decisions": [
            {
                "number": number,
                "villain": {"player_id": alice, "range": RANGE, "reasoning": "Surrelance serrée."}
                if number > 1
                else None,
                "recommended": move,
                "recommended_total_bb": total,
                "verdict": "bonne",
                "explanation": "Bonne main.",
                "adjustment": "Aucun : trop peu de mains.",
                "source": "déduction",
                "reference": "Déduction : aucune range de référence.",
            }
            for number, (move, total) in enumerate(moves, start=1)
        ],
        "summary": "Main bien jouée.",
        "missing": [],
    } | changes


def answer(content: dict[str, Any]) -> list[dict[str, Any]]:
    return [text(json.dumps(content))]


def analyse(api: TestClient, hand_id: int, refresh: bool = False) -> Any:
    return api.post(f"/hands/{hand_id}/analysis", json={"refresh": refresh})


# Décisions à revoir


def test_key_decisions_show_what_the_hero_saw(db: Session, hand_id: int, alice: int) -> None:
    hand = get_hand(db, hand_id)
    assert hand is not None
    decisions = key_decisions(hand)

    assert [decision.board for decision in decisions] == BOARDS
    assert [(d.played, d.played_total_bb, d.to_call_bb, d.pot_before_bb) for d in decisions] == [
        ("raise", 3, 1, 1.5),
        ("call", 9, 6, 13),
        ("call", 10, 10, 29),
        ("check", 0, 0, 39),
        ("bet", 20, 0, 39),
    ]
    assert [d.aggressor_id for d in decisions] == [None, alice, alice, None, None]
    assert [len(d.opponents) for d in decisions] == [5, 1, 1, 1, 1]
    assert (decisions[2].hero_stack_left_bb, decisions[2].opponents[0].stack_left_bb) == (91, 81)


def test_obvious_preflop_folds_are_ignored(api: TestClient, db: Session) -> None:
    walk = get_hand(db, add_hand(api, db, make_hand(WALK)))
    assert walk is not None and key_decisions(walk) == []
    kept = get_hand(db, add_hand(api, db, make_hand(WALK.replace("7c 2d", "7c 7d"), rank=2)))
    assert kept is not None and [d.played for d in key_decisions(kept)] == ["fold"]


@pytest.mark.parametrize(
    ("cards", "weak"),
    [
        ("7c 2d", True),
        ("Kc 4c", True),
        ("Tc 8d", True),
        ("2c 2d", False),
        ("Ac 2d", False),
        ("Jd Tc", False),
        ("6h 5h", False),
        ("8h 6h", False),
        (None, False),
    ],
)
def test_weak_hands(cards: str | None, weak: bool) -> None:
    assert is_weak(cards) is weak


# Chiffres


def test_numbers_must_come_from_a_tool() -> None:
    known = list(numbers_in({"equity": 41.27, "player_id": 77, "stats": [{"raw": 25}]}))
    assert known == [41.27, 25]
    texts = ["41 % puis 41,3 %, 41.27% et 25 bb", "42 %, 41,2 %, 77 %, 3-bet, 12 mains, 42 %"]
    assert unverified_numbers(texts, known) == ["42", "41,2", "77"]


# Questions


def test_question_runs_the_tools_and_leaves_a_trace(api: TestClient, coach: Any) -> None:
    fake = coach(
        [tool("pot_odds", pot=2, to_call=5)],
        [text("Je calcule."), tool("calc_equity", hero="Ah Kd", villain_range="QQ", board="")],
        lambda request: [text(f"Ton equity est de {equity(request)} %. Mise 33 % du pot.")],
    )

    def equity(request: dict[str, Any]) -> float:
        return json.loads(request["messages"][-1]["content"][0]["content"])["equity"]

    response = api.post("/coach/questions", json={"question": "Mon equity avec AK ?"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert "Ton equity est de 43" in body["answer"]
    assert body["unverified_numbers"] == ["33"]

    # L'erreur de l'outil est rendue au modèle, et l'historique ne fait que s'allonger.
    first, second, third = fake.requests
    assert PROMPT in first["system"] and first["output_config"] == {"effort": "low"}
    refused = second["messages"][-1]["content"][0]
    assert refused["is_error"] and "trop petit" in refused["content"]
    assert third["messages"][: len(second["messages"])] == second["messages"]

    run = api.get(f"/coach/runs/{body['run_id']}").json()
    assert (run["status"], run["question"]) == ("done", "Mon equity avec AK ?")
    assert [(step["kind"], step["name"], step["is_error"]) for step in run["steps"]] == [
        ("model", "claude-opus-5-6", False),
        ("tool", "pot_odds", True),
        ("model", "claude-opus-5-6", False),
        ("tool", "calc_equity", False),
        ("model", "claude-opus-5-6", False),
    ]
    assert run["steps"][3]["arguments"]["villain_range"] == "QQ"
    # 1000 × 4 $ + 2000 × 5 $ + 10000 × 0,20 $ + 500 × 20 $ par million, trois fois.
    assert Decimal(run["steps"][0]["cost_usd"]) == Decimal("0.026")
    assert Decimal(run["cost_usd"]) == Decimal("0.078")
    assert api.get("/coach/runs/999999999").status_code == 404


def test_loop_stops_at_the_limit(
    api: TestClient, db: Session, coach: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "coach_max_iterations", 3)
    fake = coach(*[[tool("pot_odds", pot=15, to_call=5)]] * 5)
    response = api.post("/coach/questions", json={"question": "Boucle"})
    assert response.status_code == 502
    assert "Arrêt après 3 appels" in response.json()["detail"]
    assert len(fake.requests) == 3
    run = db.scalars(select(CoachRun)).one()
    assert (run.status, len(run.steps)) == (RunStatus.FAILED, 6)
    assert run.error == response.json()["detail"]


def test_a_crashing_tool_does_not_stop_the_coach(
    api: TestClient, coach: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    def crash(*_: Any) -> None:
        raise RuntimeError("secret")

    monkeypatch.setattr(agent, "run_tool", crash)
    fake = coach([tool("pot_odds", pot=15, to_call=5)], [text("Sans la cote.")])
    assert api.post("/coach/questions", json={"question": "?"}).json()["answer"] == "Sans la cote."
    result = fake.requests[1]["messages"][-1]["content"][0]
    assert result["is_error"] and "secret" not in result["content"]


LIMIT_HEADERS = {
    "anthropic-ratelimit-unified-status": "rejected",
    "anthropic-ratelimit-unified-reset": "1893456000",
    "anthropic-ratelimit-unified-representative-claim": "five_hour",
}


@pytest.mark.parametrize(
    ("reply", "code", "message"),
    [
        (HttpError(401), 503, "claude auth login"),
        (HttpError(400), 503, "erreur 400"),
        (HttpError(404), 503, "COACH_MODEL"),
        (HttpError(429), 503, "limite les demandes"),
        (HttpError(429, LIMIT_HEADERS), 503, "Limite de ton forfait Claude atteinte jusqu'au"),
        (HttpError(529), 503, "saturé"),
        (HttpError(0), 503, "connexion internet"),
        ("refusal", 502, "refusé"),
        ("max_tokens", 502, "trop longue"),
        ("schema_enforcement_failed", 502, "format demandé"),
        ("end_turn", 502, "vide"),
    ],
)
def test_failures_are_explained_and_recorded(
    api: TestClient, db: Session, coach: Any, reply: Any, code: int, message: str
) -> None:
    # Claude Code redemande parfois, jusqu'à trois fois.
    coach(*[reply] * 4)
    response = api.post("/coach/questions", json={"question": "?"})
    assert response.status_code == code and message in response.json()["detail"], response.text
    run = db.scalars(select(CoachRun)).one()
    assert run.status == RunStatus.FAILED and run.steps


def signed_in(monkeypatch: pytest.MonkeyPatch, method: str | None) -> None:
    status = json.dumps({"loggedIn": method is not None, "authMethod": method or "none"})
    monkeypatch.setattr(
        claude_code.subprocess, "run", lambda *_, **__: SimpleNamespace(stdout=status)
    )


@pytest.mark.parametrize(
    ("method", "problem"),
    [(None, "claude auth login"), ("api_key", "payant à l'usage"), ("claude.ai", None)],
)
def test_the_coach_needs_a_subscription(
    api: TestClient,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
    method: str | None,
    problem: str | None,
) -> None:
    signed_in(monkeypatch, method)
    assert api.get("/settings").json()["coach_ready"] is (problem is None)
    if problem is None:
        assert claude_code.get_client(db) == ClaudeCode()
    else:
        response = api.post("/coach/questions", json={"question": "?"})
        assert response.status_code == 503 and problem in response.json()["detail"]


def test_the_user_can_choose_the_api(
    api: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    signed_in(monkeypatch, "claude.ai")
    assert api.put("/settings/coach", json={"provider": "autre"}).status_code == 422

    monkeypatch.setattr(get_settings(), "anthropic_api_key", SecretStr(""))
    assert api.put("/settings/coach", json={"speed": "deep"}).json()["coach_speed"] == "deep"
    chosen = api.put("/settings/coach", json={"provider": "api"}).json()
    assert chosen["coach_speed"] == "deep"
    assert (chosen["coach_provider"], chosen["coach_ready"]) == ("api", False)
    assert "ANTHROPIC_API_KEY" in chosen["coach_problem"]

    # La clé choisie sert, même si un abonnement est connecté, et ne s'affiche nulle part.
    monkeypatch.setattr(get_settings(), "anthropic_api_key", SecretStr("sk-secrete"))
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "abonnement")
    settings = api.get("/settings")
    assert settings.json()["coach_ready"] and "sk-secrete" not in settings.text
    client = claude_code.get_client(db)
    assert "sk-secrete" not in repr(client)
    fake = FakeClaude([text("Voilà.")], *[HttpError(401)] * 4)
    address = {
        name: fake.client.environment[name]
        for name in ("ANTHROPIC_BASE_URL", "NO_PROXY", "CLAUDE_CONFIG_DIR")
    }
    plugged = ClaudeCode(client.provider, client.environment | address, client.speed)
    app.dependency_overrides[client_factory] = lambda: lambda _: plugged
    assert api.post("/coach/questions", json={"question": "?"}).status_code == 200
    headers = json.dumps(fake.requests[0]["headers"])
    assert "sk-secrete" in headers and "abonnement" not in headers
    asked = fake.requests[0]
    assert asked["output_config"] == {"effort": "medium"} and BRIEF not in asked["system"]
    refused = api.post("/coach/questions", json={"question": "?"}).json()["detail"]
    assert "Clé API refusée" in refused

    assert api.put("/settings/coach", json={"provider": "claude_code"}).json()["coach_ready"]


def test_sign_in_is_read_from_the_real_program(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "")
    # Une clé oubliée dans le terminal ne doit pas servir.
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-oubliee")
    assert "n'est pas connecté" in (claude_code.sign_in_problem() or "")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "abonnement")
    assert claude_code.sign_in_problem() is None


def test_claude_code_only_gets_our_tools(
    api: TestClient, coach: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-oubliee")
    fake = coach([text("Voilà.")])
    question = "/help @/etc/hostname"
    assert api.post("/coach/questions", json={"question": question}).status_code == 200
    asked = fake.requests[0]
    assert set(asked["tools"]) == {tool["name"] for tool in tool_definitions()}
    assert asked["messages"][0]["content"] == f"Question : {question}"
    assert "sk-oubliee" not in json.dumps(asked["headers"])


def test_a_web_page_cannot_spend_money(api: TestClient, coach: Any, hand_id: int) -> None:
    """Sans corps JSON déclaré, le navigateur laisserait passer la demande d'un autre site."""
    fake = coach()
    plain = {"content-type": "text/plain"}
    assert api.post(f"/hands/{hand_id}/analysis").status_code == 422
    assert api.post(f"/hands/{hand_id}/analysis", content="{}", headers=plain).status_code == 422
    asked = api.post("/coach/questions", content='{"question": "?"}', headers=plain)
    assert asked.status_code == 422
    assert fake.requests == []


# Analyse d'une main


def test_analysis_takes_every_number_from_the_journal(
    api: TestClient, coach: Any, hand_id: int, alice: int
) -> None:
    fake = coach(equity_calls(), answer(review(alice)))
    response = analyse(api, hand_id)
    assert response.status_code == 200, response.text
    body = response.json()
    run = api.get(f"/coach/runs/{body['run_id']}").json()
    results = [
        (step["name"], json.loads(step["result"]))
        for step in run["steps"]
        if step["kind"] == "tool" and not step["is_error"]
    ]
    equities = [result["equity"] for name, result in results if name == "calc_equity"]
    odds = [result["required_equity"] for name, result in results if name == "pot_odds"]

    shown = body["decisions"]
    assert [item["equity"] for item in shown] == [None, *equities]
    assert [item["required_equity"] for item in shown] == [None, *odds, None, None]
    assert odds == [31.58, 25.64]
    assert shown[2]["equity_gap"] == pytest.approx(equities[1] - odds[1], abs=0.01)
    assert body["unverified_numbers"] == []
    assert len(fake.requests) == 2
    assert fake.requests[0]["tools"][ANSWER_TOOL]["input_schema"] == SCHEMA


def test_the_end_of_the_hand_is_hidden(
    api: TestClient, coach: Any, hand_id: int, alice: int
) -> None:
    fake = coach([tool("get_hand", hand_id=hand_id), *equity_calls()], answer(review(alice)))
    assert analyse(api, hand_id).status_code == 200
    sent = json.dumps(fake.requests[-1]["messages"])
    assert "Ah Kd" in sent
    assert "Qs" not in sent and "result_bb" not in sent and "rake_bb" not in sent


def test_opponents_are_known_from_the_start(
    api: TestClient, coach: Any, hand_id: int, alice: int
) -> None:
    """Une analyse ne demande que deux appels au modèle : l'equity, puis la réponse."""
    fake = coach(equity_calls(), answer(review(alice)))
    run_id = analyse(api, hand_id).json()["run_id"]
    first = fake.requests[0]
    assert BRIEF in first["system"] and "get_range" not in first["tools"]
    assert "get_player_profile :" in first["messages"][0]["content"]
    # Trop peu de mains sur eux : la moyenne des adversaires est donnée aussi.
    assert "get_average_opponent :" in first["messages"][0]["content"]
    steps = api.get(f"/coach/runs/{run_id}").json()["steps"]
    assert [step["kind"] for step in steps].count("model") == 2


def test_analysis_is_paid_once(
    api: TestClient,
    db: Session,
    coach: Any,
    hand_id: int,
    alice: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert api.get(f"/hands/{hand_id}/analysis").status_code == 404
    fake = coach(*[equity_calls(), answer(review(alice))] * 3)
    first = analyse(api, hand_id).json()
    assert analyse(api, hand_id).json() == first
    assert api.get(f"/hands/{hand_id}/analysis").json() == first
    assert len(fake.requests) == 2

    assert analyse(api, hand_id, refresh=True).json()["run_id"] > first["run_id"]
    # Une analyse rapide ne passe pas pour une analyse approfondie.
    claude_code.set_speed(db, CoachSpeed.DEEP)
    assert saved_analysis(db, hand_id, current_only=True) is None
    claude_code.set_speed(db, CoachSpeed.FAST)
    # Un autre modèle donne une autre analyse.
    monkeypatch.setattr(get_settings(), "coach_model", "autre-modele")
    other = analyse(api, hand_id).json()
    assert (other["model"], len(fake.requests)) == ("autre-modele", 6)
    assert api.get(f"/coach/runs/{other['run_id']}").json()["cost_usd"] is None


def test_wrong_answers_are_sent_back(api: TestClient, coach: Any, hand_id: int, alice: int) -> None:
    wrong = review(alice, summary="Tu gagnes 87,65 % du temps.")
    wrong["decisions"][0] |= {"source": "référence"}
    wrong["decisions"][1] |= {"villain": None}
    wrong["decisions"][2] |= {"recommended": "check"}
    wrong["decisions"][3]["villain"] = {"player_id": alice, "range": "22+", "reasoning": ""}
    wrong["decisions"][4] |= {"recommended_total_bb": None}
    fake = coach(equity_calls(), answer(wrong), answer(review(alice)))

    body = analyse(api, hand_id).json()
    assert body["summary"] == "Main bien jouée."
    correction = fake.requests[-1]["messages"][-1]["content"][-1]["text"]
    for expected in (
        "Décision 1 : aucun outil n'a renvoyé de référence",
        "Décision 2 : face à une mise, la range adverse est obligatoire",
        "Décision 3 : impossible de checker",
        "Décision 4 : aucun appel réussi à calc_equity",
        "Décision 5 : recommended_total_bb",
        "87,65",
    ):
        assert expected in correction


def test_a_number_without_source_is_flagged(
    api: TestClient, coach: Any, hand_id: int, alice: int
) -> None:
    stubborn = answer(review(alice, summary="Tu gagnes 87,65 % du temps."))
    coach(equity_calls(), stubborn, stubborn, stubborn)
    assert analyse(api, hand_id).json()["unverified_numbers"] == ["87,65"]


def test_an_incomplete_analysis_is_not_saved(
    api: TestClient, coach: Any, hand_id: int, alice: int
) -> None:
    short = answer(review(alice, decisions=[]))
    coach(equity_calls(), short, short, short)
    response = analyse(api, hand_id)
    assert response.status_code == 502 and "incomplète" in response.json()["detail"]
    assert api.get(f"/hands/{hand_id}/analysis").status_code == 404


def test_refused_without_paying(
    api: TestClient, db: Session, coach: Any, hand_id: int, alice: int
) -> None:
    fake = coach()
    assert analyse(api, 999_999_999).status_code == 404

    walk = analyse(api, add_hand(api, db, make_hand(WALK, rank=2)))
    assert walk.status_code == 409 and "Aucune décision" in walk.json()["detail"]

    hero = db.scalars(
        select(HandPlayer).where(HandPlayer.hand_id == hand_id, HandPlayer.est_heros)
    ).one()
    cards, hero.cartes = hero.cartes, None
    db.flush()
    assert "inconnues" in analyse(api, hand_id).json()["detail"]
    hero.cartes = cards

    run = CoachRun(
        kind="hand",
        hand_id=hand_id,
        model="m",
        prompt_version="1",
        status="running",
        started_at=datetime.now(UTC),
    )
    db.add(run)
    db.flush()
    assert "déjà en cours" in analyse(api, hand_id).json()["detail"]
    assert fake.requests == []

    # Une demande interrompue ne bloque pas pour toujours.
    run.started_at -= timedelta(hours=1)
    db.flush()
    coach(equity_calls(), answer(review(alice)))
    assert analyse(api, hand_id).status_code == 200


def test_a_hand_just_played_can_be_reviewed(
    api: TestClient, db: Session, coach: Any, hand_id: int, alice: int
) -> None:
    now = datetime.now(UTC)
    add_hand(api, db, make_hand(WALK, rank=2, date=f"{now:%Y/%m/%d %H:%M:%S}"))
    coach(equity_calls(), answer(review(alice)))
    assert analyse(api, hand_id).status_code == 200
    coach([text("Bien joué.")])
    assert api.post("/coach/questions", json={"question": "?"}).status_code == 200
