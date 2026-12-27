"""Lance le coach sur les mains de test, dans une base à part, et rend les résultats un à un."""

import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from threading import Event, Lock

import anthropic
from alembic import command
from alembic.config import Config
from pydantic import BaseModel
from sqlalchemy import Connection, Engine, create_engine, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.coach.errors import CoachError, CoachUnavailable
from app.coach.review import HandAnalysis, analyse_hand
from app.config import get_settings
from app.db.models import CoachRun
from app.db.session import get_engine
from app.evaluation.grading import Grade, grade
from app.evaluation.hands import Case, add_case, add_history

ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"
# Nombre d'échecs de l'API (clé refusée, crédit épuisé, réseau…) à partir duquel on s'arrête.
MAX_UNAVAILABLE = 3


class DatabaseBusy(Exception):
    """La base d'évaluation sert déjà."""


class Result(BaseModel):
    """Un essai sur une main."""

    case_id: str
    attempt: int
    analysis: HandAnalysis | None = None
    grade: Grade | None = None
    error: str | None = None
    # L'IA n'a pas pu répondre : l'essai ne dit rien de la qualité du coach.
    unavailable: bool = False
    # Coût estimé en dollars, même si l'essai a échoué. None : prix du modèle inconnu.
    cost_usd: Decimal | None = Decimal(0)


@contextmanager
def evaluation_database() -> Iterator[Engine]:
    """Base neuve, effacée à la fin. Les vraies mains et leurs stats ne sont jamais touchées."""
    main_url = get_settings().database_url
    name = f"{main_url.database}_evaluation"
    before = os.environ.get("POSTGRES_DB")
    admin = create_engine(main_url, isolation_level="AUTOCOMMIT")
    drop = text(f'DROP DATABASE IF EXISTS "{name}"')
    try:
        with admin.connect() as connection:
            try:
                connection.execute(drop)
            except OperationalError as error:
                # Sans FORCE : ne pas couper une évaluation en cours, déjà payée.
                raise DatabaseBusy("Une évaluation est déjà en cours.") from error
            connection.execute(text(f'CREATE DATABASE "{name}"'))
        _use_database(name)
        engine = get_engine()
        try:
            command.upgrade(Config(ALEMBIC_INI), "head")
            yield engine
        finally:
            engine.dispose()
            with admin.connect() as connection:
                connection.execute(drop)
    finally:
        _use_database(before)
        admin.dispose()


def _use_database(name: str | None) -> None:
    if name is None:
        os.environ.pop("POSTGRES_DB", None)
    else:
        os.environ["POSTGRES_DB"] = name
    get_settings.cache_clear()
    get_engine.cache_clear()


def evaluate(
    client: anthropic.Anthropic,
    engine: Engine,
    cases: list[Case],
    attempts: int,
    parallel: int,
    budget: Decimal,
) -> Iterator[Result]:
    """Rend chaque résultat dès qu'il est prêt. S'arrête d'elle-même une fois le budget atteint.

    Les essais déjà commencés se terminent : le budget peut être un peu dépassé.
    """
    with Session(engine) as db:
        add_history(db)
        db.commit()

    stop, lock = Event(), Lock()
    spent, unavailable = Decimal(0), 0

    def work(case: Case, attempt: int) -> Result | None:
        nonlocal spent, unavailable
        if stop.is_set():
            return None
        with engine.connect() as connection:
            result = run_case(client, connection, case, attempt)
        with lock:
            spent += result.cost_usd or 0
            unavailable += result.unavailable
            if spent >= budget or unavailable >= MAX_UNAVAILABLE:
                stop.set()
        return result

    with ThreadPoolExecutor(parallel) as pool:
        try:
            # Un essai de chaque main avant les suivants : un arrêt laisse un résultat équilibré.
            jobs = [
                pool.submit(work, case, attempt)
                for attempt in range(1, attempts + 1)
                for case in cases
            ]
            for job in as_completed(jobs):
                if (result := job.result()) is not None:
                    yield result
        finally:
            # Ctrl+C ou erreur : ne plus rien lancer de payant.
            stop.set()


def run_case(
    client: anthropic.Anthropic, connection: Connection, case: Case, attempt: int
) -> Result:
    """Un essai, dans une transaction annulée à la fin : il ne voit pas les autres mains de test."""
    transaction = connection.begin()
    try:
        with Session(connection, join_transaction_mode="create_savepoint") as db:
            hand_id = add_case(db, case, attempt)
            db.commit()
            result = Result(case_id=case.id, attempt=attempt)
            try:
                result.analysis = analyse_hand(client, db, hand_id)
                assert result.analysis is not None
                result.grade = grade(case, result.analysis)
            except CoachError as error:
                result.error = str(error)
                result.unavailable = isinstance(error, CoachUnavailable)
            result.cost_usd = _cost(db, hand_id)
            return result
    finally:
        transaction.rollback()


def _cost(db: Session, hand_id: int) -> Decimal | None:
    run = db.scalars(select(CoachRun).where(CoachRun.hand_id == hand_id)).one()
    costs = [step.cost_usd for step in run.steps if step.output_tokens is not None]
    return None if None in costs else sum(costs, Decimal(0))
