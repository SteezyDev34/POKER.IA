from functools import lru_cache
from pathlib import Path

from pydantic import PositiveInt, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Réglages lus dans l'environnement, puis dans le fichier .env à la racine du dépôt."""

    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    postgres_user: str
    postgres_password: SecretStr
    postgres_db: str
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    # Au-delà de cette pause entre deux mains à une table, une nouvelle session commence.
    session_gap_minutes: PositiveInt = 30
    # Le coach refuse de répondre si une main est plus récente : il sert après la session.
    import_quiet_minutes: PositiveInt = 30
    # Ne sert que si l'API Claude est choisie dans les réglages.
    anthropic_api_key: SecretStr = SecretStr("")
    coach_model: str = "claude-opus-5-6"
    # Nombre maximal d'appels au modèle pour une réponse.
    coach_max_iterations: PositiveInt = 15

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
