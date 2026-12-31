"""Outils que le LLM peut appeler. Tout chiffre donné par le coach vient de l'un d'eux.

`tool_definitions` donne la liste à présenter au modèle ; `run_tool` exécute un appel. Une
erreur prévisible (main inconnue, carte illisible…) revient au modèle sous forme de message, pour
qu'il corrige sa demande ou dise ce qui manque au lieu d'inventer.
"""

import enum
import json
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError
from pydantic_core import to_jsonable_python
from sqlalchemy.orm import Session

from app.equity.service import EquityError, calc_equity, pot_odds
from app.hands.opponents import average_opponent
from app.hands.queries import get_hand, hand_moment, list_player_hands
from app.parsers.model import Street
from app.stats.counts import HandFilter, HandMoment
from app.stats.profiles import player_profiles
from app.stats.session_profile import session_profile

MAX_SESSION_HANDS = 30


class ToolError(Exception):
    """Demande impossible. Le message est destiné au modèle."""


@dataclass(frozen=True)
class ToolContext:
    db: Session
    # Main que le coach analyse. Aucun outil ne montre alors ce qui s'est passé après elle, quels
    # que soient les paramètres choisis par le modèle.
    reviewed_hand_id: int | None = None
    # La main analysée se joue autrement dans le simulateur : la vraie ne doit pas être montrée.
    simulated: bool = False


@dataclass(frozen=True)
class ToolResult:
    """Contenu du bloc `tool_result` : du JSON, ou un message si `is_error`."""

    content: str
    is_error: bool = False


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    arguments: type[BaseModel]
    run: Callable[[ToolContext, Any], Any]
    # Un outil inactif est défini mais n'est pas proposé au modèle.
    enabled: bool = True


class Position(enum.StrEnum):
    UTG = "UTG"
    UTG_1 = "UTG+1"
    UTG_2 = "UTG+2"
    UTG_3 = "UTG+3"
    LJ = "LJ"
    HJ = "HJ"
    CO = "CO"
    BTN = "BTN"
    SB = "SB"
    BB = "BB"


class TableFormat(enum.StrEnum):
    CASH = "cash"


class RangeAction(enum.StrEnum):
    OPEN = "open"
    CALL = "call"
    THREE_BET = "3bet"


# Les limites sont vérifiées ici et non dans le schéma : l'API ne les accepte pas toutes.
def _check_id(value: int) -> int:
    # Limite des identifiants PostgreSQL (bigint).
    if not 1 <= value < 2**63:
        raise ValueError("identifiant hors limites")
    return value


def _check_amount(value: float) -> float:
    if not 0 < value < 1e8:
        raise ValueError("montant hors limites")
    return value


def _check_text(value: str) -> str:
    if len(value) > 10_000:
        raise ValueError("texte trop long")
    return value


def _check_limit(value: int) -> int:
    if not 1 <= value <= MAX_SESSION_HANDS:
        raise ValueError(f"doit être entre 1 et {MAX_SESSION_HANDS}")
    return value


Id = Annotated[int, AfterValidator(_check_id)]
Amount = Annotated[float, AfterValidator(_check_amount)]
Text = Annotated[str, AfterValidator(_check_text)]

PlayerId = Annotated[Id, Field(description="player_id du joueur, donné par get_hand")]
SessionId = Annotated[Id, Field(description="session_id de la session, donné par get_hand")]
BeforeHandId = Annotated[
    Id | None,
    Field(
        description=(
            "hand_id de la main analysée : seules les mains jouées avant elle comptent. "
            "null pour prendre toute la session."
        )
    ),
]


class Arguments(BaseModel):
    # Un paramètre inconnu est une erreur.
    model_config = ConfigDict(extra="forbid")


class HandArguments(Arguments):
    hand_id: Annotated[Id, Field(description="Identifiant de la main")]


class EquityArguments(Arguments):
    hero: Annotated[Text, Field(description="Les deux cartes du héros, par exemple « Ah Kd »")]
    villain_range: Annotated[
        Text,
        Field(description="Mains possibles de l'adversaire, par exemple « QQ+, AKs, ATo-A8o »"),
    ]
    board: Annotated[
        Text,
        Field(
            description=(
                "Cartes communes visibles au moment de la décision, par exemple « As 9c 4h » : "
                "3, 4 ou 5 cartes, ou une chaîne vide préflop"
            )
        ),
    ]


class PotOddsArguments(Arguments):
    pot: Annotated[
        Amount,
        Field(description="Pot en bb avant de payer, mise adverse comprise : pot_before_bb"),
    ]
    to_call: Annotated[Amount, Field(description="Montant à payer en bb : to_call_bb")]


class RangeArguments(Arguments):
    format: Annotated[TableFormat, Field(description="Format de jeu")]
    position: Annotated[Position, Field(description="Position du joueur dont on veut la range")]
    action: Annotated[
        RangeAction,
        Field(
            description=(
                "open : premier à relancer ; call : suit une relance ; "
                "3bet : surrelance après une relance"
            )
        ),
    ]


class PlayerArguments(Arguments):
    player_id: PlayerId


class NoArguments(Arguments):
    # Pydantic omet « required » quand il est vide, alors que le schéma strict l'attend.
    model_config = ConfigDict(json_schema_extra={"required": []})


class SessionProfileArguments(Arguments):
    player_id: PlayerId
    session_id: SessionId
    before_hand_id: BeforeHandId


class SessionHandsArguments(Arguments):
    session_id: SessionId
    player_id: PlayerId
    before_hand_id: BeforeHandId
    limit: Annotated[
        int,
        AfterValidator(_check_limit),
        Field(description=f"Nombre de mains voulu, de 1 à {MAX_SESSION_HANDS}"),
    ]


class KnowledgeFilters(Arguments):
    """Chaque filtre vaut null s'il ne sert pas."""

    street: Annotated[Street | None, Field(description="Street concernée")]
    position: Annotated[Position | None, Field(description="Position du héros")]
    concept: Annotated[str | None, Field(description="Concept, par exemple « c-bet »")]
    source: Annotated[str | None, Field(description="Nom exact d'une formation")]


class KnowledgeArguments(Arguments):
    query: Annotated[Text, Field(description="Question ou concept cherché, en français")]
    filters: KnowledgeFilters


def _moment(context: ToolContext, hand_id: int) -> HandMoment:
    moment = hand_moment(context.db, hand_id)
    if moment is None:
        raise ToolError(f"Main {hand_id} introuvable.")
    return moment


def _horizon(context: ToolContext, before_hand_id: int | None = None) -> HandMoment | None:
    """Moment à partir duquel plus rien n'est montré : le plus ancien des deux demandés."""
    moments = [
        _moment(context, hand_id)
        for hand_id in (context.reviewed_hand_id, before_hand_id)
        if hand_id is not None
    ]
    return min(moments, key=lambda moment: (moment.date, moment.hand_id), default=None)


def _no_hands(player_id: int, where: str, horizon: HandMoment | None) -> ToolError:
    when = f" avant la main {horizon.hand_id}" if horizon else ""
    return ToolError(f"Aucune main du joueur {player_id}{where}{when}.")


def _get_hand(context: ToolContext, arguments: HandArguments) -> Any:
    moment, horizon = _moment(context, arguments.hand_id), _horizon(context)
    if horizon and (moment.date, moment.hand_id) > (horizon.date, horizon.hand_id):
        raise ToolError(
            f"La main {arguments.hand_id} a été jouée après la main analysée "
            f"({horizon.hand_id}) : le héros ne pouvait pas la connaître."
        )
    if context.simulated and arguments.hand_id == context.reviewed_hand_id:
        raise ToolError(
            "Cette main est la vraie main d'origine : elle dévoilerait la suite du coup simulé."
        )
    hand = get_hand(context.db, arguments.hand_id)
    if hand is None:
        return None
    # Le texte d'origine répète tout le reste.
    detail = hand.model_dump(exclude={"raw_text"})
    if hand.id == context.reviewed_hand_id:
        # Une décision se juge sans connaître la fin du coup.
        for key in ("pot_bb", "rake_bb"):
            del detail[key]
        for player in detail["players"]:
            del player["result_bb"]
            if not player["is_hero"]:
                player["cards"] = None
        detail["hidden"] = "Cartes adverses et résultats masqués : c'est la main analysée."
    return detail


def _calc_equity(_: ToolContext, arguments: EquityArguments) -> Any:
    return calc_equity(arguments.hero, arguments.villain_range, arguments.board)


def _pot_odds(_: ToolContext, arguments: PotOddsArguments) -> Any:
    return pot_odds(Decimal(str(arguments.pot)), Decimal(str(arguments.to_call)))


def _get_range(_: ToolContext, arguments: RangeArguments) -> Any:
    # Aucune range n'est encore enregistrée : elles viendront des formations (tâche 12).
    raise ToolError(
        f"Aucune range pour cette situation : {arguments.format}, {arguments.position}, "
        f"{arguments.action}. Ne pas en inventer : dire qu'elle manque, et présenter toute range "
        "estimée comme une déduction."
    )


def _get_player_profile(context: ToolContext, arguments: PlayerArguments) -> Any:
    horizon = _horizon(context)
    profiles = player_profiles(context.db, HandFilter(before=horizon), arguments.player_id)
    if not profiles:
        raise _no_hands(arguments.player_id, "", horizon)
    return profiles[0]


def _get_average_opponent(context: ToolContext, _: NoArguments) -> Any:
    horizon = _horizon(context)
    average = average_opponent(context.db, HandFilter(before=horizon))
    if average.players == 0:
        raise ToolError(
            f"Aucune main connue avant la main {horizon.hand_id}." if horizon else "Aucune main."
        )
    return average


def _get_session_profile(context: ToolContext, arguments: SessionProfileArguments) -> Any:
    horizon = _horizon(context, arguments.before_hand_id)
    profile = session_profile(context.db, arguments.player_id, arguments.session_id, horizon)
    if profile is None:
        raise _no_hands(arguments.player_id, f" dans la session {arguments.session_id}", horizon)
    return profile


def _get_session_hands(context: ToolContext, arguments: SessionHandsArguments) -> Any:
    horizon = _horizon(context, arguments.before_hand_id)
    chosen = HandFilter(session_id=arguments.session_id, before=horizon)
    total, hands = list_player_hands(context.db, arguments.player_id, chosen, arguments.limit)
    if not hands:
        raise _no_hands(arguments.player_id, f" dans la session {arguments.session_id}", horizon)
    # Le joueur est toujours le même : inutile de le répéter à chaque action.
    repeated = {"decisions": {"__all__": {"player_id", "pseudo"}}}
    return {
        "player_id": arguments.player_id,
        "session_id": arguments.session_id,
        "total_hands": total,
        "shown_hands": len(hands),
        "hands": [hand.model_dump(exclude=repeated) for hand in hands],
    }


def _search_knowledge(_: ToolContext, arguments: KnowledgeArguments) -> Any:
    raise ToolError("Les formations ne sont pas encore indexées.")


TOOLS = {
    tool.name: tool
    for tool in (
        Tool(
            "get_hand",
            "Renvoie une main complète : joueurs (player_id, position, stack, cartes si elles ont "
            "été montrées, résultat), actions dans l'ordre, board, pot, session_id. À appeler en "
            "premier pour analyser une main, puis pour le détail d'une main vue dans "
            "get_session_hands. Montants en big blinds (bb), sauf small_blind et big_blind, dans "
            "la devise de la table. Chaque action donne le pot juste avant elle (pot_before_bb) "
            "et le montant à payer (to_call_bb), à passer tels quels à pot_odds. Attention : le "
            "board, les cartes montrées et les résultats n'étaient pas connus du héros au moment "
            "de ses décisions. Pour la main analysée, cartes adverses et résultats sont masqués.",
            HandArguments,
            _get_hand,
        ),
        Tool(
            "calc_equity",
            "Calcule l'equity du héros, en %, contre une range adverse dont toutes les mains sont "
            "aussi probables. À appeler pour chaque décision où les chances de gagner comptent, "
            "avec seulement les cartes du board visibles à ce moment. Résultat exact dès le flop ; "
            "préflop, simulation juste à environ 0,1 point près. Un pot partagé compte pour "
            "moitié. villain_combos est le nombre de mains adverses possibles. Un seul adversaire "
            "à la fois ; les ranges pondérées ne sont pas gérées.",
            EquityArguments,
            _calc_equity,
        ),
        Tool(
            "pot_odds",
            "Calcule la cote du pot face à une mise : ratio (3 veut dire 3 à gagner pour 1 à "
            "payer) et required_equity, l'equity minimale en % pour qu'un suivi soit rentable. À "
            "comparer avec calc_equity. Ne tient pas compte des mises des streets suivantes. "
            "Inutile si to_call_bb vaut 0.",
            PotOddsArguments,
            _pot_odds,
        ),
        Tool(
            "get_range",
            "Renvoie la range préflop de référence tirée des formations de l'utilisateur, avec sa "
            "source, dans une notation acceptée par calc_equity. À appeler pour juger une action "
            "préflop ou estimer la range de départ d'un joueur. Si aucune range n'est enregistrée "
            "pour la situation, l'outil renvoie une erreur : il ne faut alors pas en inventer une.",
            RangeArguments,
            _get_range,
            # À activer avec les ranges des formations (tâche 12) : d'ici là, il échouerait
            # toujours et ferait perdre du temps. Le remettre alors dans prompt.md.
            enabled=False,
        ),
        Tool(
            "get_player_profile",
            "Renvoie le profil général d'un joueur sur tout l'historique connu : type de joueur, "
            "ajustement conseillé, nombre de mains (hands) et stats. Pour chaque stat : raw est la "
            "valeur observée, smoothed la valeur rapprochée de la moyenne quand l'échantillon est "
            "petit (à préférer), made et chances le nombre de réussites et d'occasions. Valeurs en "
            "%, sauf aggression, qui est un rapport (mises + relances) / suivis. À appeler pour "
            "adapter un conseil à l'adversaire. Toujours citer le nombre de mains ; rester prudent "
            "si confidence vaut « faible ».",
            PlayerArguments,
            _get_player_profile,
        ),
        Tool(
            "get_average_opponent",
            "Renvoie les tendances moyennes de tous les adversaires du héros réunis : nombre de "
            "mains (hands), de joueurs (players) et stats. À appeler quand un adversaire est "
            "inconnu ou compte trop peu de mains. Pour chaque stat : value est la moyenne "
            "observée, low et high sa fourchette à 95 %, usual_min et usual_max des repères "
            "courants à 6 joueurs, level sa place par rapport à eux. Seuls « above » et « below » "
            "sont des tendances nettes, avec leur sens (meaning) et un ajustement (advice). Avec "
            "« unclear » ou « too_few », ne rien en conclure. Mêmes unités que "
            "get_player_profile. C'est une moyenne : elle ne prouve rien sur un joueur précis.",
            NoArguments,
            _get_average_opponent,
        ),
        Tool(
            "get_session_profile",
            "Compare le jeu d'un joueur pendant une session avec ses habitudes dans ses autres "
            "sessions. À appeler pour savoir s'il jouait différemment ce jour-là. Renvoie les "
            "stats de la session (session_stats, session_hands), les habitudes (usual, null si "
            "inconnues), les écarts notables (gaps) et une phrase de résumé (summary). Seuls les "
            "écarts de gaps dépassent nettement le hasard : ne pas commenter les autres. Mêmes "
            "unités que get_player_profile. Dire « tilt possible », jamais « est en tilt ».",
            SessionProfileArguments,
            _get_session_profile,
        ),
        Tool(
            "get_session_hands",
            "Liste les mains d'un joueur à une table pendant une session, de la plus récente à la "
            "plus ancienne : position, stack, cartes si elles ont été montrées, décisions avec le "
            "pot et le montant à payer, total misé (invested_bb) et résultat (result_bb), en big "
            "blinds. À appeler pour voir ce que le héros avait déjà observé de ce joueur. "
            "total_hands compte aussi les mains non affichées. Pour une main complète, utiliser "
            "ensuite get_hand.",
            SessionHandsArguments,
            _get_session_hands,
        ),
        Tool(
            "search_knowledge",
            "Cherche dans les formations de l'utilisateur les passages sur un concept ou une "
            "situation. Renvoie au plus 5 passages, chacun avec text, source (formation), page et "
            "score de 0 à 1. À appeler pour appuyer un conseil stratégique et citer sa source. Si "
            "aucun passage ne convient, présenter le conseil comme une déduction.",
            KnowledgeArguments,
            _search_knowledge,
            # À activer avec la recherche dans les formations (tâche 25).
            enabled=False,
        ),
    )
}


def without_titles(schema: Any) -> Any:
    """Retire les titres ajoutés par Pydantic : ils répètent le nom des paramètres."""
    if isinstance(schema, dict):
        return {
            key: without_titles(value)
            for key, value in schema.items()
            if not (key == "title" and isinstance(value, str))
        }
    return [without_titles(item) for item in schema] if isinstance(schema, list) else schema


def tool_definitions() -> list[dict[str, Any]]:
    """Outils actifs, toujours dans le même ordre."""
    return [
        {
            "name": tool.name,
            "description": tool.description,
            "input_schema": without_titles(tool.arguments.model_json_schema()),
        }
        for tool in TOOLS.values()
        if tool.enabled
    ]


def run_tool(context: ToolContext, name: str, arguments: dict[str, Any]) -> ToolResult:
    """Exécute un appel demandé par le modèle."""
    tool = TOOLS.get(name)
    if tool is None or not tool.enabled:
        return ToolResult(f"Outil inconnu : {name}.", is_error=True)
    try:
        result = tool.run(context, tool.arguments.model_validate(arguments))
    except ValidationError as error:
        problems = (
            f"{'.'.join(map(str, problem['loc']))} : {problem['msg']}" for problem in error.errors()
        )
        return ToolResult(f"Paramètres invalides. {' ; '.join(problems)}", is_error=True)
    except (ToolError, EquityError) as error:
        return ToolResult(str(error), is_error=True)
    return ToolResult(json.dumps(_rounded(to_jsonable_python(result)), ensure_ascii=False))


def _rounded(value: Any) -> Any:
    """Arrondit à deux décimales : au-delà, les chiffres n'apportent rien au modèle."""
    if isinstance(value, float):
        return round(value, 2)
    if isinstance(value, dict):
        return {key: _rounded(item) for key, item in value.items()}
    return [_rounded(item) for item in value] if isinstance(value, list) else value
