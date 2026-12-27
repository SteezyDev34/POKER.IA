"""Question libre posée au coach."""

import anthropic
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.coach.agent import Conversation, check_session_is_over, prompt_version, recorded_run
from app.coach.numbers import quantities, unverified_numbers
from app.db.models import RunKind


class Answer(BaseModel):
    run_id: int
    answer: str
    # Chiffres de la réponse qui ne viennent ni d'un outil ni de la question.
    unverified_numbers: list[str]


def answer_question(client: anthropic.Anthropic, db: Session, question: str) -> Answer:
    check_session_is_over(db)
    with recorded_run(db, RunKind.QUESTION, prompt_version(), question=question) as run:
        conversation = Conversation(client, db, run)
        text = conversation.ask(question)
        asked = [float(number.replace(",", ".")) for number in quantities(question)]
        answer = Answer(
            run_id=run.id,
            answer=text,
            unverified_numbers=unverified_numbers([text], [*conversation.known_numbers(), *asked]),
        )
        run.result = answer.model_dump(mode="json")
    return answer
