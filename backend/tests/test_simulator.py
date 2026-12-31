import json
import random
from datetime import UTC, datetime
from decimal import Decimal
from itertools import pairwise
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.coach.advice import SIMULATION_PROMPT
from app.coach.discussion import euros_to_bb
from app.db.models import CoachRun, HandStats, Player, RunKind, RunStatus, Simulation
from app.parsers.model import ActionType, Street
from app.simulator.engine import IllegalAction, Move, Seat, Table, settle
from tests.fake_claude import text, tool
from tests.test_coach import RANGE, add_hand, answer
from tests.winamax_hands import (
    BOTH_BLINDS,
    NEWCOMER,
    NEWCOMER_SEATS,
    SHOWDOWN,
    SIDE_POT,
    SIDE_POT_SEATS,
    SPLIT_POT,
    TWO_SIDE_POTS,
    TWO_SIDE_POTS_SEATS,
    UNCALLED_ALL_IN,
    WALK,
    make_hand,
)

FOLD, CHECK, CALL = ActionType.FOLD, ActionType.CHECK, ActionType.CALL
BET, RAISE = ActionType.BET, ActionType.RAISE


# Moteur


def table(*stacks: float) -> Table:
    """Sièges 1 à n, bouton au dernier : le 1 paie la petite blinde et le 2 la grosse."""
    seats = [Seat(n, n, Decimal(str(stack))) for n, stack in enumerate(stacks, start=1)]
    made = Table(seats, len(stacks))
    small, big = (2, 1) if len(stacks) == 2 else (1, 2)
    posts = [(small, ActionType.SMALL_BLIND, "0.5"), (big, ActionType.BIG_BLIND, "1")]
    made.post(
        Move(
            street=Street.PREFLOP,
            player_id=player,
            type=kind,
            amount=min(Decimal(amount), made.left[player]),
            total=min(Decimal(amount), made.left[player]),
        )
        for player, kind, amount in posts
    )
    return made


def run(made: Table, *moves: Any) -> None:
    """`(joueur, action, total)` : vérifie aussi que c'est bien à ce joueur."""
    for player, kind, *total in moves:
        assert made.to_act == player
        made.play(kind, Decimal(str(total[0])) if total else None)


def test_order_and_big_blind_option() -> None:
    made = table(100, 100, 100)
    run(made, (3, CALL), (1, CALL))
    assert made.choices().can_check and made.choices().aggression is RAISE
    run(made, (2, CHECK))
    assert (made.street, made.to_act, made.pot) == (Street.FLOP, 1, 3)
    assert made.choices().aggression is BET
    run(made, (1, CHECK), (2, BET, 2), (3, FOLD), (1, CALL))
    assert (made.street, made.to_act, made.pot) == (Street.TURN, 1, 7)


def test_heads_up_button_speaks_first_preflop_only() -> None:
    made = table(100, 100)
    run(made, (2, CALL), (1, CHECK))
    assert (made.street, made.to_act) == (Street.FLOP, 1)


def test_minimum_raise_follows_the_last_one() -> None:
    made = table(100, 100, 100)
    assert made.choices().min_total == 2
    run(made, (3, RAISE, 3))
    assert (made.choices().min_total, made.choices().max_total) == (5, 100)
    with pytest.raises(IllegalAction, match="entre 5 et 100"):
        made.play(RAISE, Decimal(4))
    run(made, (1, RAISE, 9))
    assert made.choices().min_total == 15


def test_short_all_in_does_not_reopen_the_betting() -> None:
    made = table(100, 12, 100)
    run(made, (3, RAISE, 8), (1, CALL), (2, RAISE, 12))
    # Relance de 4 seulement, alors que la précédente était de 7.
    assert made.to_act == 3
    assert made.choices().aggression is None and made.choices().to_call == 4
    run(made, (3, CALL), (1, CALL))
    assert (made.street, made.to_act) == (Street.FLOP, 1)


def test_illegal_actions_are_refused() -> None:
    made = table(100, 100, 100)
    for kind in (CHECK, BET, ActionType.BIG_BLIND):
        with pytest.raises(IllegalAction):
            made.play(kind, Decimal(10))
    with pytest.raises(IllegalAction, match="montant"):
        made.play(RAISE)
    run(made, (3, CALL), (1, CALL))
    for kind in (CALL, FOLD):
        with pytest.raises(IllegalAction):
            made.play(kind)


def test_all_in_runs_out_the_board() -> None:
    made = table(40, 100, 100)
    run(made, (3, FOLD), (1, RAISE, 40), (2, CALL))
    assert made.finished and made.showdown and made.street is Street.RIVER


def test_side_pots_and_uncalled_bet() -> None:
    made = table(20, 50, 100)
    run(made, (3, RAISE, 100), (1, CALL), (2, CALL))
    assert made.showdown
    # Le plus petit tapis gagne le pot principal, le suivant le pot annexe.
    assert settle(made, {1: 9, 2: 5, 3: 1}) == {1: 40, 2: 10, 3: -50}
    assert settle(made, {1: 5, 2: 5, 3: 5}) == {1: 0, 2: 0, 3: 0}


def test_everybody_folds() -> None:
    made = table(100, 100, 100)
    run(made, (3, RAISE, 3), (1, FOLD), (2, FOLD))
    assert made.finished and not made.showdown
    assert settle(made, {}) == {1: Decimal("-0.5"), 2: -1, 3: Decimal("1.5")}


def test_random_hands_always_end_and_balance() -> None:
    draw = random.Random(7)
    for _ in range(500):
        made = table(*(draw.choice([0.3, 1, 5, 20, 100]) for _ in range(draw.randint(2, 6))))
        for _ in range(200):
            if made.finished:
                break
            choices = made.choices()
            assert made.to_act not in made.folded and made.left[made.to_act] > 0
            kinds = [CHECK] if choices.can_check else [FOLD, CALL, CALL]
            if choices.aggression:
                kinds.append(choices.aggression)
            kind = draw.choice(kinds)
            made.play(kind, draw.choice([choices.min_total, choices.max_total]))
        assert made.finished
        results = settle(made, {player: draw.randint(1, 3) for player in made.order})
        assert sum(results.values()) == 0


# Depuis une vraie main


def simulate(api: TestClient, hand_id: int, mode: str = "replay", actions: int = 0) -> Any:
    response = api.post(f"/hands/{hand_id}/simulations", json={"mode": mode, "actions": actions})
    assert response.status_code == 200, response.text
    return response.json()


def act(api: TestClient, state: Any, kind: str, total: float | None = None) -> Any:
    body = {"step": len(state["actions"]), "type": kind, "total_bb": total}
    response = api.post(f"/simulations/{state['id']}/actions", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def hero(state: Any) -> Any:
    return next(player for player in state["players"] if player["is_hero"])


HANDS = [
    make_hand(SHOWDOWN),
    make_hand(WALK),
    make_hand(NEWCOMER, seats=NEWCOMER_SEATS, button=1),
    make_hand(UNCALLED_ALL_IN),
    make_hand(SIDE_POT, seats=SIDE_POT_SEATS, button=3),
    make_hand(SPLIT_POT),
    make_hand(TWO_SIDE_POTS, seats=TWO_SIDE_POTS_SEATS, button=4),
    make_hand(BOTH_BLINDS),
]


@pytest.mark.parametrize("content", HANDS)
def test_every_moment_of_a_hand_can_be_resumed(api: TestClient, db: Session, content: str) -> None:
    hand_id = add_hand(api, db, content)
    actions = api.get(f"/hands/{hand_id}").json()["actions"]
    forced = sum(action["to_call_bb"] is None for action in actions)
    for played in range(forced, len(actions)):
        state = simulate(api, hand_id, actions=played)
        assert state["turn"]["player_id"] == actions[played]["player_id"]
        assert state["street"] == actions[played]["street"]
        assert state["turn"]["to_call_bb"] == actions[played]["to_call_bb"]
        assert state["actions"] == actions[:played]
    over = api.post(
        f"/hands/{hand_id}/simulations", json={"mode": "replay", "actions": len(actions)}
    )
    assert over.status_code == 409 and "déjà fini" in over.json()["detail"]
    assert simulate(api, hand_id, "deal")["turn"] is not None


def test_replayed_hand_keeps_its_cards_and_hides_the_rest(api: TestClient, db: Session) -> None:
    hand_id = add_hand(api, db, make_hand(SHOWDOWN))
    state = simulate(api, hand_id)
    assert hero(state)["cards"] == "Ah Kd" and state["board"] == ""
    assert [player["cards"] for player in state["players"] if not player["is_hero"]] == [None] * 5
    assert [size["label"] for size in state["turn"]["sizes"]] == ["×2,5", "×3", "×4", "Tapis"]

    # De quoi afficher des euros : chaque montant proposé tombe sur un centime entier.
    big_blind = state["big_blind"]
    assert big_blind > 0 and state["currency"] == "EUR"
    for size in state["turn"]["sizes"]:
        cents = size["total_bb"] * big_blind * 100
        assert cents == pytest.approx(round(cents), abs=0.01)

    state = act(api, state, "raise", 2.5)
    for _ in range(3):
        state = act(api, state, "fold")
    state = act(api, state, "call")
    state = act(api, state, "fold")
    # Pot de 2,5 + 2,5 + la grosse blinde couchée.
    assert (state["street"], state["board"], state["pot_bb"]) == ("flop", "As 9c 4h", 6)
    for _ in range(6):
        state = act(api, state, "check")
    assert state["finished"] and state["showdown"] and state["turn"] is None
    assert state["board"] == "As 9c 4h 2d Jc"
    alice = state["players"][0]
    assert (alice["cards"], alice["real_cards"]) == ("Qs Qh", True)
    assert (hero(state)["result_bb"], alice["result_bb"]) == (3.5, -2.5)
    # Les joueurs couchés ne montrent rien.
    assert sum(player["cards"] is not None for player in state["players"]) == 2


def test_new_deals_move_the_button(api: TestClient, db: Session) -> None:
    hand_id = add_hand(api, db, make_hand(SHOWDOWN))
    first = simulate(api, hand_id, "deal")
    assert {p["pseudo"]: p["position"] for p in first["players"]}["Hero"] == "UTG"
    second = api.post(f"/simulations/{first['id']}/next", json={}).json()
    assert (first["button_seat"], second["button_seat"]) == (6, 1)
    assert hero(second)["position"] == "BB"
    assert second["pot_bb"] == 1.5 and len(second["actions"]) == 2

    for simulation in db.scalars(select(Simulation)):
        cards = simulation.board.split()
        for player in simulation.players:
            cards += player["cards"].split()
        assert len(cards) == len(set(cards)) == 17


def test_hero_chooses_the_starting_cards(api: TestClient, db: Session) -> None:
    hand_id = add_hand(api, db, make_hand(SHOWDOWN))
    url = f"/hands/{hand_id}/simulations"
    first = api.post(url, json={"mode": "deal", "cards": "7s 7d"}).json()
    assert (hero(first)["cards"], hero(first)["real_cards"]) == ("7s 7d", False)
    body = {"cards": "As Ks", "button_seat": 3}
    second = api.post(f"/simulations/{first['id']}/next", json=body).json()
    assert hero(second)["cards"] == "As Ks"
    # Le héros, au siège 3, a pris le bouton ; les blindes suivent.
    assert (first["button_seat"], second["button_seat"]) == (6, 3)
    positions = {player["seat"]: player["position"] for player in second["players"]}
    assert (positions[3], positions[4], positions[5]) == ("BTN", "SB", "BB")
    blinds = [(a["pseudo"], a["type"]) for a in second["actions"]]
    assert blinds == [("Dan-_X", "small_blind"), ("Eve", "big_blind")]
    third = api.post(url, json={"mode": "deal", "button_seat": 1}).json()
    assert third["button_seat"] == 1 and hero(third)["position"] == "BB"
    assert api.post(url, json={"mode": "deal", "button_seat": 9}).status_code == 409

    for simulation in db.scalars(select(Simulation)):
        cards = simulation.board.split()
        for player in simulation.players:
            cards += player["cards"].split()
        assert len(set(cards)) == 17

    for wrong in ("As As", "As Ks Qs", "Zz Ks", ""):
        assert api.post(url, json={"mode": "deal", "cards": wrong}).status_code == 409
    assert api.post(url, json={"mode": "replay", "cards": "As Ks"}).status_code == 409


def test_board_is_chosen_before_the_deal(api: TestClient, db: Session, coach: Any) -> None:
    hand_id = add_hand(api, db, make_hand(SHOWDOWN))
    url = f"/hands/{hand_id}/simulations"
    body = {"mode": "deal", "cards": "As", "board": ["Ks", "9c", "4h", None, "2d"]}
    state = api.post(url, json=body).json()
    assert hero(state)["cards"].startswith("As ") and state["board"] == ""
    saved = db.scalars(select(Simulation)).one()
    cards = saved.board.split()
    assert cards[:3] == ["Ks", "9c", "4h"] and cards[4] == "2d"
    for player in saved.players:
        cards += player["cards"].split()
    assert len(set(cards)) == 17

    # Le coach ne voit que les streets déjà distribuées.
    fake = coach(answer(proposal(None)))
    while not state["turn"]["is_hero"]:
        state = act(api, state, "call")
    api.post(f"/simulations/{state['id']}/coach", json={})
    sent = fake.requests[0]["messages"][0]["content"]
    assert "As " in sent
    assert not any(card in sent for card in ("Ks", "9c", "4h", "2d"))

    while state["street"] != "turn":
        state = act(api, state, "check" if state["turn"]["can_check"] else "call")
    assert state["board"].split()[:3] == ["Ks", "9c", "4h"] and "2d" not in state["board"]

    following = f"/simulations/{state['id']}/next"
    assert api.post(following, json={"board": [None, None, None, "Qh"]}).status_code == 200
    boards = db.scalars(select(Simulation.board).order_by(Simulation.id)).all()
    assert boards[-1].split()[3] == "Qh"
    for wrong in (["Ks", "Ks"], ["As"], ["Ks 9c"], [""], ["Zz"]):
        refused = api.post(url, json={"mode": "deal", "cards": "As", "board": wrong})
        assert refused.status_code == 409, wrong
    assert api.post(url, json={"mode": "replay", "board": ["Ks"]}).status_code == 409


def prepare(api: TestClient, hand_id: int, *boards: Any, **changes: Any) -> Any:
    body = {
        "name": "Top paire au flop",
        "button_seat": 6,
        "cards": "As Kd",
        "boards": [{"label": label, "cards": cards} for label, cards in boards],
    } | changes
    return api.post(f"/hands/{hand_id}/exercises", json=body)


def call_down(api: TestClient, state: Any, until: str | None = None) -> Any:
    """Tout le monde paie ou checke, jusqu'à une street ou jusqu'à ce qu'il faille s'arrêter."""
    while state["turn"] and state["street"] != until:
        state = act(api, state, "check" if state["turn"]["can_check"] else "call")
    return state


DRY, WET = ("Sec", ["Ks", "7c", "2h"]), ("Tirages", ["Ks", "Qh", "Jh", "Th", "2h"])


def test_exercise_reveals_its_board_street_by_street(
    api: TestClient, db: Session, coach: Any
) -> None:
    hand_id = add_hand(api, db, make_hand(SHOWDOWN))
    exercise = prepare(api, hand_id, DRY, WET).json()
    assert (exercise["name"], exercise["boards"]) == ("Top paire au flop", 2)
    listed = api.get("/exercises")
    assert listed.json() == [exercise]
    assert "Ks" not in listed.text and "As" not in listed.text and "Sec" not in listed.text

    launch = f"/exercises/{exercise['id']}/simulations"
    for _ in range(5):
        saved = api.post(launch).json()
        row = db.get_one(Simulation, saved["id"])
        held = {card for player in row.players for card in player["cards"].split()}
        assert len(held) == 12
        for board, (_, wanted) in zip(row.boards, (DRY, WET), strict=True):
            cards = board["cards"].split()
            assert cards[: len(wanted)] == wanted and len(set(cards)) == 5
            assert not held & set(cards)

    state = api.post(launch).json()
    assert (state["title"], state["boards"]) == ("Top paire au flop", ["Sec", "Tirages"])
    assert hero(state)["cards"] == "As Kd" and "Ks" not in json.dumps(state)
    # Les noms des boards et de l'exercice ne partent pas au coach : ils dévoilent la suite.
    while not state["turn"]["is_hero"]:
        state = act(api, state, "call")
    fake = coach(answer(proposal(None)))
    api.post(f"/simulations/{state['id']}/coach", json={})
    sent = fake.requests[0]["messages"][0]["content"]
    assert not any(word in sent for word in ("Sec", "Tirages", "Top paire", "Ks"))

    # Le flop arrive : rien ne se joue avant d'avoir choisi.
    state = call_down(api, state)
    assert state["needs_board"] and not state["finished"] and state["board"] == ""
    url = f"/simulations/{state['id']}"
    step = {"step": len(state["actions"]), "type": "check"}
    assert api.post(f"{url}/actions", json=step).status_code == 409
    assert api.post(f"{url}/board", json={"index": 2}).status_code == 409
    chosen = api.post(f"{url}/board", json={"index": 1}).json()
    assert (chosen["id"], chosen["board"], chosen["board_index"]) == (state["id"], "Ks Qh Jh", 1)
    assert "Th" not in json.dumps(chosen)
    done = call_down(api, chosen)
    assert done["finished"] and done["board"] == "Ks Qh Jh Th 2h"

    # Avec un autre board : mêmes cartes, mêmes actions préflop, et la première partie reste.
    again = api.post(f"{url}/board", json={"index": 0}).json()
    assert again["id"] != done["id"] and again["board"] == "Ks 7c 2h"
    assert again["actions"] == state["actions"] and hero(again)["cards"] == "As Kd"
    before, after = (db.get_one(Simulation, item["id"]) for item in (done, again))
    assert before.players == after.players
    assert api.get(url).json() == done
    drawn = api.post(f"{url}/board", json={}).json()
    assert drawn["board"] and drawn["street"] == "flop"

    # Supprimer l'exercice garde ce qui a été joué.
    assert api.delete(f"/exercises/{exercise['id']}").status_code == 204
    assert api.post(launch).status_code == 404 and api.get("/exercises").json() == []
    assert api.get(url).json()["title"] == "Top paire au flop"


def test_all_in_before_the_flop_waits_for_the_board(api: TestClient, db: Session) -> None:
    hand_id = add_hand(api, db, make_hand(SHOWDOWN))
    exercise = prepare(api, hand_id, DRY, WET).json()
    state = api.post(f"/exercises/{exercise['id']}/simulations").json()
    state = act(api, state, "raise", state["turn"]["max_total_bb"])
    while state["turn"]:
        state = act(api, state, "call" if len(state["actions"]) == 3 else "fold")
    assert state["needs_board"] and not state["finished"] and not state["showdown"]
    assert sum(player["cards"] is not None for player in state["players"]) == 1
    listed = api.get("/simulations").json()[0]
    assert (listed["finished"], listed["title"]) == (False, "Top paire au flop")
    state = api.post(f"/simulations/{state['id']}/board", json={"index": 0}).json()
    assert state["showdown"] and len(state["board"].split()) == 5


def test_exercise_with_one_board_and_refusals(api: TestClient, db: Session) -> None:
    hand_id = add_hand(api, db, make_hand(SHOWDOWN))
    exercise = prepare(api, hand_id, DRY, cards=None).json()
    state = api.post(f"/exercises/{exercise['id']}/simulations").json()
    board = f"/simulations/{state['id']}/board"
    assert api.post(board, json={}).status_code == 409
    state = call_down(api, state, until="flop")
    assert state["board"] == "Ks 7c 2h" and not state["needs_board"]

    for wrong in (
        prepare(api, hand_id),
        prepare(api, hand_id, DRY, DRY),
        prepare(api, hand_id, ("Doublon", ["As"])),
        prepare(api, hand_id, DRY, button_seat=9),
        prepare(api, hand_id, *((f"Board {n}", []) for n in range(7))),
    ):
        assert wrong.status_code == 409, wrong.text
    assert prepare(api, hand_id, DRY, name=" ").status_code == 422
    assert prepare(api, 999_999, DRY).status_code == 404
    real = simulate(api, hand_id, actions=8)
    assert api.post(f"/simulations/{real['id']}/board", json={}).status_code == 409


def test_rewind_brings_back_the_same_cards(api: TestClient, db: Session) -> None:
    start = simulate(api, add_hand(api, db, make_hand(SHOWDOWN)), "deal")
    states = [start]
    while not states[-1]["finished"]:
        turn = states[-1]["turn"]
        states.append(act(api, states[-1], "check" if turn["can_check"] else "call"))
    for before, after in reversed(list(pairwise(states))):
        assert len(after["actions"]) == len(before["actions"]) + 1
        keep = {"keep": len(before["actions"])}
        assert api.post(f"/simulations/{start['id']}/rewind", json=keep).json() == before
    assert api.post(f"/simulations/{start['id']}/rewind", json={"keep": 0}).status_code == 409


def test_double_click_and_unknown_simulation(api: TestClient, db: Session) -> None:
    state = simulate(api, add_hand(api, db, make_hand(SHOWDOWN)))
    act(api, state, "fold")
    again = {"step": len(state["actions"]), "type": "fold"}
    assert api.post(f"/simulations/{state['id']}/actions", json=again).status_code == 409
    assert api.get("/simulations/999999").status_code == 404
    wrong = api.post("/hands/999999/simulations", json={"mode": "deal"})
    assert wrong.status_code == 404


def test_simulations_stay_out_of_the_stats(api: TestClient, db: Session) -> None:
    hand_id = add_hand(api, db, make_hand(SHOWDOWN))
    count = select(func.count()).select_from(HandStats)
    before = db.scalar(count), api.get("/hero/dashboard").json()
    state = act(api, simulate(api, hand_id, "deal"), "raise", 3)
    assert (db.scalar(count), api.get("/hero/dashboard").json()) == before
    assert api.get("/hands").json()["total"] == 1
    listed = api.get("/simulations").json()
    assert [(item["id"], item["finished"]) for item in listed] == [(state["id"], False)]


# Coach


def proposal(villain: int | None, **changes: Any) -> dict[str, Any]:
    return {
        "situation": "Alice a surrelancé.",
        "villain": villain
        and {"player_id": villain, "range": RANGE, "reasoning": "Surrelance serrée."},
        "options": [
            {"move": "call", "total_bb": None, "judgement": "conseillée", "reason": "Rentable."},
            {"move": "raise", "total_bb": 22, "judgement": "possible", "reason": "À 22 bb."},
            {"move": "fold", "total_bb": None, "judgement": "à éviter", "reason": "Trop fort."},
        ],
        "adjustment": "Aucun.",
        "plan": "Payer un as.",
        "source": "déduction",
        "reference": "Déduction.",
    } | changes


EQUITY = tool("calc_equity", hero="Ah Kd", villain_range=RANGE, board="")


@pytest.fixture
def spot(api: TestClient, db: Session) -> Any:
    """Le héros face à la surrelance d'Alice, comme dans la vraie main."""
    state = simulate(api, add_hand(api, db, make_hand(SHOWDOWN)), actions=8)
    assert state["turn"]["is_hero"] and state["turn"]["to_call_bb"] == 6
    return state


def test_coach_compares_the_options(
    api: TestClient,
    db: Session,
    coach: Any,
    spot: Any,
) -> None:
    alice = db.scalar(select(Player.id).where(Player.pseudo == "Alice"))
    fake = coach([tool("get_hand", hand_id=spot["hand_id"]), EQUITY], answer(proposal(alice)))
    url = f"/simulations/{spot['id']}/coach"
    assert api.get(url).json() == {
        "advices": [],
        "running": False,
        "exchanges": [],
        "pending_question": None,
    }
    response = api.post(url, json={})
    assert response.status_code == 200, response.text
    advice = response.json()
    assert advice["equity"] > 0 and advice["unverified_numbers"] == []
    assert advice["required_equity"] == spot["turn"]["required_equity"] == 31.58

    # Consignes du simulateur, et rien de la suite du vrai coup ni des cartes adverses.
    first, second = fake.requests
    assert SIMULATION_PROMPT in first["system"]
    sent = first["messages"][-1]["content"]
    # Le coach ne raisonne qu'en bb.
    assert "currency" not in sent and 'big_blind":' not in sent.replace(" ", "")
    assert "Ah Kd" in sent and "Qs" not in sent and "9c" not in sent
    refused = second["messages"][-1]["content"][0]
    assert refused["is_error"] and "vraie main" in refused["content"]
    assert db.scalars(select(CoachRun)).one().simulation_id == spot["id"]
    # La main d'origine n'est pas considérée comme analysée.
    assert api.get(f"/hands/{spot['hand_id']}/coach").json()["analysis"] is None

    # Le conseil suit la main, disparaît si le passé change, et revient avec lui.
    after = act(api, spot, "call")
    assert [item["step"] for item in api.get(url).json()["advices"]] == [8]
    api.post(f"/simulations/{spot['id']}/rewind", json={"keep": 8})
    assert len(api.get(url).json()["advices"]) == 1
    assert after["street"] == "flop"


def test_impossible_advice_is_corrected(
    api: TestClient,
    db: Session,
    coach: Any,
    spot: Any,
) -> None:
    alice = db.scalar(select(Player.id).where(Player.pseudo == "Alice"))
    wrong = proposal(None)
    wrong["options"] = [
        {"move": "check", "total_bb": None, "judgement": "conseillée", "reason": "Gratuit."},
        {"move": "raise", "total_bb": 10, "judgement": "conseillée", "reason": "Petite."},
    ]
    fake = coach(answer(wrong), [EQUITY], answer(proposal(alice)))
    assert api.post(f"/simulations/{spot['id']}/coach", json={}).status_code == 200
    asked = json.dumps(fake.requests[1]["messages"][-1], ensure_ascii=False)
    for problem in ("une seule", "check impossible", "entre 15.0 et 100.0", "obligatoire"):
        assert problem in asked


def test_coach_only_speaks_on_the_hero_turn(
    api: TestClient,
    coach: Any,
    spot: Any,
) -> None:
    fake = coach()
    state = act(api, spot, "raise", 22)
    refused = api.post(f"/simulations/{state['id']}/coach", json={})
    assert refused.status_code == 409 and "pas ton tour" in refused.json()["detail"]
    assert api.post("/simulations/999999/coach", json={}).status_code == 404
    assert fake.requests == []


def test_questions_about_the_advice(api: TestClient, db: Session, coach: Any, spot: Any) -> None:
    alice = db.scalar(select(Player.id).where(Player.pseudo == "Alice"))
    url = f"/simulations/{spot['id']}/coach"
    fake = coach(
        [EQUITY],
        answer(proposal(alice)),
        [tool("get_hand", hand_id=spot["hand_id"])],
        [text("Relancer à 22 bb isole Alice.")],
        [text("Oui, et 77 bb serait trop.")],
    )
    # Sans conseil, il n'y a rien à préciser.
    early = api.post(f"{url}/questions", json={"question": "Pourquoi ?"})
    assert early.status_code == 409 and "possibilités" in early.json()["detail"]
    assert api.post(url, json={}).status_code == 200

    def ask(question: str) -> Any:
        response = api.post(f"{url}/questions", json={"question": question})
        assert response.status_code == 200, response.text
        return response.json()

    assert ask("Pourquoi relancer à 0,44 € ?")["unverified_numbers"] == []
    refused = fake.requests[-1]["messages"][-1]["content"][0]
    assert refused["is_error"] and "vraie main" in refused["content"]
    assert ask("Et plus cher ?")["unverified_numbers"] == ["77"]

    # Le coach reçoit le coup, son conseil et l'échange précédent, sans la suite ni les euros.
    [asked] = fake.requests[-1]["messages"]
    assert SIMULATION_PROMPT in fake.requests[-1]["system"]
    for expected in ("Ah Kd", "Alice a surrelancé.", "à 22 bb ?", "isole Alice"):
        assert expected in asked["content"]
    for hidden in ("Qs", "9c", "€", "currency", "result_bb"):
        assert hidden not in asked["content"]

    # L'échange suit le conseil et reste hors de la revue de la vraie main.
    questions = ["Pourquoi relancer à 0,44 € ?", "Et plus cher ?"]
    act(api, spot, "call")
    shown = api.get(url).json()["exchanges"]
    assert [(item["step"], item["question"]) for item in shown] == [(8, q) for q in questions]
    assert api.post(f"{url}/questions", json={"question": "?"}).status_code == 409
    assert api.get(f"/hands/{spot['hand_id']}/coach").json()["exchanges"] == []
    api.post(f"/simulations/{spot['id']}/rewind", json={"keep": 8})
    assert len(api.get(url).json()["exchanges"]) == 2


def test_a_pending_question_blocks_another(
    api: TestClient, db: Session, coach: Any, spot: Any
) -> None:
    alice = db.scalar(select(Player.id).where(Player.pseudo == "Alice"))
    coach([EQUITY], answer(proposal(alice)))
    url = f"/simulations/{spot['id']}/coach"
    assert api.post(url, json={}).status_code == 200
    advice = db.scalars(select(CoachRun)).one()
    assert advice.result is not None
    db.add(
        CoachRun(
            kind=RunKind.QUESTION,
            hand_id=spot["hand_id"],
            simulation_id=spot["id"],
            question="Et la river ?",
            model="essai",
            prompt_version="1",
            status=RunStatus.RUNNING,
            started_at=datetime.now(UTC),
            result={"line": advice.result["line"]},
        )
    )
    db.commit()
    state = api.get(url).json()
    assert (state["running"], state["pending_question"]) == (False, "Et la river ?")
    assert api.get(f"/hands/{spot['hand_id']}/coach").json()["pending_question"] is None
    assert api.post(f"{url}/questions", json={"question": "?"}).status_code == 409
    act(api, spot, "call")
    assert api.get(url).json()["pending_question"] is None


def test_euros_in_a_question_become_big_blinds() -> None:
    assert euros_to_bb("0,15 € ou 10 centimes dans 1.5€, 9 %", 0.02) == (
        "7,5 bb ou 5 bb dans 75 bb, 9 %"
    )
