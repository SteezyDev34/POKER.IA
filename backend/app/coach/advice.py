"""Conseils dans le simulateur : ce que le héros peut faire, selon les actions déjà validées.

Le code donne les actions permises, le pot et la cote. Le modèle estime la range adverse, demande
l'equity et compare les possibilités.
"""

import enum
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.coach.agent import MAX_SECONDS, PROMPT, Conversation, prompt_version, recorded_run
from app.coach.claude_code import ClaudeCode
from app.coach.errors import CoachConflict, CoachError
from app.coach.events import Listener, ignore_events
from app.coach.numbers import numbers_in, unverified_numbers
from app.coach.opponents import present_opponents
from app.coach.question import Exchange, exchange_of
from app.coach.review import (
    MAX_CORRECTIONS,
    Move,
    Source,
    Strict,
    VillainRange,
    correction,
    find_equity,
)
from app.coach.tools import without_titles
from app.db.models import CoachRun, RunKind, RunStatus, Simulation
from app.parsers.model import Street
from app.simulator.service import (
    SimulationDetail,
    Turn,
    describe_simulation,
    find_simulation,
    moves_of,
)

SIMULATION_PROMPT = PROMPT + (Path(__file__).parent / "simulation.md").read_text(encoding="utf-8")
MOVE_NAMES = {
    Move.FOLD: "Se coucher",
    Move.CHECK: "Checker",
    Move.CALL: "Payer",
    Move.BET: "Miser",
    Move.RAISE: "Relancer à",
}
MIN_OPTIONS, MAX_OPTIONS = 2, 4


class Judgement(enum.StrEnum):
    BEST = "conseillée"
    POSSIBLE = "possible"
    AVOID = "à éviter"


class Option(Strict):
    move: Annotated[Move, Field(description="Action, parmi celles qui sont permises")]
    total_bb: Annotated[
        float | None, Field(description="Mise totale sur la street, en bb, pour bet ou raise")
    ]
    judgement: Annotated[Judgement, Field(description="« conseillée » pour une seule option")]
    reason: Annotated[
        str, Field(description="Ce qu'elle vise et ce qu'elle risque, en 1 à 3 phrases")
    ]


class Proposal(Strict):
    situation: Annotated[
        str, Field(description="Ce que racontent les actions déjà faites, en 1 à 3 phrases")
    ]
    villain: Annotated[
        VillainRange | None,
        Field(description="null seulement si personne n'a encore misé ni relancé sur la street"),
    ]
    options: Annotated[
        list[Option],
        Field(description=f"De {MIN_OPTIONS} à {MAX_OPTIONS} possibilités, la conseillée d'abord"),
    ]
    adjustment: Annotated[
        str, Field(description="Ce que le profil adverse change, avec son nombre de mains")
    ]
    plan: Annotated[str, Field(description="La suite selon la réaction adverse et les cartes")]
    source: Annotated[
        Source, Field(description="« référence » seulement si un outil a renvoyé cette source")
    ]
    reference: Annotated[str, Field(description="Source citée, ou ce que la déduction suppose")]


class Advice(BaseModel):
    run_id: int
    simulation_id: int
    # Nombre d'actions déjà faites au moment du conseil.
    step: int
    street: Street
    created_at: datetime
    proposal: Proposal
    # En %, tirées du journal des outils. L'equity est celle contre la range affichée.
    equity: float | None
    required_equity: float | None
    unverified_numbers: list[str]


class SimulationExchange(Exchange):
    # Nombre d'actions déjà faites au moment de la question.
    step: int


class SimulationCoach(BaseModel):
    """Ce qui vaut pour le déroulement actuel, dans l'ordre. Le lire n'appelle pas l'IA."""

    advices: list[Advice]
    # Un conseil se prépare.
    running: bool
    exchanges: list[SimulationExchange]
    # Question sur la décision en cours, dont la réponse se prépare.
    pending_question: str | None


SCHEMA = without_titles(Proposal.model_json_schema())


def line_of(simulation: Simulation) -> list[str]:
    """Empreinte de chaque action : un conseil ne vaut que pour les actions qui l'ont précédé."""
    return [f"{move.player_id} {move.type} {move.total}" for move in moves_of(simulation)]


def simulation_coach(db: Session, simulation: Simulation) -> SimulationCoach:
    line = line_of(simulation)
    runs = db.scalars(
        select(CoachRun)
        .where(CoachRun.simulation_id == simulation.id, CoachRun.status == RunStatus.DONE)
        .order_by(CoachRun.id)
    )
    # Un conseil redemandé au même moment remplace le précédent.
    kept = {}
    exchanges = []
    for run in runs:
        result = run.result or {}
        step = len(result["line"])
        if line[:step] != result["line"]:
            continue
        if run.kind is RunKind.SIMULATION:
            kept[step] = Advice.model_validate(result["advice"])
        else:
            exchanges.append(SimulationExchange(step=step, **exchange_of(run).model_dump()))
    current = running_run(db, simulation.id)
    asked = current is not None and current.result == {"line": line}
    return SimulationCoach(
        advices=[kept[step] for step in sorted(kept)],
        running=current is not None and current.kind is RunKind.SIMULATION,
        exchanges=exchanges,
        pending_question=current.question if current is not None and asked else None,
    )


def running_run(db: Session, simulation_id: int) -> CoachRun | None:
    """Conseil ou réponse qui se prépare : un seul à la fois par simulation."""
    # Au-delà, la demande a été interrompue sans pouvoir le noter.
    recent = datetime.now(UTC) - timedelta(seconds=2 * MAX_SECONDS)
    running = select(CoachRun).where(
        CoachRun.simulation_id == simulation_id,
        CoachRun.status == RunStatus.RUNNING,
        CoachRun.started_at > recent,
    )
    return db.scalar(running.order_by(CoachRun.id.desc()).limit(1))


def advise(
    client: ClaudeCode, db: Session, simulation_id: int, listener: Listener = ignore_events
) -> Advice | None:
    """Conseille le héros sur la décision en cours. None : la simulation n'existe pas."""
    simulation = find_simulation(db, simulation_id)
    if simulation is None:
        return None
    detail, line = describe_simulation(db, simulation), line_of(simulation)
    turn = detail.turn
    if turn is None:
        raise CoachConflict("La main est terminée : il n'y a plus de décision à prendre.")
    if not turn.is_hero:
        raise CoachConflict("Ce n'est pas ton tour : valide d'abord l'action de l'adversaire.")
    if running_run(db, simulation.id):
        raise CoachConflict("Le coach réfléchit déjà à cette simulation.")

    with (
        recorded_run(
            db,
            RunKind.SIMULATION,
            prompt_version(client.speed, SCHEMA, SIMULATION_PROMPT),
            hand_id=simulation.hand_id,
            simulation_id=simulation.id,
        ) as run,
        Conversation(client, db, run, SCHEMA, listener, SIMULATION_PROMPT, _draft) as conversation,
    ):
        shown = shown_to_coach(detail)
        text = conversation.ask(
            "Coup simulé en cours, au tour du héros. turn donne les actions permises, le montant "
            "à payer et required_equity, l'equity nécessaire pour payer, en %, déjà calculée. "
            "session_id et player_id sont ceux des vraies sessions.\n\n"
            f"{json.dumps(shown, ensure_ascii=False)}\n\n"
            f"{present_opponents(conversation, rivals_of(detail))}"
        )
        for remaining in reversed(range(MAX_CORRECTIONS + 1)):
            proposal, equity, problems = _check(conversation, detail, turn, text)
            unverified = []
            if proposal is not None:
                known = [*conversation.known_numbers(), *numbers_in(shown)]
                known += [option.total_bb or 0 for option in proposal.options]
                unverified = unverified_numbers(_texts(proposal), known)
            if not remaining or not (problems or unverified):
                break
            text = conversation.ask(correction(problems, unverified))
        if problems or proposal is None:
            raise CoachError(f"Conseil incomplet malgré les corrections : {' '.join(problems)}")
        advice = Advice(
            run_id=run.id,
            simulation_id=simulation_id,
            step=len(line),
            street=detail.street,
            created_at=datetime.now(UTC),
            proposal=proposal,
            equity=equity,
            required_equity=turn.required_equity,
            unverified_numbers=unverified,
        )
        run.result = {"line": line, "advice": advice.model_dump(mode="json")}
    return advice


def shown_to_coach(detail: SimulationDetail) -> dict[str, object]:
    """Ce que le modèle reçoit : rien de la fin du coup, ni de la vraie main."""
    shown = detail.model_dump(
        mode="json",
        exclude={
            "id": True,
            "hand_id": True,
            "mode": True,
            "created_at": True,
            # Le coach raisonne en bb : la conversion se fait à l'affichage.
            "big_blind": True,
            "currency": True,
            # Le nom d'un exercice ou de ses boards peut dévoiler la suite.
            "title": True,
            "boards": True,
            "board_index": True,
            "needs_board": True,
            "start": True,
            "finished": True,
            "showdown": True,
            "players": {"__all__": {"result_bb", "real_cards"}},
            "turn": {"sizes"},
        },
    )
    return shown


def rivals_of(detail: SimulationDetail) -> list[int]:
    """Adversaires encore dans le coup."""
    heroes = {player.player_id for player in detail.players if player.is_hero}
    return [
        seat.player_id for seat in detail.seats if not seat.folded and seat.player_id not in heroes
    ]


def _draft(partial: dict[str, Any]) -> str:
    """Ce qui est lisible d'un conseil en cours d'écriture."""
    lines = [partial.get("situation")]
    for option in partial.get("options", []):
        if option.get("reason"):
            size = f" {option['total_bb']:g} bb" if option.get("total_bb") else ""
            name = f"{MOVE_NAMES[option['move']]}{size} ({option['judgement']})"
            lines.append(f"{name} : {option['reason']}")
    return "\n\n".join(filter(None, [*lines, partial.get("plan")]))


def _check(
    conversation: Conversation, detail: SimulationDetail, turn: Turn, text: str
) -> tuple[Proposal | None, float | None, list[str]]:
    """Lit la réponse et liste ce qui empêche de la garder."""
    try:
        proposal = Proposal.model_validate_json(text)
    except ValidationError:
        return None, None, ["La réponse ne suit pas le format demandé."]
    problems = []
    if not MIN_OPTIONS <= len(proposal.options) <= MAX_OPTIONS:
        problems.append(f"Il faut de {MIN_OPTIONS} à {MAX_OPTIONS} options.")
    if sum(option.judgement is Judgement.BEST for option in proposal.options) != 1:
        problems.append("Une option, et une seule, doit être « conseillée ».")
    problems += [problem for option in proposal.options if (problem := _illegal(option, turn))]

    equity = None
    hero = next(player for player in detail.players if player.is_hero)
    if proposal.villain is not None:
        if proposal.villain.player_id not in rivals_of(detail):
            problems.append("villain : ce joueur n'est plus dans le coup.")
        equity = find_equity(conversation, hero.cards or "", detail.board, proposal.villain.range)
        if equity is None:
            problems.append(
                f"Aucun appel réussi à calc_equity avec hero « {hero.cards} », board "
                f"« {detail.board} » et la range « {proposal.villain.range} »."
            )
    elif any(
        action.type in ("bet", "raise") and action.street == detail.street
        for action in detail.actions
    ):
        problems.append("Face à une mise, la range adverse est obligatoire.")
    referenced = any(name in ("get_range", "search_knowledge") for name, *_ in conversation.results)
    if proposal.source is Source.REFERENCE and not referenced:
        problems.append("Aucun outil n'a renvoyé de référence : c'est une déduction.")
    return proposal, equity, problems


def _illegal(option: Option, turn: Turn) -> str | None:
    """Ce que les règles interdisent dans une option, ou None."""
    if option.move in (Move.BET, Move.RAISE):
        if turn.aggression != option.move:
            allowed = turn.aggression or "ni bet ni raise"
            return f"{option.move} impossible à ce moment. Permis : {allowed}."
        # Une petite marge : le modèle arrondit un tapis de 97,125 bb.
        low, high = turn.min_total_bb - 0.01, turn.max_total_bb + 0.05
        if option.total_bb is None or not low <= option.total_bb <= high:
            return (
                f"{option.move} : total_bb doit être entre {turn.min_total_bb} et "
                f"{turn.max_total_bb}."
            )
        return None
    if option.total_bb is not None:
        return f"{option.move} : total_bb va avec bet ou raise, et eux seuls."
    if option.move is Move.CHECK and not turn.can_check:
        return "check impossible : il y a une mise à payer."
    if option.move in (Move.CALL, Move.FOLD) and turn.can_check:
        return f"{option.move} inutile : il n'y a rien à payer."
    return None


def _texts(proposal: Proposal) -> list[str]:
    texts = [proposal.situation, proposal.adjustment, proposal.plan, proposal.reference]
    texts += [option.reason for option in proposal.options]
    if proposal.villain:
        texts.append(proposal.villain.reasoning)
    return texts
