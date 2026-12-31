import logging
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from datetime import datetime
from decimal import Decimal
from queue import Empty, SimpleQueue
from threading import Thread
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, RootModel, StringConstraints
from sqlalchemy.orm import Session

from app.api.hands import NOT_FOUND, Id
from app.coach.advice import Advice
from app.coach.claude_code import ClaudeCode, get_client
from app.coach.decisions import Decision, key_decisions, required_equity
from app.coach.errors import CoachConflict, CoachError, CoachUnavailable
from app.coach.events import DraftEvent, Listener, StepEvent, TextEvent, ignore_events
from app.coach.question import Answer, Exchange, answer_question, hand_exchanges
from app.coach.review import HandAnalysis, analyse_hand, running_request, saved_analysis
from app.db.models import CoachRun, RunKind, RunStatus, StepKind
from app.db.session import SessionDep, SessionFactoryDep
from app.hands.queries import get_hand

logger = logging.getLogger(__name__)

router = APIRouter(tags=["coach"])

FAILURES = {
    status.HTTP_409_CONFLICT: {"description": "Demande refusée, sans appeler l'IA"},
    status.HTTP_502_BAD_GATEWAY: {"description": "L'analyse n'a pas abouti"},
    status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "IA indisponible ou compte non connecté"},
}


def client_factory() -> Callable[[Session], ClaudeCode]:
    # Une fonction : une analyse déjà enregistrée se relit sans connexion.
    return get_client


ClientDep = Annotated[Callable[[Session], ClaudeCode], Depends(client_factory)]


# Ces routes consomment l'abonnement ou la clé API. Leur corps JSON est obligatoire : un site web
# ouvert dans le navigateur ne peut pas les appeler à l'insu de l'utilisateur.
class AnalysisRequest(BaseModel):
    # Refaire une analyse déjà enregistrée.
    refresh: bool = False


QuestionText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4_000)
]


class QuestionRequest(BaseModel):
    question: QuestionText
    # Main ouverte dans l'interface. Le coach la connaît, ainsi que les questions déjà posées.
    hand_id: int | None = Field(None, ge=1, lt=2**63)


class DecisionOdds(BaseModel):
    decision: Decision
    # En %. Vide si le héros n'avait rien à payer.
    required_equity: float | None


class CoachState(BaseModel):
    """Tout ce qui est enregistré sur une main. Le lire n'appelle pas l'IA."""

    decisions: list[DecisionOdds]
    analysis: HandAnalysis | None
    analysis_running: bool
    exchanges: list[Exchange]
    # Question dont la réponse se prépare.
    pending_question: str | None


class DoneEvent(BaseModel):
    """Fin d'une demande réussie."""

    type: Literal["done"] = "done"
    result: HandAnalysis | Answer | Advice


class ErrorEvent(BaseModel):
    """Fin d'une demande en échec, avec le code HTTP que la route sans suivi aurait renvoyé."""

    type: Literal["error"] = "error"
    status: int
    detail: str


class PingEvent(BaseModel):
    """Rien de neuf, mais le travail continue."""

    type: Literal["ping"] = "ping"


class CoachEvent(
    RootModel[StepEvent | TextEvent | DraftEvent | DoneEvent | ErrorEvent | PingEvent]
):
    pass


# Une réflexion peut durer : sans signe de vie, un intermédiaire couperait la connexion.
PING_SECONDS = 10
STREAMED = {
    status.HTTP_200_OK: {
        "model": CoachEvent,
        "description": "Un événement JSON par ligne ; le dernier est `done` ou `error`",
    }
}


class StepDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ordre: int
    kind: StepKind
    name: str
    arguments: dict[str, Any] | None
    result: str
    is_error: bool
    duration_ms: int
    input_tokens: int | None
    cache_write_tokens: int | None
    cache_read_tokens: int | None
    output_tokens: int | None
    cost_usd: Decimal | None


class RunDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: RunKind
    hand_id: int | None
    question: str | None
    model: str
    prompt_version: str
    status: RunStatus
    started_at: datetime
    duration_ms: int | None
    error: str | None
    # Vide si le prix d'un des appels n'est pas connu.
    cost_usd: Decimal | None = None
    steps: list[StepDetail]


def failure_code(error: CoachError) -> int:
    code = status.HTTP_502_BAD_GATEWAY
    if isinstance(error, CoachConflict):
        code = status.HTTP_409_CONFLICT
    elif isinstance(error, CoachUnavailable):
        code = status.HTTP_503_SERVICE_UNAVAILABLE
    return code


def _analyse(
    client: Callable[[Session], ClaudeCode],
    db: Session,
    hand_id: int,
    refresh: bool,
    listener: Listener = ignore_events,
) -> HandAnalysis | None:
    analysis = None if refresh else saved_analysis(db, hand_id, current_only=True)
    return analysis or analyse_hand(client(db), db, hand_id, listener)


def follow_work(
    sessions: Callable[[], AbstractContextManager[Session]],
    work: Callable[[Session, Listener], HandAnalysis | Answer | Advice | None],
    missing: str = "Main introuvable.",
) -> StreamingResponse:
    """Lance le travail et envoie ce qui se passe, une ligne JSON par événement.

    Le travail a son propre fil : si la page est fermée, une demande déjà lancée se termine et
    s'enregistre quand même.
    """
    events: SimpleQueue[BaseModel | None] = SimpleQueue()

    def run() -> None:
        try:
            with sessions() as db:
                result = work(db, events.put)
            if result is None:
                events.put(ErrorEvent(status=404, detail=missing))
            else:
                events.put(DoneEvent(result=result))
        except CoachError as error:
            events.put(ErrorEvent(status=failure_code(error), detail=str(error)))
        except Exception:
            logger.exception("Demande au coach en échec")
            events.put(ErrorEvent(status=500, detail="Erreur interne de l'API."))
        finally:
            events.put(None)

    def lines() -> Iterator[str]:
        Thread(target=run, daemon=True).start()
        while True:
            try:
                event = events.get(timeout=PING_SECONDS)
            except Empty:
                event = PingEvent()
            if event is None:
                return
            yield event.model_dump_json() + "\n"

    return StreamingResponse(lines(), media_type="application/x-ndjson")


@router.post("/hands/{hand_id}/analysis", responses=NOT_FOUND | FAILURES)
def create_analysis(
    db: SessionDep, client: ClientDep, hand_id: Id, request: AnalysisRequest
) -> HandAnalysis:
    """Analyse une main terminée, ou relit la même analyse si elle est déjà enregistrée."""
    try:
        analysis = _analyse(client, db, hand_id, request.refresh)
    except CoachError as error:
        raise HTTPException(failure_code(error), str(error)) from error
    if analysis is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Main introuvable.")
    return analysis


@router.post("/hands/{hand_id}/analysis/stream", responses=STREAMED)
def follow_analysis(
    sessions: SessionFactoryDep, client: ClientDep, hand_id: Id, request: AnalysisRequest
) -> StreamingResponse:
    """Même analyse, avec l'avancement au fur et à mesure."""
    return follow_work(
        sessions,
        lambda db, listener: _analyse(client, db, hand_id, request.refresh, listener),
    )


@router.get("/hands/{hand_id}/coach", responses=NOT_FOUND)
def read_coach_state(db: SessionDep, hand_id: Id) -> CoachState:
    """Décisions du héros, dernière analyse et questions déjà posées, sans appeler l'IA."""
    hand = get_hand(db, hand_id)
    if hand is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Main introuvable.")
    pending = running_request(db, RunKind.QUESTION, hand_id)
    return CoachState(
        decisions=[
            DecisionOdds(decision=decision, required_equity=required_equity(decision))
            for decision in key_decisions(hand)
        ],
        analysis=saved_analysis(db, hand_id),
        analysis_running=running_request(db, RunKind.HAND, hand_id) is not None,
        exchanges=hand_exchanges(db, hand_id),
        pending_question=pending.question if pending else None,
    )


@router.get("/hands/{hand_id}/analysis", responses=NOT_FOUND)
def read_analysis(db: SessionDep, hand_id: Id) -> HandAnalysis:
    """Dernière analyse enregistrée de la main. Sans appeler l'IA."""
    analysis = saved_analysis(db, hand_id)
    if analysis is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cette main n'a pas encore d'analyse.")
    return analysis


@router.post("/coach/questions", responses=NOT_FOUND | FAILURES)
def ask_question(db: SessionDep, client: ClientDep, request: QuestionRequest) -> Answer:
    """Pose une question au coach. Consomme l'abonnement ou la clé API."""
    try:
        answer = answer_question(client(db), db, request.question, request.hand_id)
    except CoachError as error:
        raise HTTPException(failure_code(error), str(error)) from error
    if answer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Main introuvable.")
    return answer


@router.post("/coach/questions/stream", responses=STREAMED)
def follow_question(
    sessions: SessionFactoryDep, client: ClientDep, request: QuestionRequest
) -> StreamingResponse:
    """Même question, avec la réponse au fur et à mesure."""
    return follow_work(
        sessions,
        lambda db, listener: answer_question(
            client(db), db, request.question, request.hand_id, listener
        ),
    )


@router.get("/coach/runs/{run_id}", responses=NOT_FOUND)
def read_run(db: SessionDep, run_id: Id) -> RunDetail:
    """Journal d'une demande : appels au modèle et aux outils, durées et consommation."""
    run = db.get(CoachRun, run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Demande introuvable.")
    detail = RunDetail.model_validate(run)
    costs = [step.cost_usd for step in run.steps if step.output_tokens is not None]
    if None not in costs:
        detail.cost_usd = sum(costs, Decimal(0))
    return detail
