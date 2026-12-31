"""Les tests tournent sur une base à part (<POSTGRES_DB>_test), recréée à chaque lancement."""

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from app.api.coach import client_factory
from app.config import get_settings
from app.db.session import get_engine, get_session
from app.main import app
from tests.fake_claude import FakeClaude

ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    main_url = get_settings().database_url
    test_db = f"{main_url.database}_test"
    admin = create_engine(main_url, isolation_level="AUTOCOMMIT")
    drop = text(f'DROP DATABASE IF EXISTS "{test_db}" WITH (FORCE)')
    with admin.connect() as connection:
        connection.execute(drop)
        connection.execute(text(f'CREATE DATABASE "{test_db}"'))

    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(os.environ, "POSTGRES_DB", test_db)
        get_settings.cache_clear()
        get_engine.cache_clear()
        command.upgrade(Config(ALEMBIC_INI), "head")
        yield get_engine()
        get_engine().dispose()

    get_settings.cache_clear()
    get_engine.cache_clear()
    with admin.connect() as connection:
        connection.execute(drop)
    admin.dispose()


@pytest.fixture
def client(engine: Engine) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    """Session annulée à la fin du test, même si le code testé fait des commits."""
    with engine.connect() as connection:
        transaction = connection.begin()
        with Session(connection, join_transaction_mode="create_savepoint") as session:
            yield session
        transaction.rollback()


@pytest.fixture
def api(client: TestClient, db: Session) -> Iterator[TestClient]:
    """Client de l'API dont les écritures sont annulées à la fin du test."""
    app.dependency_overrides[get_session] = lambda: db
    yield client
    app.dependency_overrides.clear()


@pytest.fixture
def coach(api: TestClient) -> Iterator[Any]:
    """`coach(réponses…)` branche Claude Code sur une fausse API."""

    def plug(*replies: Any) -> FakeClaude:
        fake = FakeClaude(*replies)
        app.dependency_overrides[client_factory] = lambda: lambda _: fake.client
        return fake

    yield plug
