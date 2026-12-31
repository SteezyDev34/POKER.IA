"""Conversation entre le modèle et les outils, et journal de chaque appel."""

import asyncio
import hashlib
import json
import logging
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from typing import Any, Self

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeSDKClient,
    ClaudeSDKError,
    Message,
    RateLimitEvent,
    ResultMessage,
    SdkMcpTool,
    StreamEvent,
    TextBlock,
    ToolAnnotations,
    ToolUseBlock,
)
from pydantic_core import from_json
from sqlalchemy.orm import Session

from app.coach.claude_code import ANSWER_TOOL, SIGN_IN, ClaudeCode
from app.coach.errors import CoachError, CoachUnavailable
from app.coach.events import DraftEvent, Listener, StepEvent, TextEvent, ignore_events
from app.coach.numbers import numbers_in
from app.coach.pricing import estimate_cost
from app.coach.tools import ToolContext, ToolResult, run_tool, tool_definitions
from app.config import get_settings
from app.db.models import (
    CoachProvider,
    CoachRun,
    CoachSpeed,
    CoachStep,
    RunKind,
    RunStatus,
    StepKind,
)

logger = logging.getLogger(__name__)

PROMPT = (Path(__file__).parent / "prompt.md").read_text(encoding="utf-8")
# À augmenter à chaque modification voulue des consignes.
PROMPT_NUMBER = 2

EFFORTS = {CoachSpeed.FAST: "low", CoachSpeed.DEEP: "medium"}
# L'effort change peu la longueur de la réponse, qui prend plus de la moitié du temps.
BRIEF = """
# Réponse brève

L'utilisateur a choisi des réponses rapides. Va droit au but : une seule phrase courte par champ \
de texte, deux au plus pour l'explication d'une décision importante. Compare deux ou trois \
possibilités, pas plus. À une question, réponds en quelques phrases. Les règles sur les chiffres, \
les sources et l'échantillon restent les mêmes.
"""
# Durée maximale d'une demande, corrections comprises.
MAX_SECONDS = 600
# Au-delà, Claude Code rangerait le résultat d'un outil dans un fichier que le coach ne lit pas.
MAX_RESULT_CHARACTERS = 500_000


def instructions(prompt: str, speed: CoachSpeed) -> str:
    return prompt + BRIEF if speed is CoachSpeed.FAST else prompt


def prompt_version(
    speed: CoachSpeed, schema: dict[str, Any] | None = None, prompt: str = PROMPT
) -> str:
    """Numéro des consignes, suivi d'une empreinte de tout ce qui peut changer la réponse."""
    asked = [instructions(prompt, speed), EFFORTS[speed], tool_definitions(), schema]
    content = json.dumps(asked, sort_keys=True)
    return f"{PROMPT_NUMBER}-{hashlib.sha256(content.encode()).hexdigest()[:8]}"


@contextmanager
def recorded_run(
    db: Session,
    kind: RunKind,
    version: str,
    hand_id: int | None = None,
    question: str | None = None,
    simulation_id: int | None = None,
    result: dict[str, Any] | None = None,
) -> Iterator[CoachRun]:
    """Enregistre la demande, puis sa réussite ou son échec."""
    run = CoachRun(
        kind=kind,
        hand_id=hand_id,
        question=question,
        simulation_id=simulation_id,
        result=result,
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
    """Échange avec le modèle, par Claude Code. S'utilise avec `with`, qui arrête le programme."""

    def __init__(
        self,
        client: ClaudeCode,
        db: Session,
        run: CoachRun,
        schema: dict[str, Any] | None = None,
        listener: Listener = ignore_events,
        prompt: str = PROMPT,
        draft: Callable[[dict[str, Any]], str] | None = None,
    ) -> None:
        """`draft` : texte à montrer pendant l'écriture d'une réponse au format imposé."""
        self.provider = client.provider
        self.db = db
        self.run = run
        self.schema = schema
        self.listener = listener
        self.draft = draft
        self.context = ToolContext(db, run.hand_id, simulated=run.simulation_id is not None)
        self.started = monotonic()
        # Appels d'outils réussis : nom, paramètres, résultat.
        self.results: list[tuple[str, dict[str, Any], Any]] = []
        self.steps = 0
        self.call: ModelCall | None = None
        self.limit_resets_at: int | None = None
        self.max_calls = get_settings().coach_max_iterations
        self.claude = ClaudeSDKClient(
            client.options(
                model=run.model,
                effort=EFFORTS[client.speed],
                prompt=instructions(prompt, client.speed),
                tools=[self._as_tool(definition) for definition in tool_definitions()],
                max_turns=self.max_calls,
                schema=schema,
            )
        )
        self.connected = False
        # Garde le même programme, donc la même conversation, d'un message à l'autre.
        self.runner = asyncio.Runner()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        try:
            self.runner.run(self.claude.disconnect())
        finally:
            self.runner.close()

    def _as_tool(self, definition: dict[str, Any]) -> SdkMcpTool[Any]:
        name = definition["name"]

        async def handler(arguments: dict[str, Any]) -> dict[str, Any]:
            result = self.call_tool(name, arguments)
            return {
                "content": [{"type": "text", "text": result.content}],
                "is_error": result.is_error,
            }

        return SdkMcpTool(
            name=name,
            description=definition["description"],
            input_schema=definition["input_schema"],
            handler=handler,
            annotations=ToolAnnotations(
                readOnlyHint=True, maxResultSizeChars=MAX_RESULT_CHARACTERS
            ),
        )

    def call_tool(self, name: str, arguments: dict[str, Any]) -> ToolResult:
        """Exécute un outil et le note dans le journal."""
        self.listener(StepEvent(tool=name))
        order = self._next_order()
        started = monotonic()
        try:
            result = run_tool(self.context, name, arguments)
        except Exception:
            logger.exception("Outil %s en échec", name)
            self.db.rollback()
            result = ToolResult("Erreur interne de l'outil : continuer sans lui.", is_error=True)
        self._record(
            ordre=order,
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
        """Envoie un message et rend la réponse finale, une fois les outils demandés exécutés.

        Avec un format imposé, la réponse est du JSON.
        """
        # Rend la connexion à la base pendant l'appel, qui peut durer.
        self.db.commit()
        try:
            result = self.runner.run(self._exchange(text))
        except TimeoutError as error:
            raise CoachError(
                f"Arrêt après {MAX_SECONDS // 60} minutes, sans réponse finale."
            ) from error
        except ClaudeSDKError as error:
            logger.warning("Claude Code en échec : %r", error)
            raise CoachUnavailable("Claude Code s'est arrêté : réessayer.") from error
        return self._answer(result)

    async def _exchange(self, text: str) -> ResultMessage:
        async with asyncio.timeout(MAX_SECONDS - (monotonic() - self.started)):
            if not self.connected:
                await self.claude.connect()
                self.connected = True
            await self.claude.query(text)
            result = None
            async for message in self.claude.receive_response():
                self._follow(message)
                if isinstance(message, ResultMessage):
                    result = message
        if result is None:
            raise CoachUnavailable("Claude Code s'est arrêté avant de répondre : réessayer.")
        return result

    def _follow(self, message: Message) -> None:
        """Note chaque appel au modèle et transmet le texte au fur et à mesure."""
        if isinstance(message, RateLimitEvent):
            info = message.rate_limit_info
            self.limit_resets_at = info.resets_at if info.status == "rejected" else None
        elif isinstance(message, AssistantMessage) and self.call is not None:
            for block in message.content:
                if isinstance(block, TextBlock):
                    self.call.texts.append(block.text)
                elif isinstance(block, ToolUseBlock) and block.name == ANSWER_TOOL:
                    self.call.texts.append(json.dumps(block.input, ensure_ascii=False))
        elif isinstance(message, StreamEvent):
            event = message.event
            match event["type"]:
                case "message_start":
                    self.listener(StepEvent(tool=None))
                    self.call = ModelCall(
                        self._next_order(), event["message"]["model"], event["message"]["usage"]
                    )
                case "content_block_delta" if self.schema is None:
                    # Un format imposé donne du JSON, illisible tant qu'il n'est pas complet.
                    if event["delta"]["type"] == "text_delta":
                        self.listener(TextEvent(text=event["delta"]["text"]))
                case "content_block_start" if self.call is not None:
                    self.call.answering = event["content_block"].get("name") == ANSWER_TOOL
                case "content_block_delta" if self.call is not None and self.call.answering:
                    self._show_draft(self.call, event["delta"].get("partial_json") or "")
                case "message_delta" if self.call is not None:
                    self._end_call(event["delta"].get("stop_reason"), event.get("usage") or {})

    def _show_draft(self, call: "ModelCall", piece: str) -> None:
        """Montre ce qui est déjà lisible d'une réponse au format imposé."""
        call.json += piece
        if self.draft is None:
            return
        try:
            text = self.draft(from_json(call.json, allow_partial="trailing-strings"))
        except (ValueError, TypeError, AttributeError):
            # Trop tôt, ou format non respecté : la vérification finale s'en charge.
            return
        if text and text != call.draft:
            call.draft = text
            self.listener(DraftEvent(text=text))

    def _end_call(self, stop_reason: str | None, usage: dict[str, Any]) -> None:
        call, self.call = self.call, None
        assert call is not None
        usage = call.usage | {name: count for name, count in usage.items() if count is not None}
        self._record(
            ordre=call.order,
            kind=StepKind.MODEL,
            name=call.model,
            result="\n\n".join(call.texts),
            is_error=stop_reason not in ("end_turn", "tool_use"),
            duration_ms=_elapsed(call.started),
            input_tokens=usage.get("input_tokens") or 0,
            cache_write_tokens=usage.get("cache_creation_input_tokens") or 0,
            cache_read_tokens=usage.get("cache_read_input_tokens") or 0,
            output_tokens=usage.get("output_tokens") or 0,
            cost_usd=estimate_cost(call.model, usage),
        )

    def _answer(self, result: ResultMessage) -> str:
        if result.stop_reason == "refusal":
            raise CoachError("Le modèle a refusé de répondre à cette demande.")
        if "output token maximum" in (result.result or ""):
            raise CoachError("La réponse du modèle est trop longue : elle a été coupée.")
        if result.terminal_reason == "api_error":
            failure = self._explain(result)
            logger.warning("Claude Code n'a pas pu répondre : %s", result.result)
            self._record(
                ordre=self._next_order(),
                kind=StepKind.MODEL,
                name=self.run.model,
                result=str(failure),
                is_error=True,
                duration_ms=result.duration_ms,
            )
            raise failure
        if result.subtype == "error_max_turns":
            raise CoachError(f"Arrêt après {self.max_calls} appels au modèle, sans réponse finale.")
        if (
            result.subtype == "error_max_structured_output_retries"
            or result.stop_reason == "schema_enforcement_failed"
        ):
            raise CoachError("Le modèle n'a pas respecté le format demandé.")
        if result.is_error:
            raise CoachError(f"Le modèle s'est arrêté sans finir ({result.subtype}).")
        if self.schema is not None:
            if result.structured_output is None:
                raise CoachError("Le modèle n'a pas respecté le format demandé.")
            return json.dumps(result.structured_output, ensure_ascii=False)
        if not (result.result or "").strip():
            raise CoachError("Le modèle a rendu une réponse vide.")
        return result.result or ""

    def _explain(self, result: ResultMessage) -> CoachError:
        status, said = result.api_error_status, (result.result or "").lower()
        if "hit your" in said or self.limit_resets_at is not None:
            text = "Limite de ton forfait Claude atteinte"
            if self.limit_resets_at is not None:
                moment = datetime.fromtimestamp(self.limit_resets_at)
                text += f" jusqu'au {moment:%d/%m à %H:%M}"
            text += ". Elle est partagée avec tes autres usages de Claude."
        elif self.provider is CoachProvider.API and status in (401, 403):
            text = "Clé API refusée : vérifier ANTHROPIC_API_KEY dans le fichier .env."
        elif "credit balance" in said or status == 402:
            text = "Crédit épuisé : en ajouter sur https://platform.claude.com, partie Billing."
        elif status in (401, 403) or "log in" in said or "logged in" in said or "/login" in said:
            text = f"Claude Code n'est plus connecté : {SIGN_IN}."
        elif status == 404 or "not available with" in said:
            text = (
                f"Le modèle {self.run.model} n'est pas accessible avec ce compte : en choisir un "
                "autre à la ligne COACH_MODEL du fichier .env."
            )
        elif status == 429:
            text = "Claude limite les demandes en ce moment : réessayer plus tard."
        elif status is not None and status < 500:
            text = f"Demande refusée par Claude (erreur {status})."
        elif status is None:
            text = "Claude est injoignable : vérifier la connexion internet."
        else:
            text = "Claude est indisponible ou saturé : réessayer plus tard."
        return CoachUnavailable(text)

    def _next_order(self) -> int:
        """Place dans le journal, prise au début d'une étape : un outil peut finir avant l'appel
        au modèle qui l'a demandé."""
        self.steps += 1
        return self.steps

    def _record(self, **values: Any) -> None:
        self.run.steps.append(CoachStep(**values))
        # Tout de suite : le journal doit rester même si la suite échoue.
        self.db.commit()


@dataclass
class ModelCall:
    """Appel au modèle en cours."""

    order: int
    model: str
    usage: dict[str, Any]
    texts: list[str] = field(default_factory=list)
    # Réponse au format imposé : en cours d'écriture ou non, JSON reçu, dernier texte montré.
    answering: bool = False
    json: str = ""
    draft: str = ""
    started: float = field(default_factory=monotonic)


def _elapsed(started: float) -> int:
    return round((monotonic() - started) * 1000)
