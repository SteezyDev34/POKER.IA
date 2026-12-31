"""Questions posées dans le simulateur, sous le conseil du coach."""

import json
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.coach.advice import SIMULATION_PROMPT, line_of, rivals_of, running_run, shown_to_coach
from app.coach.agent import Conversation, prompt_version, recorded_run
from app.coach.claude_code import ClaudeCode
from app.coach.errors import CoachConflict
from app.coach.events import Listener, ignore_events
from app.coach.numbers import numbers_in
from app.coach.opponents import present_opponents
from app.coach.question import Answer, journal_numbers, reply
from app.db.models import CoachRun, Hand, RunKind, RunStatus
from app.simulator.service import describe_simulation, find_simulation

EUROS = re.compile(r"(\d+(?:[.,]\d+)?)\s*(€|euros?\b|centimes?\b)", re.IGNORECASE)


def euros_to_bb(text: str, big_blind: float) -> str:
    """« 0,10 € » devient « 5 bb » : le coach ne raisonne qu'en big blinds."""

    def convert(match: re.Match[str]) -> str:
        value = float(match[1].replace(",", "."))
        if match[2].lower().startswith("centime"):
            value /= 100
        return f"{round(value / big_blind, 2):g} bb".replace(".", ",")

    return EUROS.sub(convert, text)


def discuss(
    client: ClaudeCode,
    db: Session,
    simulation_id: int,
    question: str,
    listener: Listener = ignore_events,
) -> Answer | None:
    """Répond sur la décision en cours, déjà conseillée. None : la simulation n'existe pas."""
    simulation = find_simulation(db, simulation_id)
    if simulation is None:
        return None
    line = line_of(simulation)
    runs = [
        run
        for run in db.scalars(
            select(CoachRun)
            .where(CoachRun.simulation_id == simulation.id, CoachRun.status == RunStatus.DONE)
            .order_by(CoachRun.id)
        )
        if run.result and run.result["line"] == line
    ]
    advices = [run for run in runs if run.kind is RunKind.SIMULATION]
    if not advices:
        raise CoachConflict("Demande d'abord tes possibilités au coach pour cette décision.")
    if running_run(db, simulation.id):
        raise CoachConflict("Le coach réfléchit déjà à cette simulation.")
    advice = advices[-1]
    earlier = [run for run in runs if run.kind is RunKind.QUESTION]
    detail = describe_simulation(db, simulation)
    hand = db.get_one(Hand, simulation.hand_id)

    def in_bb(text: str) -> str:
        return euros_to_bb(text, float(hand.big_blind)) if hand.devise == "EUR" else text

    with (
        recorded_run(
            db,
            RunKind.QUESTION,
            prompt_version(client.speed, prompt=SIMULATION_PROMPT),
            hand_id=simulation.hand_id,
            question=question,
            simulation_id=simulation.id,
            result={"line": line},
        ) as run,
        Conversation(client, db, run, listener=listener, prompt=SIMULATION_PROMPT) as conversation,
    ):
        shown = shown_to_coach(detail)
        assert advice.result is not None
        given = {
            key: advice.result["advice"][key] for key in ("proposal", "equity", "required_equity")
        }
        context = [
            "Coup simulé en cours, au tour du héros. Tu lui as déjà comparé ses possibilités, et "
            "il pose une question pour mieux comprendre ou préciser un point. Réponds directement "
            "et brièvement, sans refaire toute la comparaison s'il ne la demande pas. Si sa "
            "question montre que ton conseil était faux, dis-le franchement. Donne les montants "
            f"en bb.\n\n{json.dumps(shown, ensure_ascii=False)}",
            "Conseil que tu as déjà donné et que l'utilisateur a sous les yeux :\n\n"
            f"{json.dumps(given, ensure_ascii=False)}",
            present_opponents(conversation, rivals_of(detail)),
        ]
        known = [*numbers_in(shown), *numbers_in(given), *journal_numbers(advice)]
        answer = reply(conversation, question, context, known, earlier, in_bb)
        run.result = {"line": line, **answer.model_dump(mode="json")}
    return answer
