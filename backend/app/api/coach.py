from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any

import anthropic
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, StringConstraints

from app.api.hands import NOT_FOUND, Id
from app.coach.agent import get_client
from app.coach.errors import CoachConflict, CoachError, CoachUnavailable
from app.coach.question import Answer, answer_question
from app.coach.review import HandAnalysis, analyse_hand, saved_analysis
from app.db.models import CoachRun, RunKind, RunStatus, StepKind
from app.db.session import SessionDep

router = APIRouter(tags=["coach"])

FAILURES = {
    status.HTTP_409_CONFLICT: {"description": "Demande refusée, sans appel payant"},
    status.HTTP_502_BAD_GATEWAY: {"description": "L'analyse n'a pas abouti"},
    status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "IA indisponible ou clé absente"},
}


def client_factory() -> Callable[[], anthropic.Anthropic]:
    # Une fonction : une analyse déjà enregistrée se relit sans clé.
    return get_client


ClientDep = Annotated[Callable[[], anthropic.Anthropic], Depends(client_factory)]


# Ces routes coûtent de l'argent. Leur corps JSON est obligatoire : un site web ouvert dans le
# navigateur ne peut pas les appeler à l'insu de l'utilisateur.
class AnalysisRequest(BaseModel):
    # Refaire, et payer, une analyse déjà enregistrée.
    refresh: bool = False


class QuestionRequest(BaseModel):
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4_000)
    ]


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


def _failure(error: CoachError) -> HTTPException:
    code = status.HTTP_502_BAD_GATEWAY
    if isinstance(error, CoachConflict):
        code = status.HTTP_409_CONFLICT
    elif isinstance(error, CoachUnavailable):
        code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HTTPException(code, str(error))


@router.post("/hands/{hand_id}/analysis", responses=NOT_FOUND | FAILURES)
def create_analysis(
    db: SessionDep, client: ClientDep, hand_id: Id, request: AnalysisRequest
) -> HandAnalysis:
    """Analyse une main terminée. Payant, sauf si la même analyse est déjà enregistrée."""
    try:
        analysis = None if request.refresh else saved_analysis(db, hand_id, current_only=True)
        analysis = analysis or analyse_hand(client(), db, hand_id)
    except CoachError as error:
        raise _failure(error) from error
    if analysis is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Main introuvable.")
    return analysis


@router.get("/hands/{hand_id}/analysis", responses=NOT_FOUND)
def read_analysis(db: SessionDep, hand_id: Id) -> HandAnalysis:
    """Dernière analyse enregistrée de la main. Gratuit."""
    analysis = saved_analysis(db, hand_id)
    if analysis is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cette main n'a pas encore d'analyse.")
    return analysis


@router.post("/coach/questions", responses=FAILURES)
def ask_question(db: SessionDep, client: ClientDep, request: QuestionRequest) -> Answer:
    """Pose une question au coach. Payant."""
    try:
        return answer_question(client(), db, request.question)
    except CoachError as error:
        raise _failure(error) from error


@router.get("/coach/runs/{run_id}", responses=NOT_FOUND)
def read_run(db: SessionDep, run_id: Id) -> RunDetail:
    """Journal d'une demande : appels au modèle et aux outils, durées, tokens et coût estimé."""
    run = db.get(CoachRun, run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Demande introuvable.")
    detail = RunDetail.model_validate(run)
    costs = [step.cost_usd for step in run.steps if step.output_tokens is not None]
    if None not in costs:
        detail.cost_usd = sum(costs, Decimal(0))
    return detail
