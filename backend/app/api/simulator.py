from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.api.coach import FAILURES, STREAMED, ClientDep, QuestionText, failure_code, follow_work
from app.api.hands import NOT_FOUND, Id
from app.coach.advice import Advice, SimulationCoach, advise, simulation_coach
from app.coach.discussion import discuss
from app.coach.errors import CoachError
from app.coach.question import Answer
from app.db.models import Simulation, SimulationMode
from app.db.session import SessionDep, SessionFactoryDep
from app.parsers.model import ActionType
from app.simulator.engine import IllegalAction
from app.simulator.service import (
    SimulationDetail,
    SimulationSummary,
    create_simulation,
    describe_simulation,
    find_simulation,
    list_simulations,
    next_deal,
    play,
    rewind,
)

router = APIRouter(tags=["simulateur"])

REFUSED = {status.HTTP_409_CONFLICT: {"description": "Action impossible"}}
MISSING = "Simulation introuvable."


# Flop, turn et river dans l'ordre. Une carte vide, ou absente, est tirée au hasard.
BoardChoice = Annotated[
    list[Annotated[str, Field(max_length=5)] | None] | None, Field(max_length=5)
]


class SimulationRequest(BaseModel):
    mode: SimulationMode
    # Pour `replay` : nombre d'actions du vrai coup à garder, blindes comprises.
    actions: int = Field(0, ge=0, le=10_000)
    # Pour `deal` : tes deux cartes, par exemple « Ah Kd ». Ce qui manque est tiré au hasard.
    cards: str | None = Field(None, max_length=10)
    # Pour `deal` : siège du joueur au bouton. Vide : comme dans la vraie main.
    button_seat: int | None = None
    # Pour `deal`.
    board: BoardChoice = None


class DealRequest(BaseModel):
    # Tes cartes. Ce qui manque est tiré au hasard.
    cards: str | None = Field(None, max_length=10)
    # Siège du joueur au bouton. Vide : le suivant.
    button_seat: int | None = None
    board: BoardChoice = None


class PlayRequest(BaseModel):
    # Nombre d'actions affichées à l'écran : un double clic ne joue pas deux fois.
    step: int = Field(ge=0)
    type: ActionType
    # Mise totale sur la street, pour miser ou relancer.
    total_bb: Decimal | None = Field(None, gt=0, lt=100_000_000)


class RewindRequest(BaseModel):
    keep: int = Field(ge=0, description="Nombre d'actions à garder, mises de départ comprises")


class AdviceRequest(BaseModel):
    """Vide, mais obligatoire : un autre site ne peut pas consommer l'abonnement."""


class DiscussionRequest(BaseModel):
    question: QuestionText


def _find(db: SessionDep, simulation_id: int, lock: bool = False) -> Simulation:
    simulation = find_simulation(db, simulation_id, lock)
    if simulation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, MISSING)
    return simulation


def _refused(error: IllegalAction) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, str(error))


@router.post("/hands/{hand_id}/simulations", responses=NOT_FOUND | REFUSED)
def create(db: SessionDep, hand_id: Id, request: SimulationRequest) -> SimulationDetail:
    """Amène les joueurs d'une main dans le simulateur : le vrai coup, ou une nouvelle donne."""
    try:
        simulation = create_simulation(
            db,
            hand_id,
            request.mode,
            request.actions,
            request.cards,
            request.button_seat,
            request.board,
        )
    except IllegalAction as error:
        db.rollback()
        raise _refused(error) from error
    if simulation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Main introuvable.")
    return describe_simulation(db, simulation)


@router.get("/simulations")
def read_simulations(
    db: SessionDep, limit: Annotated[int, Query(ge=1, le=100)] = 20
) -> list[SimulationSummary]:
    """Dernières simulations, de la plus récente à la plus ancienne."""
    return list_simulations(db, limit)


@router.get("/simulations/{simulation_id}", responses=NOT_FOUND)
def read_simulation(db: SessionDep, simulation_id: Id) -> SimulationDetail:
    """La table, les actions validées et ce que peut faire le joueur dont c'est le tour."""
    return describe_simulation(db, _find(db, simulation_id))


@router.post("/simulations/{simulation_id}/actions", responses=NOT_FOUND | REFUSED)
def play_action(db: SessionDep, simulation_id: Id, request: PlayRequest) -> SimulationDetail:
    """Valide l'action du joueur dont c'est le tour, héros ou adversaire."""
    simulation = _find(db, simulation_id, lock=True)
    try:
        if request.step != len(simulation.actions):
            raise IllegalAction("La main a déjà avancé : recharge la page.")
        play(db, simulation, request.type, request.total_bb)
    except IllegalAction as error:
        raise _refused(error) from error
    return describe_simulation(db, simulation)


@router.post("/simulations/{simulation_id}/rewind", responses=NOT_FOUND | REFUSED)
def rewind_actions(db: SessionDep, simulation_id: Id, request: RewindRequest) -> SimulationDetail:
    """Annule les dernières actions. Les cartes à venir restent les mêmes."""
    simulation = _find(db, simulation_id, lock=True)
    try:
        rewind(db, simulation, request.keep)
    except IllegalAction as error:
        raise _refused(error) from error
    return describe_simulation(db, simulation)


@router.post("/simulations/{simulation_id}/next", responses=NOT_FOUND | REFUSED)
def deal_next(db: SessionDep, simulation_id: Id, request: DealRequest) -> SimulationDetail:
    """Nouvelle donne avec les mêmes joueurs, et tes cartes si tu les choisis."""
    simulation = _find(db, simulation_id)
    try:
        dealt = next_deal(db, simulation, request.cards, request.button_seat, request.board)
        return describe_simulation(db, dealt)
    except IllegalAction as error:
        raise _refused(error) from error


@router.get("/simulations/{simulation_id}/coach", responses=NOT_FOUND)
def read_advices(db: SessionDep, simulation_id: Id) -> SimulationCoach:
    """Conseils déjà donnés pour les actions actuelles, sans appeler l'IA."""
    return simulation_coach(db, _find(db, simulation_id))


@router.post("/simulations/{simulation_id}/coach", responses=NOT_FOUND | FAILURES)
def ask_advice(db: SessionDep, client: ClientDep, simulation_id: Id, _: AdviceRequest) -> Advice:
    """Demande au coach les possibilités du héros. Consomme l'abonnement ou la clé API."""
    try:
        advice = advise(client(db), db, simulation_id)
    except CoachError as error:
        raise HTTPException(failure_code(error), str(error)) from error
    if advice is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, MISSING)
    return advice


@router.post("/simulations/{simulation_id}/coach/stream", responses=STREAMED)
def follow_advice(
    sessions: SessionFactoryDep, client: ClientDep, simulation_id: Id, _: AdviceRequest
) -> StreamingResponse:
    """Même demande, avec l'avancement au fur et à mesure."""
    return follow_work(
        sessions, lambda db, listener: advise(client(db), db, simulation_id, listener), MISSING
    )


@router.post("/simulations/{simulation_id}/coach/questions", responses=NOT_FOUND | FAILURES)
def ask_about_advice(
    db: SessionDep, client: ClientDep, simulation_id: Id, request: DiscussionRequest
) -> Answer:
    """Pose une question sur le conseil affiché. Consomme l'abonnement ou la clé API."""
    try:
        answer = discuss(client(db), db, simulation_id, request.question)
    except CoachError as error:
        raise HTTPException(failure_code(error), str(error)) from error
    if answer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, MISSING)
    return answer


@router.post("/simulations/{simulation_id}/coach/questions/stream", responses=STREAMED)
def follow_discussion(
    sessions: SessionFactoryDep, client: ClientDep, simulation_id: Id, request: DiscussionRequest
) -> StreamingResponse:
    """Même question, avec la réponse au fur et à mesure."""
    return follow_work(
        sessions,
        lambda db, listener: discuss(client(db), db, simulation_id, request.question, listener),
        MISSING,
    )
