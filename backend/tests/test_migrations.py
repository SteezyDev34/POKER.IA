from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, text

ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"


def has_pgvector(engine: Engine) -> bool:
    with engine.connect() as connection:
        query = text("SELECT count(*) FROM pg_extension WHERE extname = 'vector'")
        return connection.execute(query).scalar_one() == 1


def test_pgvector_works(engine: Engine) -> None:
    with engine.connect() as connection:
        distance = connection.execute(text("SELECT '[0,0]'::vector <-> '[3,4]'::vector"))
        assert distance.scalar_one() == 5


def test_migrations_go_down_and_up(engine: Engine) -> None:
    config = Config(ALEMBIC_INI)

    command.downgrade(config, "base")
    assert not has_pgvector(engine)

    command.upgrade(config, "head")
    assert has_pgvector(engine)


def test_models_match_migrations(engine: Engine) -> None:
    """Échoue si une table est modifiée dans le code sans migration."""
    command.check(Config(ALEMBIC_INI))
