from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from app.config import get_settings


@lru_cache
def get_engine() -> Engine:
    return create_engine(
        get_settings().database_url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 3},
    )


def get_session() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session


def session_factory() -> Callable[[], AbstractContextManager[Session]]:
    """Pour un travail qui continue même si la page qui l'a demandé est fermée."""
    return lambda: Session(get_engine())


SessionDep = Annotated[Session, Depends(get_session)]
SessionFactoryDep = Annotated[
    Callable[[], AbstractContextManager[Session]], Depends(session_factory)
]
