from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Classe mère des tables. Alembic compare ses métadonnées à la base."""
