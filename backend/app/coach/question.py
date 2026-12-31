"""Question posée au coach, libre ou à propos d'une main."""

import json

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.coach.agent import Conversation, check_session_is_over, prompt_version, recorded_run
from app.coach.claude_code import ClaudeCode
from app.coach.decisions import key_decisions
from app.coach.events import Listener, ignore_events
from app.coach.numbers import numbers_in, quantities, unverified_numbers
from app.coach.review import saved_analysis
from app.db.models import CoachRun, RunKind, RunStatus, StepKind
from app.hands.queries import HandDetail, get_hand

# Échanges précédents rappelés au modèle : au-delà, chaque question consommerait de plus en plus.
MAX_REMEMBERED = 10


class Answer(BaseModel):
    run_id: int
    answer: str
    # Chiffres de la réponse qui ne viennent ni d'un outil ni de la question.
    unverified_numbers: list[str]


class Exchange(Answer):
    question: str


def hand_exchanges(db: Session, hand_id: int) -> list[Exchange]:
    """Questions déjà posées sur la main et leurs réponses, dans l'ordre."""
    return [_exchange(run) for run in _answered(db, hand_id)]


def _answered(db: Session, hand_id: int) -> list[CoachRun]:
    query = select(CoachRun).where(
        CoachRun.kind == RunKind.QUESTION,
        CoachRun.hand_id == hand_id,
        CoachRun.status == RunStatus.DONE,
    )
    return list(db.scalars(query.order_by(CoachRun.id)))


def _exchange(run: CoachRun) -> Exchange:
    return Exchange.model_validate({"question": run.question, **(run.result or {})})


def answer_question(
    client: ClaudeCode,
    db: Session,
    question: str,
    hand_id: int | None = None,
    listener: Listener = ignore_events,
) -> Answer | None:
    """Répond et enregistre l'échange. None : la main indiquée n'existe pas."""
    hand = None
    if hand_id is not None:
        hand = get_hand(db, hand_id)
        if hand is None:
            return None
    check_session_is_over(db)
    earlier = _answered(db, hand_id)[-MAX_REMEMBERED:] if hand_id is not None else []

    with (
        recorded_run(
            db, RunKind.QUESTION, prompt_version(), hand_id=hand_id, question=question
        ) as run,
        Conversation(client, db, run, listener=listener) as conversation,
    ):
        known = [float(number.replace(",", ".")) for number in quantities(question)]
        parts = []
        if hand is not None:
            opening, numbers = _hand_context(conversation, db, hand)
            parts.append(opening)
            known += numbers
        if earlier:
            past = [_exchange(run).model_dump(include={"question", "answer"}) for run in earlier]
            parts.append(
                "Questions déjà posées sur cette main, avec tes réponses :\n\n"
                f"{json.dumps(past, ensure_ascii=False)}"
            )
            known += [number for run in earlier for number in _journal_numbers(run)]

        text = conversation.ask("\n\n".join([*parts, f"Question : {question}"]))
        answer = Answer(
            run_id=run.id,
            answer=text,
            unverified_numbers=unverified_numbers([text], [*conversation.known_numbers(), *known]),
        )
        run.result = answer.model_dump(mode="json")
    return answer


def _journal_numbers(run: CoachRun) -> list[float]:
    """Chiffres donnés par les outils lors d'un échange précédent."""
    return [
        number
        for step in run.steps
        if step.kind is StepKind.TOOL and not step.is_error
        for source in (step.arguments, json.loads(step.result))
        for number in numbers_in(source)
    ]


def _hand_context(
    conversation: Conversation, db: Session, hand: HandDetail
) -> tuple[str, list[float]]:
    """Présente la main ouverte et son analyse, avec les chiffres que celle-ci contient."""
    content = conversation.call_tool("get_hand", {"hand_id": hand.id}).content
    decisions = [decision.model_dump(mode="json") for decision in key_decisions(hand)]
    parts = [
        "L'utilisateur a ouvert cette main terminée et pose des questions à son sujet. Réponds "
        "directement et brièvement, sans refaire toute l'analyse s'il ne la demande pas. Contenu "
        f"de la main, tel que le renvoie get_hand :\n\n{content}",
        f"Décisions du héros :\n\n{json.dumps(decisions, ensure_ascii=False)}",
    ]
    numbers = list(numbers_in(decisions))
    analysis = saved_analysis(db, hand.id)
    if analysis is not None:
        shown = analysis.model_dump(mode="json", include={"decisions", "summary", "missing"})
        parts.append(
            "Analyse que tu as déjà faite et que l'utilisateur a sous les yeux :\n\n"
            f"{json.dumps(shown, ensure_ascii=False)}"
        )
        numbers += numbers_in(shown)
    return "\n\n".join(parts), numbers
