"""Boucle qui fait dialoguer le modèle et les outils, et journal de chaque appel."""

import hashlib
import json
import logging
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from time import monotonic
from typing import Any

import anthropic
import httpx2
from anthropic.types import Message
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.coach.errors import CoachConflict, CoachError, CoachUnavailable
from app.coach.events import Listener, StepEvent, TextEvent, ignore_events
from app.coach.numbers import numbers_in
from app.coach.pricing import estimate_cost
from app.coach.tools import ToolContext, ToolResult, run_tool, tool_definitions
from app.config import get_settings
from app.db.models import CoachRun, CoachStep, Hand, RunKind, RunStatus, StepKind

logger = logging.getLogger(__name__)

PROMPT = (Path(__file__).parent / "prompt.md").read_text(encoding="utf-8")
# À augmenter à chaque modification voulue des consignes.
PROMPT_NUMBER = 1

EFFORT = "medium"
# Réflexion du modèle comprise.
MAX_TOKENS = 32_000
# Durée maximale d'une demande, vérifiée avant chaque appel au modèle.
MAX_SECONDS = 600
# Sans aucune nouvelle de l'API pendant ce temps, l'appel est abandonné.
SILENCE_SECONDS = 120


@lru_cache
def get_client() -> anthropic.Anthropic:
    key = get_settings().anthropic_api_key.get_secret_value()
    if not key:
        raise CoachUnavailable(
            "Clé API absente : l'ajouter dans le fichier .env, à la ligne ANTHROPIC_API_KEY, "
            "puis relancer l'API."
        )
    return anthropic.Anthropic(api_key=key, timeout=SILENCE_SECONDS)


def prompt_version(schema: dict[str, Any] | None = None) -> str:
    """Numéro des consignes, suivi d'une empreinte de tout ce qui peut changer la réponse."""
    content = json.dumps([PROMPT, EFFORT, tool_definitions(), schema], sort_keys=True)
    return f"{PROMPT_NUMBER}-{hashlib.sha256(content.encode()).hexdigest()[:8]}"


def check_session_is_over(db: Session) -> None:
    """Refuse d'aider pendant que le héros joue : c'est interdit par les salles."""
    minutes = get_settings().import_quiet_minutes
    latest = db.scalar(select(Hand.date).order_by(Hand.date.desc()).limit(1))
    if latest is not None and datetime.now(UTC) - latest < timedelta(minutes=minutes):
        raise CoachConflict(
            f"Une main a été jouée il y a moins de {minutes} minutes. Le coach ne sert qu'après "
            "la session : réessayer plus tard."
        )


@contextmanager
def recorded_run(
    db: Session,
    kind: RunKind,
    version: str,
    hand_id: int | None = None,
    question: str | None = None,
) -> Iterator[CoachRun]:
    """Enregistre la demande, puis sa réussite ou son échec."""
    run = CoachRun(
        kind=kind,
        hand_id=hand_id,
        question=question,
        model=get_settings().coach_model,
        prompt_version=version,
        status=RunStatus.RUNNING,
        started_at=datetime.now(UTC),
    )
    db.add(run)
    db.commit()
    started = monotonic()
    try:
        yield run
        run.status = RunStatus.DONE
    except BaseException as error:
        db.rollback()
        run.status = RunStatus.FAILED
        run.error = str(error) if isinstance(error, CoachError) else "Erreur interne."
        raise
    finally:
        run.duration_ms = _elapsed(started)
        db.commit()


class Conversation:
    """Échange avec le modèle. L'historique ne fait que s'allonger : l'API refuse toute retouche."""

    def __init__(
        self,
        client: anthropic.Anthropic,
        db: Session,
        run: CoachRun,
        schema: dict[str, Any] | None = None,
        listener: Listener = ignore_events,
    ) -> None:
        self.client = client
        self.db = db
        self.run = run
        self.listener = listener
        self.context = ToolContext(db, run.hand_id)
        self.messages: list[Any] = []
        self.model_calls = 0
        self.started = monotonic()
        # Appels d'outils réussis : nom, paramètres, résultat.
        self.results: list[tuple[str, dict[str, Any], Any]] = []
        self.output_config: dict[str, Any] = {"effort": EFFORT}
        if schema is not None:
            self.output_config["format"] = {"type": "json_schema", "schema": schema}

    def call_tool(self, name: str, arguments: dict[str, Any]) -> ToolResult:
        """Exécute un outil et le note dans le journal."""
        self.listener(StepEvent(tool=name))
        started = monotonic()
        try:
            result = run_tool(self.context, name, arguments)
        except Exception:
            logger.exception("Outil %s en échec", name)
            self.db.rollback()
            result = ToolResult("Erreur interne de l'outil : continuer sans lui.", is_error=True)
        self._record(
            kind=StepKind.TOOL,
            name=name,
            arguments=arguments,
            result=result.content,
            is_error=result.is_error,
            duration_ms=_elapsed(started),
        )
        if not result.is_error:
            self.results.append((name, arguments, json.loads(result.content)))
        return result

    def known_numbers(self) -> Iterable[float]:
        for _, arguments, result in self.results:
            yield from numbers_in(arguments)
            yield from numbers_in(result)

    def ask(self, text: str) -> str:
        """Envoie un message et exécute les outils demandés, jusqu'à la réponse finale."""
        self.messages.append({"role": "user", "content": text})
        while True:
            response = self._call_model()
            self.messages.append({"role": "assistant", "content": response.content})
            if response.stop_reason == "end_turn":
                texts = [block.text for block in response.content if block.type == "text"]
                if not texts or not texts[-1].strip():
                    raise CoachError("Le modèle a rendu une réponse vide.")
                # Avec un format imposé, la réponse est dans le dernier bloc.
                return texts[-1] if "format" in self.output_config else "\n\n".join(texts)

            results = []
            for block in response.content:
                if block.type == "tool_use":
                    result = self.call_tool(block.name, block.input)
                    results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": result.content,
                            "is_error": result.is_error,
                        }
                    )
            self.messages.append({"role": "user", "content": results})

    def _call_model(self) -> Message:
        """Un appel au modèle, qui se termine par une réponse ou par des outils à exécuter."""
        retried = False
        while True:
            limit = get_settings().coach_max_iterations
            if self.model_calls >= limit:
                raise CoachError(f"Arrêt après {limit} appels au modèle, sans réponse finale.")
            if monotonic() - self.started > MAX_SECONDS:
                raise CoachError(f"Arrêt après {MAX_SECONDS // 60} minutes, sans réponse finale.")
            self.model_calls += 1
            response = self._send()
            match response.stop_reason:
                case "end_turn" | "tool_use":
                    return response
                case "schema_enforcement_failed" if not retried:
                    # Réponse à jeter : la même demande peut réussir au second essai.
                    retried = True
                case "schema_enforcement_failed":
                    raise CoachError("Le modèle n'a pas respecté le format demandé.")
                case "max_tokens":
                    raise CoachError("La réponse du modèle est trop longue : elle a été coupée.")
                case "refusal":
                    raise CoachError("Le modèle a refusé de répondre à cette demande.")
                case reason:
                    raise CoachError(f"Le modèle s'est arrêté sans finir ({reason}).")

    def _send(self) -> Message:
        self.listener(StepEvent(tool=None))
        model = self.run.model
        # Rend la connexion à la base pendant l'appel, qui peut durer.
        self.db.commit()
        started = monotonic()
        try:
            with self.client.messages.stream(
                model=model,
                max_tokens=MAX_TOKENS,
                system=PROMPT,
                tools=tool_definitions(),
                messages=self.messages,
                output_config=self.output_config,
                cache_control={"type": "ephemeral"},
            ) as stream:
                # Un format imposé donne du JSON, illisible tant qu'il n'est pas complet.
                if "format" not in self.output_config:
                    for piece in stream.text_stream:
                        self.listener(TextEvent(text=piece))
                response = stream.get_final_message()
        except (anthropic.APIError, httpx2.HTTPError) as error:
            failure = _explain(error)
            logger.warning("Appel à l'API Claude en échec : %r", error)
            self._record(
                kind=StepKind.MODEL,
                name=model,
                result=str(failure),
                is_error=True,
                duration_ms=_elapsed(started),
            )
            raise failure from error
        usage = response.usage
        self._record(
            kind=StepKind.MODEL,
            name=response.model,
            result="\n\n".join(block.text for block in response.content if block.type == "text"),
            is_error=response.stop_reason not in ("end_turn", "tool_use"),
            duration_ms=_elapsed(started),
            input_tokens=usage.input_tokens,
            cache_write_tokens=usage.cache_creation_input_tokens or 0,
            cache_read_tokens=usage.cache_read_input_tokens or 0,
            output_tokens=usage.output_tokens,
            cost_usd=estimate_cost(model, usage),
        )
        return response

    def _record(self, **values: Any) -> None:
        self.run.steps.append(CoachStep(ordre=len(self.run.steps) + 1, **values))
        # Tout de suite : le journal doit rester même si la suite échoue.
        self.db.commit()


def _elapsed(started: float) -> int:
    return round((monotonic() - started) * 1000)


def _explain(error: Exception) -> CoachUnavailable:
    status = error.status_code if isinstance(error, anthropic.APIStatusError) else None
    # Un crédit épuisé peut arriver en erreur 400, avec ce seul indice dans le message.
    if status == 402 or "credit balance" in str(error).lower():
        text = "Crédit épuisé : en ajouter sur https://platform.claude.com, partie Billing."
    elif status in (401, 403):
        text = "Clé API refusée : vérifier ANTHROPIC_API_KEY dans le fichier .env."
    elif status == 404:
        text = "Modèle inconnu : vérifier COACH_MODEL dans le fichier .env."
    elif status == 429:
        text = "Limite d'utilisation de l'API atteinte : réessayer plus tard."
    elif status is not None and status < 500:
        text = f"Demande refusée par l'API Claude (erreur {status})."
    elif isinstance(error, anthropic.APITimeoutError | httpx2.TimeoutException):
        text = "L'API Claude n'a pas répondu à temps : réessayer."
    elif status is None and isinstance(error, anthropic.APIConnectionError | httpx2.HTTPError):
        text = "API Claude injoignable : vérifier la connexion internet."
    else:
        text = "L'API Claude est indisponible ou saturée : réessayer plus tard."
    return CoachUnavailable(text)
