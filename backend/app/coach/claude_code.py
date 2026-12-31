"""Claude Code, le programme qui interroge le modèle.

Il est fourni avec le paquet `claude-agent-sdk`. Selon les réglages, il utilise l'abonnement auquel
la commande `claude` est connectée, ou une clé API. Il ne garde ici que nos
outils : ni fichiers, ni commandes, ni réglages personnels.
"""

import json
import logging
import os
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import claude_agent_sdk
from claude_agent_sdk import ClaudeAgentOptions, SdkMcpTool, create_sdk_mcp_server
from sqlalchemy.orm import Session

from app.coach.errors import CoachUnavailable
from app.config import get_settings
from app.db.models import AppSettings, CoachProvider, CoachSpeed

logger = logging.getLogger(__name__)

PROGRAM = Path(claude_agent_sdk.__file__).parent / "_bundled" / "claude"
SERVER = "poker"
# Outil ajouté par Claude Code pour rendre une réponse au format imposé.
ANSWER_TOOL = "StructuredOutput"

ENVIRONMENT = {
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    # Nos outils sont peu nombreux : les donner tous d'emblée.
    "ENABLE_TOOL_SEARCH": "false",
    "CLAUDE_CODE_MAX_RETRIES": "3",
}
# Seules variables de l'ordinateur qui comptent : elles désignent la connexion à l'abonnement.
KEPT = ("CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN")
# Connexions qui passent par un abonnement. Les autres sont payantes à l'usage.
SUBSCRIPTION = ("claude.ai", "oauth_token")

SIGN_IN = "taper « claude auth login » dans un terminal et se connecter avec son compte Claude"


@dataclass(frozen=True)
class ClaudeCode:
    provider: CoachProvider = CoachProvider.CLAUDE_CODE
    # Variables ajoutées. Jamais affichées : elles peuvent contenir la clé API.
    environment: dict[str, str] = field(default_factory=dict, repr=False)
    speed: CoachSpeed = CoachSpeed.FAST

    def options(
        self,
        model: str,
        effort: Any,
        prompt: str,
        tools: list[SdkMcpTool[Any]],
        max_turns: int,
        schema: dict[str, Any] | None,
    ) -> ClaudeAgentOptions:
        # Dossier vide : Claude Code n'a aucun projet à lire.
        folder = Path(tempfile.gettempdir()) / "pokeria-coach"
        folder.mkdir(exist_ok=True)
        return ClaudeAgentOptions(
            cli_path=PROGRAM,
            cwd=folder,
            env=_environment() | self.environment,
            model=model,
            effort=effort,
            system_prompt=prompt,
            max_turns=max_turns,
            output_format=None if schema is None else {"type": "json_schema", "schema": schema},
            tools=[],
            mcp_servers={SERVER: create_sdk_mcp_server(SERVER, tools=tools)},
            allowed_tools=[f"mcp__{SERVER}"],
            strict_mcp_config=True,
            permission_mode="dontAsk",
            setting_sources=[],
            # Un pseudo ou une question ne doit jamais être pris pour une commande ou un fichier.
            verbatim_prompts=True,
            include_partial_messages=True,
            # Pas de copie de la conversation sur le disque : notre journal suffit.
            extra_args={"no-session-persistence": None},
            stderr=lambda line: logger.warning("Claude Code : %s", line),
        )


def _environment() -> dict[str, str]:
    """Efface les réglages de Claude venus d'ailleurs, surtout une clé API : elle passerait avant
    l'abonnement et serait facturée."""
    inherited = {
        name: ""
        for name in os.environ
        if name.startswith(("ANTHROPIC_", "CLAUDE_", "MCP_")) and name not in KEPT
    }
    return inherited | ENVIRONMENT


def get_provider(db: Session) -> CoachProvider:
    row = db.get(AppSettings, 1)
    return row.coach_provider if row else CoachProvider.CLAUDE_CODE


def set_provider(db: Session, provider: CoachProvider) -> None:
    db.merge(AppSettings(id=1, coach_provider=provider))
    db.commit()


def get_speed(db: Session) -> CoachSpeed:
    row = db.get(AppSettings, 1)
    return row.coach_speed if row else CoachSpeed.FAST


def set_speed(db: Session, speed: CoachSpeed) -> None:
    db.merge(AppSettings(id=1, coach_speed=speed))
    db.commit()


def get_client(db: Session) -> ClaudeCode:
    """L'IA choisie dans les réglages, ou la raison pour laquelle elle ne peut pas répondre."""
    provider, speed = get_provider(db), get_speed(db)
    if (problem := connection_problem(provider)) is not None:
        raise CoachUnavailable(problem)
    if provider is CoachProvider.CLAUDE_CODE:
        return ClaudeCode(speed=speed)
    # La clé passe avant toute connexion à un abonnement.
    key = get_settings().anthropic_api_key.get_secret_value()
    return ClaudeCode(provider, {"ANTHROPIC_API_KEY": key, "CLAUDE_CODE_OAUTH_TOKEN": ""}, speed)


def connection_problem(provider: CoachProvider) -> str | None:
    """Ce qui empêche le coach de répondre. Ne contacte pas l'IA et ne consomme rien."""
    if provider is CoachProvider.CLAUDE_CODE:
        return sign_in_problem()
    if get_settings().anthropic_api_key.get_secret_value():
        return None
    return (
        "Clé API absente : la créer sur platform.claude.com, l'ajouter dans le fichier .env à la "
        "ligne ANTHROPIC_API_KEY, puis relancer POKER.IA."
    )


def sign_in_problem() -> str | None:
    """Ce qui empêche d'utiliser l'abonnement."""
    try:
        done = subprocess.run(
            [PROGRAM, "auth", "status"],
            env=os.environ | _environment(),
            capture_output=True,
            text=True,
            timeout=20,
        )
        status = json.loads(done.stdout)
        method = status["authMethod"] if status["loggedIn"] else None
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError) as error:
        logger.warning("État de Claude Code illisible : %r", error)
        return "Claude Code ne démarre pas : relancer POKER.IA, puis mettre à jour ses paquets."
    if method is None:
        return f"Claude Code n'est pas connecté : {SIGN_IN}."
    if method not in SUBSCRIPTION:
        return (
            "Claude Code est connecté avec un compte payant à l'usage, pas avec un abonnement : "
            f"{SIGN_IN}."
        )
    return None
