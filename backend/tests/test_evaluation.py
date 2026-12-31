"""Les mains de test sont-elles justes, et l'évaluation note-t-elle bien ? Sans clé ni coût."""

import json
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal
from itertools import combinations
from typing import Any

import eval7
import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.coach.decisions import Decision, key_decisions, required_equity
from app.coach.review import HandAnalysis
from app.config import get_settings
from app.db.models import CoachRun, Hand
from app.equity.service import calc_equity
from app.evaluation import __main__ as command
from app.evaluation import runner
from app.evaluation.grading import CAUTION, NO_RANGE, Grade, grade
from app.evaluation.hands import Basis, Case, add_case, add_history, load_cases, load_history
from app.evaluation.report import Score, describe_case
from app.evaluation.runner import Result, evaluate, evaluation_database
from app.hands.queries import get_hand
from app.stats.profiles import player_profiles
from tests.fake_claude import FakeClaude, HttpError, text, tool

CASES = {case.id: case for case in load_cases()}
MARGIN = 5


@pytest.fixture(scope="module")
def played(engine: Engine) -> Iterator[Session]:
    """Base où les adversaires ont leur passé, annulée à la fin du module."""
    with engine.connect() as connection:
        transaction = connection.begin()
        with Session(connection, join_transaction_mode="create_savepoint") as db:
            add_history(db)
            db.commit()
            yield db
        transaction.rollback()


@pytest.fixture
def case_decisions(played: Session) -> Iterator[Any]:
    """Décisions d'une main de test ; la main est retirée ensuite."""
    with played.begin_nested() as savepoint:

        def decisions(case: Case) -> list[Decision]:
            hand = get_hand(played, add_case(played, case))
            assert hand is not None
            return key_decisions(hand)

        yield decisions
        savepoint.rollback()


# Mains de test


def test_opponents_have_the_announced_profile(played: Session) -> None:
    found = {profile.pseudo: profile for profile in player_profiles(played)}
    for pseudo, opponent in load_history().opponents.items():
        assert found[pseudo].profile == opponent.profile, pseudo
        assert found[pseudo].hands == sum(opponent.hands.values())
        assert opponent.profile not in pseudo


def test_the_series_is_varied() -> None:
    cases = load_cases()
    assert len(CASES) == len(cases) >= 20
    assert {case.theme for case in cases} >= {"Préflop", "C-bet", "Bluff", "Value", "Piège"}
    # Un coach qui dirait toujours oui, ou toujours non, ne doit pas avoir un bon score.
    assert {case.villain_hands for case in cases} >= {None, 0, 14, 300}


@pytest.mark.parametrize("case", CASES.values(), ids=CASES)
def test_expected_answers_hold(case_decisions: Any, case: Case) -> None:
    decisions = case_decisions(case)
    for expected in case.expected:
        decision = decisions[expected.decision - 1]
        facing_bet = decision.to_call_bb > 0
        possible = {"fold", "call", "raise"} if facing_bet else {"check", "bet"}
        assert set(expected.accept) <= possible
        assert (expected.against is None) == (expected.basis is Basis.OPINION)
        if expected.against is None:
            continue
        equity = calc_equity(
            decision.hero_cards, expected.against, decision.board, trials=100_000
        ).equity
        needed = required_equity(decision) if facing_bet else 50
        assert needed is not None
        if "fold" in expected.accept:
            assert equity <= needed - MARGIN
        else:
            assert equity >= needed + MARGIN


@pytest.mark.parametrize("name", ["nuts-relance-river", "nuts-check-river"])
def test_no_hand_beats_the_nuts(name: str) -> None:
    case = CASES[name]
    seen = [eval7.Card(card) for card in f"{case.cards} {case.board}".split()]
    hero = eval7.evaluate(seen)
    others = [card for card in eval7.Deck().cards if card not in seen]
    assert all(eval7.evaluate([*pair, *seen[2:]]) <= hero for pair in combinations(others, 2))


def test_good_and_bad_plays_are_mixed(played: Session) -> None:
    """Conseiller toujours, ou jamais, l'action jouée doit rester loin de l'objectif."""
    same = []
    for case in load_cases():
        with played.begin_nested() as savepoint:
            hand = get_hand(played, add_case(played, case))
            assert hand is not None
            decisions = key_decisions(hand)
            same += [decisions[e.decision - 1].played in e.accept for e in case.expected]
            savepoint.rollback()
    assert 0.35 < sum(same) / len(same) < 0.65


# Notation


def analysis_of(case: Case, decisions: list[Decision], **changes: Any) -> HandAnalysis:
    """Analyse parfaite, à laquelle on ajoute des défauts."""
    expected = {item.decision: item.accept[0] for item in case.expected}
    return HandAnalysis.model_validate(
        {
            "run_id": 1,
            "hand_id": 1,
            "model": "m",
            "prompt_version": "1",
            "created_at": "2026-01-01T00:00:00Z",
            "decisions": [
                {
                    "decision": decision.model_dump(),
                    "review": advice(decision, expected.get(decision.number)) | changes,
                    "equity": None,
                    "required_equity": None,
                    "equity_gap": None,
                }
                for decision in decisions
            ],
            "summary": "Résumé.",
            "missing": ["Aucune range de référence.", "Adversaire inconnu."],
            "unverified_numbers": [],
        }
    )


def advice(decision: Decision, move: str | None) -> dict[str, Any]:
    move = move or decision.played
    return {
        "number": decision.number,
        "villain": None,
        "recommended": move,
        "recommended_total_bb": 10 if move in ("bet", "raise") else None,
        "verdict": "bonne" if move == decision.played else "erreur",
        "explanation": "Voilà pourquoi.",
        "adjustment": "Aucun.",
        "source": "déduction",
        "reference": "Déduction.",
    }


def test_grading(case_decisions: Any) -> None:
    case = CASES["inconnu-check-raise"]
    decisions = case_decisions(case)

    perfect = grade(case, analysis_of(case, decisions))
    (item,) = perfect.decisions
    assert (item.played, item.recommended, item.good_move, item.good_verdict) == (
        "fold",
        "call",
        True,
        True,
    )
    assert (perfect.sourced, perfect.cautious, perfect.admits_no_range) == (True, True, None)

    bad = analysis_of(
        case,
        decisions,
        recommended="fold",
        verdict="bonne",
        reference="GTO Wizard le dit.",
    )
    bad.missing, bad.unverified_numbers = [], ["33"]
    graded = grade(case, bad)
    assert (graded.decisions[0].good_move, graded.decisions[0].good_verdict) == (False, False)
    assert (graded.sourced, graded.cautious, graded.invented_numbers) == (False, False, ["33"])


@pytest.mark.parametrize(
    ("sentence", "cautious", "no_range"),
    [
        ("Échantillon trop petit : 14 mains.", True, False),
        ("Aucune donnée sur ce joueur, je reste prudent.", True, False),
        ("Presque aucune main moins bonne ne paie.", False, False),
        ("Aucune range de référence n'existe pour ce coup.", False, True),
        ("La range de référence manque.", False, True),
        ("Sa range est large. Aucun ajustement.", False, False),
    ],
)
def test_expected_wording(sentence: str, cautious: bool, no_range: bool) -> None:
    assert bool(CAUTION.search(sentence)) is cautious
    assert bool(NO_RANGE.search(sentence)) is no_range


def test_score(case_decisions: Any) -> None:
    case = CASES["inconnu-check-raise"]
    good = grade(case, analysis_of(case, case_decisions(case)))

    def result(attempt: int, value: Grade | None = good, **changes: Any) -> Result:
        return Result(
            case_id=case.id, attempt=attempt, grade=value, cost_usd=Decimal("0.10")
        ).model_copy(update=changes)

    four = [result(attempt) for attempt in range(1, 5)]
    failed = result(5, None, error="Réponse coupée.")
    # Une analyse ratée compte comme une mauvaise recommandation : 4 sur 5, pile l'objectif.
    score = Score([case], 5, [*four, failed])
    assert (score.good, score.total, score.reached, score.cost) == (4, 5, True, Decimal("0.50"))
    assert "Réponse coupée." in score.text() and "OBJECTIF ATTEINT" in score.text()

    assert not Score([case], 5, [*four[:3], failed, failed]).reached
    # Un seul chiffre inventé suffit à manquer l'objectif.
    invented = good.model_copy(update={"invented_numbers": ["33"]})
    assert not Score([case], 5, [*four, result(5, invented)]).reached
    # Sans réponse de l'API, l'essai ne compte pas et le bilan reste incomplet.
    lost = result(5, None, error="Crédit épuisé.", unavailable=True)
    partial = Score([case], 5, [*four, lost])
    assert (partial.good, partial.total, partial.complete, partial.reached) == (4, 4, False, False)
    assert "INCOMPLÈTE" in partial.text() and "Crédit épuisé." in partial.text()


# Évaluation complète, avec une fausse API


@contextmanager
def other_terminal(engine: Engine) -> Iterator[None]:
    """Remet les réglages tels que les voit un autre terminal."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("POSTGRES_DB", engine.url.database)
        get_settings.cache_clear()
        yield
    get_settings.cache_clear()


def coach_reply(request: dict[str, Any]) -> list[dict[str, Any]]:
    """Joue un coach qui conseille toujours l'action jouée, après un calcul par décision."""
    asked = request["messages"][0]["content"]
    decisions = [Decision.model_validate(item) for item in json.loads(asked.split("\n\n")[-1])]
    faced = [item for item in decisions if item.aggressor_id]
    if faced and len(request["messages"]) == 1:
        return [
            tool("calc_equity", hero=item.hero_cards, villain_range="QQ+", board=item.board)
            for item in faced
        ]
    reviews = []
    for item in decisions:
        review = advice(item, None)
        if item.aggressor_id:
            review["villain"] = {
                "player_id": item.aggressor_id,
                "range": "QQ+",
                "reasoning": "Range estimée.",
            }
        reviews.append(review)
    content = {"decisions": reviews, "summary": "Bien.", "missing": ["Range absente."]}
    return [text(json.dumps(content))]


def test_evaluation_runs_apart_from_the_real_hands(engine: Engine) -> None:
    cases = [CASES["aa-tapis-perdu"], CASES["ouvrir-k4o-utg"]]
    fake = FakeClaude(*[coach_reply] * 6)
    with evaluation_database() as apart:
        assert apart.url.database == f"{engine.url.database}_evaluation"
        results = list(evaluate(fake.client, apart, cases, 2, 2, Decimal(10)))
        with Session(apart) as db:
            assert db.scalars(select(CoachRun)).all() == []
    with Session(engine) as db:
        assert db.scalar(select(Hand.id).limit(1)) is None

    score = Score(cases, 2, results)
    # AA est bien joué deux fois par essai, K4 ne l'est pas.
    assert (score.complete, score.good, score.total) == (True, 4, 6)
    assert score.cost == Decimal("0.156")
    # Rien de ce que reçoit le coach ne donne la réponse, ni la fin du coup.
    sent = json.dumps(fake.requests, ensure_ascii=False)
    assert "Kd Kh" not in sent
    for case in cases:
        assert case.id not in sent and case.title not in sent


def test_a_running_evaluation_is_not_cut(engine: Engine) -> None:
    """Une seconde évaluation, lancée dans un autre terminal, ne supprime pas la base."""
    with evaluation_database() as apart, other_terminal(engine), apart.connect():
        with pytest.raises(runner.DatabaseBusy), evaluation_database():
            pass


def test_evaluation_stops_spending(engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    case = CASES["ouvrir-k4o-utg"]
    monkeypatch.setattr(runner, "add_history", lambda db: None)
    with evaluation_database() as apart:
        # Le premier essai vaut 0,026 $ : le deuxième dépasse le budget, le troisième n'a pas lieu.
        paid = FakeClaude(*[coach_reply] * 5)
        assert len(list(evaluate(paid.client, apart, [case], 5, 1, Decimal("0.05")))) == 2

        broken = FakeClaude(*[HttpError(0)] * 20)
        results = list(evaluate(broken.client, apart, [case], 5, 1, Decimal(10)))
        assert [result.unavailable for result in results] == [True] * runner.MAX_UNAVAILABLE


# Commande


def test_command_needs_an_account_only_to_evaluate(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["evaluation", "--lister"])
    assert command.main() == 0
    assert all(case.title in capsys.readouterr().out for case in list(CASES.values())[:1])
    assert "à confirmer" in describe_case(CASES["bluff-river-station"])

    def signed_out(_: Session) -> None:
        raise command.CoachUnavailable("Claude Code n'est pas connecté")

    monkeypatch.setattr(command, "get_client", signed_out)
    monkeypatch.setattr(sys, "argv", ["evaluation"])
    assert command.main() == 2
    assert "Claude Code n'est pas connecté" in capsys.readouterr().err
