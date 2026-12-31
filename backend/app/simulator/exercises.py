"""Exercices préparés à l'avance, pour un cours par exemple : une donne et ses boards.

Leurs cartes ne sortent de l'API qu'une fois distribuées.
"""

from datetime import datetime

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Exercise, Hand, Simulation
from app.simulator.engine import IllegalAction
from app.simulator.service import Board, PreparedBoard, check_cards, deal

MAX_BOARDS = 6


class ExerciseSummary(BaseModel):
    """Sans les cartes : la liste peut être projetée devant des élèves."""

    id: int
    hand_id: int
    name: str
    created_at: datetime
    stakes: str
    boards: int


def create_exercise(
    db: Session,
    hand_id: int,
    name: str,
    button_seat: int,
    cards: str | None,
    boards: list[tuple[str, Board]],
) -> ExerciseSummary | None:
    """None : la main d'où viennent les joueurs n'existe pas."""
    hand = db.get(Hand, hand_id)
    if hand is None:
        return None
    if not any(player.est_heros for player in hand.players):
        raise IllegalAction("Tu ne joues pas dans cette main : choisis-en une autre.")
    if button_seat not in {player.seat for player in hand.players}:
        raise IllegalAction("Le bouton doit être un joueur de la table.")
    if not 1 <= len(boards) <= MAX_BOARDS:
        raise IllegalAction(f"Prépare de 1 à {MAX_BOARDS} boards.")
    if len({label for label, _ in boards}) != len(boards):
        raise IllegalAction("Deux boards portent le même nom.")
    held: list[str] = []
    prepared = []
    for label, board in boards:
        try:
            held, slots = check_cards(cards, board)
        except IllegalAction as error:
            raise IllegalAction(f"{label} : {error}") from error
        prepared.append({"label": label, "cards": slots})
    exercise = Exercise(
        hand_id=hand_id,
        name=name,
        button_seat=button_seat,
        cards=" ".join(held),
        boards=prepared,
    )
    db.add(exercise)
    db.commit()
    return _summary(exercise, hand)


def list_exercises(db: Session) -> list[ExerciseSummary]:
    """Du plus récent au plus ancien."""
    rows = db.execute(
        select(Exercise, Hand).join(Hand, Hand.id == Exercise.hand_id).order_by(Exercise.id.desc())
    )
    return [_summary(exercise, hand) for exercise, hand in rows]


def delete_exercise(db: Session, exercise_id: int) -> bool:
    """Les simulations déjà lancées restent. False : l'exercice n'existe pas."""
    exercise = db.get(Exercise, exercise_id)
    if exercise is None:
        return False
    db.delete(exercise)
    db.commit()
    return True


def start_exercise(db: Session, exercise_id: int) -> Simulation | None:
    """Lance l'exercice depuis le début. None : il n'existe pas."""
    exercise = db.get(Exercise, exercise_id)
    if exercise is None:
        return None
    return deal(
        db,
        db.get_one(Hand, exercise.hand_id),
        exercise.button_seat,
        exercise.cards.split(),
        [PreparedBoard(board["label"], board["cards"]) for board in exercise.boards],
        exercise.name,
    )


def _summary(exercise: Exercise, hand: Hand) -> ExerciseSummary:
    return ExerciseSummary(
        id=exercise.id,
        hand_id=hand.id,
        name=exercise.name,
        created_at=exercise.created_at,
        stakes=hand.stakes,
        boards=len(exercise.boards),
    )
