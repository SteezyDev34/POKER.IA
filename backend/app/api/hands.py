from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status

from app.db.session import SessionDep
from app.hands.dashboard import HeroDashboard, hero_dashboard
from app.hands.opponents import OpponentsReport, opponents_report
from app.hands.players import TablePlayer, table_players
from app.hands.queries import HandDetail, HandPage, HandSearch, Result, get_hand, list_hands
from app.stats.counts import HandFilter
from app.stats.profiles import PlayerProfile, player_profiles

router = APIRouter()

NOT_FOUND = {status.HTTP_404_NOT_FOUND: {"description": "Introuvable"}}

# Limite des identifiants PostgreSQL (bigint).
Id = Annotated[int, Path(ge=1, lt=2**63)]


def hand_filter(
    session_id: Annotated[int | None, Query(ge=1, lt=2**63)] = None,
    first_day: Annotated[date | None, Query(description="Premier jour, compris")] = None,
    last_day: Annotated[date | None, Query(description="Dernier jour, compris")] = None,
) -> HandFilter:
    return HandFilter.for_days(session_id, first_day, last_day)


HandFilterDep = Annotated[HandFilter, Depends(hand_filter)]


@router.get("/hands", tags=["mains"])
def read_hands(
    db: SessionDep,
    hands: HandFilterDep,
    position: Annotated[str | None, Query(description="Position du héros : BTN, SB, UTG…")] = None,
    result: Annotated[Result | None, Query(description="Résultat du héros")] = None,
    page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> HandPage:
    """Liste les mains, de la plus récente à la plus ancienne."""
    search = HandSearch(hands, position.upper() if position else None, result)
    return list_hands(db, search, page, page_size)


@router.get("/hands/{hand_id}", tags=["mains"], responses=NOT_FOUND)
def read_hand(db: SessionDep, hand_id: Id) -> HandDetail:
    """Une main complète : joueurs, actions, board et texte d'origine."""
    hand = get_hand(db, hand_id)
    if hand is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Main introuvable.")
    return hand


@router.get("/hands/{hand_id}/players", tags=["mains"], responses=NOT_FOUND)
def read_table_players(
    db: SessionDep,
    hand_id: Id,
    all_hands: Annotated[
        bool, Query(description="Compter aussi cette main et les suivantes")
    ] = False,
) -> list[TablePlayer]:
    """Profils et mains précédentes de chaque joueur, tels qu'ils étaient avant cette main."""
    players = table_players(db, hand_id, all_hands)
    if players is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Main introuvable.")
    return players


@router.get("/hero/dashboard", tags=["joueurs"])
def read_hero_dashboard(db: SessionDep, hands: HandFilterDep) -> HeroDashboard | None:
    """Résultat, stats et style de jeu du héros. Vide s'il n'a joué aucune des mains choisies."""
    return hero_dashboard(db, hands)


@router.get("/opponents", tags=["joueurs"])
def read_opponents(db: SessionDep) -> OpponentsReport:
    """Tendances de tous les adversaires réunis, et profils de ceux souvent croisés."""
    return opponents_report(db)


@router.get("/players/{player_id}/profile", tags=["joueurs"], responses=NOT_FOUND)
def read_profile(db: SessionDep, player_id: Id, hands: HandFilterDep) -> PlayerProfile:
    """Stats, profil et nombre de mains d'un joueur, sur toutes ses mains ou une partie."""
    profiles = player_profiles(db, hands, player_id)
    if not profiles:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Aucune main de ce joueur ne correspond.")
    return profiles[0]
