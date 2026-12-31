"""Analyse d'une main terminée, décision par décision.

Le code repère les décisions et calcule leur cote. Le modèle estime la range adverse, demande
l'equity et juge. Le code relie ensuite chaque equity affichée au calcul qui l'a produite : le
modèle ne recopie aucun de ces chiffres.
"""

import enum
import json
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.coach.agent import (
    MAX_SECONDS,
    Conversation,
    prompt_version,
    recorded_run,
)
from app.coach.claude_code import ClaudeCode, get_speed
from app.coach.decisions import Decision, key_decisions
from app.coach.errors import CoachConflict, CoachError
from app.coach.events import Listener, ignore_events
from app.coach.numbers import numbers_in, unverified_numbers
from app.coach.opponents import present_opponents
from app.coach.tools import without_titles
from app.config import get_settings
from app.db.models import CoachRun, RunKind, RunStatus
from app.equity.service import EquityError, parse_cards, parse_range
from app.hands.queries import get_hand

# Nombre de fois où le modèle peut corriger une réponse incomplète ou un chiffre sans source.
MAX_CORRECTIONS = 2


class Move(enum.StrEnum):
    FOLD = "fold"
    CHECK = "check"
    CALL = "call"
    BET = "bet"
    RAISE = "raise"


class Verdict(enum.StrEnum):
    GOOD = "bonne"
    DEBATABLE = "discutable"
    MISTAKE = "erreur"


class Source(enum.StrEnum):
    REFERENCE = "référence"
    DEDUCTION = "déduction"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class VillainRange(Strict):
    player_id: Annotated[int, Field(description="Adversaire principal pour cette décision")]
    range: Annotated[
        str, Field(description="Sa range à ce moment, écrite exactement comme dans calc_equity")
    ]
    reasoning: Annotated[
        str, Field(description="Pourquoi cette range : départ, profil, actions depuis")
    ]


class DecisionReview(Strict):
    number: Annotated[int, Field(description="Numéro de la décision")]
    villain: Annotated[
        VillainRange | None,
        Field(
            description=(
                "null seulement si personne n'a encore misé ni relancé sur la street et "
                "qu'aucune range n'éclaire la décision, par exemple pour ouvrir préflop"
            )
        ),
    ]
    recommended: Annotated[Move, Field(description="Action recommandée")]
    recommended_total_bb: Annotated[
        float | None,
        Field(description="Mise totale conseillée sur la street, en bb, pour bet ou raise"),
    ]
    verdict: Annotated[Verdict, Field(description="Jugement sur l'action jouée")]
    explanation: Annotated[str, Field(description="Pourquoi, en deux à cinq phrases")]
    adjustment: Annotated[
        str, Field(description="Ce que le profil adverse change, avec son nombre de mains")
    ]
    source: Annotated[
        Source, Field(description="« référence » seulement si un outil a renvoyé cette source")
    ]
    reference: Annotated[str, Field(description="Source citée, ou ce que la déduction suppose")]


class Review(Strict):
    decisions: Annotated[
        list[DecisionReview], Field(description="Une entrée par décision numérotée, dans l'ordre")
    ]
    summary: Annotated[str, Field(description="Ce qu'il faut retenir de la main, en 1 à 3 phrases")]
    missing: Annotated[
        list[str], Field(description="Informations qui manquaient ; liste vide s'il n'y en a pas")
    ]


class ReviewedDecision(BaseModel):
    decision: Decision
    review: DecisionReview
    # En %, tirés du journal des outils. L'equity est celle contre la range affichée.
    equity: float | None
    required_equity: float | None
    # Equity moins equity nécessaire, en points. Positif : payer était rentable à ce moment-là.
    equity_gap: float | None


class HandAnalysis(BaseModel):
    run_id: int
    hand_id: int
    model: str
    prompt_version: str
    created_at: datetime
    decisions: list[ReviewedDecision]
    summary: str
    missing: list[str]
    # Chiffres du texte que les outils n'ont pas donnés, malgré une demande de correction.
    unverified_numbers: list[str]


SCHEMA = without_titles(Review.model_json_schema())


def saved_analysis(db: Session, hand_id: int, current_only: bool = False) -> HandAnalysis | None:
    """Dernière analyse réussie ; `current_only` écarte celles d'un autre modèle ou prompt."""
    query = select(CoachRun).where(
        CoachRun.kind == RunKind.HAND,
        CoachRun.hand_id == hand_id,
        CoachRun.status == RunStatus.DONE,
    )
    if current_only:
        query = query.where(
            CoachRun.model == get_settings().coach_model,
            CoachRun.prompt_version == prompt_version(get_speed(db), SCHEMA),
        )
    run = db.scalar(query.order_by(CoachRun.id.desc()).limit(1))
    return None if run is None else HandAnalysis.model_validate(run.result)


def analyse_hand(
    client: ClaudeCode,
    db: Session,
    hand_id: int,
    listener: Listener = ignore_events,
) -> HandAnalysis | None:
    """Analyse la main et enregistre le résultat. None : la main n'existe pas."""
    hand = get_hand(db, hand_id)
    if hand is None:
        return None
    decisions = key_decisions(hand)
    if not decisions:
        raise CoachConflict("Aucune décision à analyser dans cette main.")
    if any(decision.hero_cards is None for decision in decisions):
        raise CoachConflict("Les cartes du héros sont inconnues : analyse impossible.")
    if running_request(db, RunKind.HAND, hand_id) is not None:
        raise CoachConflict("Cette main est déjà en cours d'analyse.")

    with (
        recorded_run(
            db, RunKind.HAND, prompt_version(client.speed, SCHEMA), hand_id=hand_id
        ) as run,
        Conversation(client, db, run, SCHEMA, listener, draft=_draft) as conversation,
    ):
        required = _required_equities(conversation, decisions)
        text = conversation.ask(_request(conversation, hand_id, decisions, required))
        for remaining in reversed(range(MAX_CORRECTIONS + 1)):
            review, reviewed, problems = _check(conversation, decisions, required, text)
            unverified = [] if review is None else _unverified(conversation, review, reviewed)
            if not remaining or not (problems or unverified):
                break
            text = conversation.ask(correction(problems, unverified))
        if problems or review is None:
            raise CoachError(f"Analyse incomplète malgré les corrections : {' '.join(problems)}")
        analysis = HandAnalysis(
            run_id=run.id,
            hand_id=hand_id,
            model=run.model,
            prompt_version=run.prompt_version,
            created_at=datetime.now(UTC),
            decisions=reviewed,
            summary=review.summary,
            missing=review.missing,
            unverified_numbers=unverified,
        )
        run.result = analysis.model_dump(mode="json")
    return analysis


def running_request(db: Session, kind: RunKind, hand_id: int) -> CoachRun | None:
    """Demande en cours sur cette main. Évite aussi de la lancer deux fois."""
    # Au-delà, la demande a été interrompue sans pouvoir le noter.
    recent = datetime.now(UTC) - timedelta(seconds=2 * MAX_SECONDS)
    running = select(CoachRun).where(
        CoachRun.kind == kind,
        CoachRun.hand_id == hand_id,
        CoachRun.simulation_id.is_(None),
        CoachRun.status == RunStatus.RUNNING,
        CoachRun.started_at > recent,
    )
    return db.scalar(running.order_by(CoachRun.id.desc()).limit(1))


def _required_equities(conversation: Conversation, decisions: list[Decision]) -> dict[int, float]:
    """Equity nécessaire pour payer, à chaque décision face à une mise."""
    required = {}
    for decision in decisions:
        if decision.aggressor_id is None or not decision.to_call_bb:
            continue
        arguments = {"pot": decision.pot_before_bb, "to_call": decision.to_call_bb}
        result = conversation.call_tool("pot_odds", arguments)
        if not result.is_error:
            required[decision.number] = json.loads(result.content)["required_equity"]
    return required


def _request(
    conversation: Conversation,
    hand_id: int,
    decisions: list[Decision],
    required: dict[int, float],
) -> str:
    hand = conversation.call_tool("get_hand", {"hand_id": hand_id})
    listed = [
        decision.model_dump(mode="json") | {"required_equity": required.get(decision.number)}
        for decision in decisions
    ]
    rivals = [rival.player_id for decision in decisions for rival in decision.opponents]
    return (
        "Analyse cette main terminée. Son contenu, tel que le renvoie get_hand :\n\n"
        f"{hand.content}\n\n"
        f"{present_opponents(conversation, rivals)}\n\n"
        "Décisions du héros à revoir, avec ce qu'il voyait à ce moment-là. aggressor_id est le "
        "dernier adversaire à avoir misé ou relancé sur la street, et required_equity l'equity "
        "nécessaire pour payer, en %, déjà calculée avec pot_odds :\n\n"
        f"{json.dumps(listed, ensure_ascii=False)}"
    )


def _draft(partial: dict[str, Any]) -> str:
    """Ce qui est lisible d'une analyse en cours d'écriture."""
    lines = []
    for item in partial.get("decisions", []):
        texts = [(item.get("villain") or {}).get("reasoning"), item.get("explanation")]
        if any(texts):
            lines.append(f"Décision {item['number']} : {' '.join(filter(None, texts))}")
    return "\n\n".join([*lines, *filter(None, [partial.get("summary")])])


def _check(
    conversation: Conversation, decisions: list[Decision], required: dict[int, float], text: str
) -> tuple[Review | None, list[ReviewedDecision], list[str]]:
    """Lit la réponse, y ajoute les chiffres des outils et liste ce qui empêche de la garder."""
    try:
        review = Review.model_validate_json(text)
    except ValidationError:
        return None, [], ["La réponse ne suit pas le format demandé."]
    expected = [decision.number for decision in decisions]
    if [item.number for item in review.decisions] != expected:
        return review, [], [f"Il faut une entrée par décision, dans cet ordre : {expected}."]

    referenced = any(name in ("get_range", "search_knowledge") for name, *_ in conversation.results)
    reviewed, problems = [], []
    for decision, item in zip(decisions, review.decisions, strict=True):
        where = f"Décision {decision.number} :"
        equity = None
        if item.villain is not None:
            if item.villain.player_id not in {rival.player_id for rival in decision.opponents}:
                problems.append(f"{where} ce joueur n'est plus dans le coup.")
            equity = find_equity(
                conversation, decision.hero_cards or "", decision.board, item.villain.range
            )
            if equity is None:
                problems.append(
                    f"{where} aucun appel réussi à calc_equity avec hero « {decision.hero_cards} »"
                    f", board « {decision.board} » et la range « {item.villain.range} »."
                )
        elif decision.aggressor_id is not None:
            problems.append(f"{where} face à une mise, la range adverse est obligatoire.")
        sized = item.recommended in (Move.BET, Move.RAISE)
        if sized != (item.recommended_total_bb is not None):
            problems.append(f"{where} recommended_total_bb va avec bet ou raise, et eux seuls.")
        if item.recommended is Move.CHECK and decision.to_call_bb:
            problems.append(f"{where} impossible de checker, il y a une mise à payer.")
        if item.recommended is Move.CALL and not decision.to_call_bb:
            problems.append(f"{where} rien à payer, l'action est check.")
        if item.source is Source.REFERENCE and not referenced:
            problems.append(f"{where} aucun outil n'a renvoyé de référence : c'est une déduction.")
        needed = required.get(decision.number)
        reviewed.append(
            ReviewedDecision(
                decision=decision,
                review=item,
                equity=equity,
                required_equity=needed,
                equity_gap=None if equity is None or needed is None else round(equity - needed, 2),
            )
        )
    return review, reviewed, problems


def find_equity(conversation: Conversation, hero: str, board: str, villain: str) -> float | None:
    """Equity déjà calculée pour ces cartes, ce board et cette range, dans le journal."""
    try:
        wanted = _spot(hero, board, villain)
    except EquityError:
        return None
    for name, arguments, result in reversed(conversation.results):
        if name == "calc_equity" and wanted == _spot(
            arguments["hero"], arguments["board"], arguments["villain_range"]
        ):
            return result["equity"]
    return None


def _spot(hero: str, board: str, villain: str) -> tuple[Any, ...]:
    """Situation comparable, quel que soit l'ordre des cartes ou l'écriture de la range."""
    combos = {frozenset(map(str, combo)) for combo in parse_range(villain)}
    return frozenset(parse_cards(hero)), frozenset(parse_cards(board)), combos


def _unverified(
    conversation: Conversation, review: Review, reviewed: list[ReviewedDecision]
) -> list[str]:
    texts = [review.summary, *review.missing]
    for item in review.decisions:
        texts += [item.explanation, item.adjustment, item.reference]
        texts += [item.villain.reasoning] if item.villain else []
    advised = [item.recommended_total_bb or 0 for item in review.decisions]
    shown = numbers_in([item.model_dump(mode="json", exclude={"review"}) for item in reviewed])
    return unverified_numbers(texts, [*conversation.known_numbers(), *shown, *advised])


def correction(problems: list[str], unverified: list[str]) -> str:
    lines = list(problems)
    if unverified:
        lines.append(
            f"Ces chiffres ne viennent d'aucun outil : {' ; '.join(unverified)}. Les obtenir avec "
            "un outil, ou écrire la phrase sans chiffre."
        )
    listed = "\n".join(f"- {line}" for line in lines)
    return f"Corrige ces points, puis renvoie la réponse complète :\n{listed}"
