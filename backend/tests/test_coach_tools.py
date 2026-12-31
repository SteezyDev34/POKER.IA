import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.coach.tools import TOOLS, ToolContext, run_tool, tool_definitions
from app.db.models import Hand, PlaySession
from app.stats.counts import store_stats
from tests.played_hands import Table

START = datetime(2026, 1, 10, 20, tzinfo=UTC)
FLOP_HAND = (
    "Cat sb 0.5, Bob bb 1, Ann raise 3, Cat fold, Bob call 2",
    "Bob check, Ann bet 4, Bob call 4",
)


@pytest.fixture
def hands(db: Session) -> list[Hand]:
    """Une session de 35 mains, une par minute. Ann y joue la même main à chaque fois."""
    session = PlaySession(
        site="winamax",
        table_name="Test",
        date_debut=START,
        date_fin=START + timedelta(minutes=34),
        stakes="0.01/0.02 EUR",
    )
    db.add(session)
    table = Table(db, hero="Bob")
    played = [
        table.play(*FLOP_HAND, session=session, date=START + timedelta(minutes=minute))
        for minute in range(35)
    ]
    store_stats(db)
    return played


def ann(hand: Hand) -> int:
    return hand.players[2].player_id


def call(db: Session, name: str, reviewed: int | None = None, **arguments: Any) -> Any:
    result = run_tool(ToolContext(db, reviewed), name, arguments)
    assert not result.is_error, result.content
    return json.loads(result.content)


def error(db: Session, name: str, reviewed: int | None = None, **arguments: Any) -> str:
    result = run_tool(ToolContext(db, reviewed), name, arguments)
    assert result.is_error, result.content
    return result.content


def test_definitions_follow_the_strict_schema_rules() -> None:
    definitions = tool_definitions()
    assert [tool["name"] for tool in definitions] == [
        "get_hand",
        "calc_equity",
        "pot_odds",
        "get_range",
        "get_player_profile",
        "get_average_opponent",
        "get_session_profile",
        "get_session_hands",
    ]

    def check(schema: Any) -> None:
        if isinstance(schema, list):
            for item in schema:
                check(item)
        elif isinstance(schema, dict):
            # Limites refusées par l'API en mode strict.
            refused = {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "title"}
            assert not refused & schema.keys()
            if schema.get("type") == "object":
                assert schema["additionalProperties"] is False
                assert schema["required"] == list(schema["properties"])
                assert all("description" in value for value in schema["properties"].values())
            for value in schema.values():
                check(value)

    for tool in definitions:
        assert tool["description"]
        check(tool["input_schema"])


def test_get_hand(db: Session, hands: list[Hand]) -> None:
    hand = call(db, "get_hand", hand_id=hands[0].id)
    assert (hand["id"], len(hand["players"]), hand["board"]) == (hands[0].id, 3, "As 9c 4h")
    assert "raw_text" not in hand
    decisions = [
        (action["type"], action["pot_before_bb"], action["to_call_bb"])
        for action in hand["actions"]
    ]
    assert decisions == [
        ("small_blind", 0, None),
        ("big_blind", 0.5, None),
        ("raise", 1.5, 1),
        ("fold", 4.5, 2.5),
        ("call", 4.5, 2),
        ("check", 6.5, 0),
        ("bet", 6.5, 0),
        ("call", 10.5, 4),
    ]

    assert error(db, "get_hand", hand_id=999_999_999) == "Main 999999999 introuvable."
    assert "hand_id" in error(db, "get_hand", hand_id=2**63)
    assert "hand_id" in error(db, "get_hand", hand_id="la dernière")
    assert "hand_id" in error(db, "get_hand")
    assert "extra" in error(db, "get_hand", hand_id=1, extra=True)


def test_short_stack_only_pays_and_wins_what_it_can(db: Session) -> None:
    hand = Table(db).play(
        "Cat sb 0.5, Bob bb 1, Ann raise 50, Cat fold, Bob call 9", stacks={"Bob": 10}
    )
    action = call(db, "get_hand", hand_id=hand.id)["actions"][-1]
    # Bob paie 9 bb pour gagner 10 bb d'Ann, 0,5 de Cat et son propre bb, et non 51,5 bb.
    assert (action["pot_before_bb"], action["to_call_bb"]) == (11.5, 9)


def test_calc_equity(db: Session) -> None:
    result = call(db, "calc_equity", hero="Ah Kd", villain_range="QQ", board="As 9c 4h 2d Jc")
    assert (result["equity"], result["method"], result["villain_combos"]) == (100, "exact", 6)

    assert "Carte illisible" in error(db, "calc_equity", hero="Ah Xx", villain_range="QQ", board="")
    assert "Range illisible" in error(
        db, "calc_equity", hero="Ah Kd", villain_range="n'importe", board=""
    )
    assert "board" in error(db, "calc_equity", hero="Ah Kd", villain_range="QQ")


def test_pot_odds(db: Session) -> None:
    assert call(db, "pot_odds", pot=15, to_call=5) == {"ratio": 3, "required_equity": 25}

    assert "trop petit" in error(db, "pot_odds", pot=2, to_call=5)
    assert "to_call" in error(db, "pot_odds", pot=15, to_call=0)


def test_get_range_never_invents(db: Session) -> None:
    arguments = {"format": "cash", "position": "BTN", "action": "open"}
    assert "Aucune range pour cette situation" in error(db, "get_range", **arguments)
    assert "position" in error(db, "get_range", **arguments | {"position": "bouton"})


def test_get_player_profile(db: Session, hands: list[Hand]) -> None:
    profile = call(db, "get_player_profile", player_id=ann(hands[0]))
    assert (profile["pseudo"], profile["hands"]) == ("Ann", 35)
    assert profile["stats"]["vpip"]["raw"] == 100

    assert "Aucune main du joueur" in error(db, "get_player_profile", player_id=999_999_999)
    assert "player_id" in error(db, "get_player_profile", player_id=0)


def test_get_average_opponent(db: Session, hands: list[Hand]) -> None:
    average = call(db, "get_average_opponent")
    assert (average["hands"], average["players"]) == (35, 2)
    vpip = next(stat for stat in average["stats"] if stat["stat"] == "vpip")
    assert (vpip["made"], vpip["chances"], vpip["level"]) == (35, 70, "too_few")

    # Pendant l'analyse d'une main, seules les précédentes comptent.
    assert call(db, "get_average_opponent", hands[10].id)["hands"] == 10
    assert "Aucune main connue" in error(db, "get_average_opponent", hands[0].id)


def test_get_session_profile(db: Session, hands: list[Hand]) -> None:
    arguments = {"player_id": ann(hands[0]), "session_id": hands[0].session_id}
    profile = call(db, "get_session_profile", **arguments, before_hand_id=None)
    assert (profile["session_hands"], profile["usual"], profile["gaps"]) == (35, None, [])

    before = call(db, "get_session_profile", **arguments, before_hand_id=hands[5].id)
    assert before["session_hands"] == 5

    first = error(db, "get_session_profile", **arguments, before_hand_id=hands[0].id)
    assert first.endswith(f"avant la main {hands[0].id}.")
    unknown = arguments | {"session_id": 999_999_999, "before_hand_id": None}
    assert "Aucune main" in error(db, "get_session_profile", **unknown)
    assert "introuvable" in error(
        db, "get_session_profile", **arguments, before_hand_id=999_999_999
    )
    assert "before_hand_id" in error(db, "get_session_profile", **arguments)


def test_get_session_hands(db: Session, hands: list[Hand]) -> None:
    arguments = {"player_id": ann(hands[0]), "session_id": hands[0].session_id}
    result = call(db, "get_session_hands", **arguments, before_hand_id=None, limit=30)
    assert (result["total_hands"], result["shown_hands"]) == (35, 30)
    assert [hand["hand_id"] for hand in result["hands"]] == [hand.id for hand in hands[:4:-1]]

    latest = result["hands"][0]
    assert (latest["players"], latest["cards"], latest["invested_bb"]) == (3, None, 7)
    assert [move["type"] for move in latest["decisions"]] == ["raise", "bet"]
    assert "pseudo" not in latest["decisions"][0]

    before = call(db, "get_session_hands", **arguments, before_hand_id=hands[2].id, limit=30)
    assert [hand["hand_id"] for hand in before["hands"]] == [hands[1].id, hands[0].id]

    assert "limit" in error(db, "get_session_hands", **arguments, before_hand_id=None, limit=31)
    unknown = arguments | {"player_id": 999_999_999}
    assert "Aucune main" in error(db, "get_session_hands", **unknown, before_hand_id=None, limit=30)


def test_nothing_after_the_reviewed_hand_is_shown(db: Session, hands: list[Hand]) -> None:
    reviewed, later = hands[10].id, hands[20].id
    player = ann(hands[0])
    session = {"player_id": player, "session_id": hands[0].session_id}

    assert call(db, "get_hand", reviewed, hand_id=reviewed)["id"] == reviewed
    assert "après la main analysée" in error(db, "get_hand", reviewed, hand_id=later)
    assert call(db, "get_player_profile", reviewed, player_id=player)["hands"] == 10

    # Même si le modèle oublie la limite ou en demande une plus tardive.
    for before in (None, later):
        limits = {**session, "before_hand_id": before}
        assert call(db, "get_session_profile", reviewed, **limits)["session_hands"] == 10
        shown = call(db, "get_session_hands", reviewed, **limits, limit=30)
        assert shown["hands"][0]["hand_id"] == hands[9].id
    limits = {**session, "before_hand_id": hands[3].id}
    assert call(db, "get_session_profile", reviewed, **limits)["session_hands"] == 3


def test_disabled_and_unknown_tools(db: Session) -> None:
    assert not TOOLS["search_knowledge"].enabled
    assert "Outil inconnu" in error(db, "search_knowledge", query="c-bet")
    assert "Outil inconnu" in error(db, "delete_hands")

    # Son format est déjà fixé, pour la recherche dans les formations.
    schema = TOOLS["search_knowledge"].arguments
    empty = {"street": None, "position": None, "concept": None, "source": None}
    assert schema.model_validate({"query": "c-bet", "filters": empty | {"street": "flop"}})
