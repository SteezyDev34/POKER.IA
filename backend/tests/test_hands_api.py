from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.stats.counts import HandFilter, store_stats
from tests.played_hands import Table
from tests.winamax_hands import SHOWDOWN, WALK, make_hand


def upload(api: TestClient, *texts: str) -> dict:
    files = [("files", (f"{rank}.txt", text)) for rank, text in enumerate(texts)]
    response = api.post("/imports", files=files)
    assert response.status_code == 200
    return response.json()


@pytest.fixture
def imported(api: TestClient) -> TestClient:
    """Trois mains : le héros se couche UTG, gagne UTG, puis gagne en BB à une autre table."""
    big_blind = make_hand(WALK, table="Table Test 2", table_id=2002, date="2026/01/12 20:00:00")
    big_blind = big_blind.replace("Dealt to Hero", "Dealt to Bob.42")
    upload(
        api,
        make_hand(WALK) + make_hand(SHOWDOWN, rank=2, date="2026/01/10 20:01:00"),
        big_blind,
    )
    return api


def test_upload_reports_each_file(api: TestClient) -> None:
    bad = make_hand(WALK, rank=2).replace("Eve folds", "Eve sings")
    report = upload(api, make_hand(WALK) + bad, make_hand(WALK), "Bonjour")

    assert (report["files"], report["added"], report["duplicates"]) == (3, 1, 1)
    assert report["failed"] == [
        {
            "file": "0.txt",
            "hand_number": "1001-2-1700000000",
            "reason": "ligne inconnue : Eve sings",
        }
    ]
    assert report["unreadable_files"] == [{"file": "2.txt", "reason": "format non reconnu"}]


def test_list_is_paginated_newest_first(imported: TestClient) -> None:
    first = imported.get("/hands", params={"page_size": 2}).json()
    second = imported.get("/hands", params={"page_size": 2, "page": 2}).json()

    assert (first["total"], len(first["hands"]), len(second["hands"])) == (3, 2, 1)
    dates = [hand["date"] for hand in first["hands"] + second["hands"]]
    assert dates == sorted(dates, reverse=True)
    assert imported.get("/hands", params={"page_size": 0}).status_code == 422


@pytest.mark.parametrize(
    ("params", "count"),
    [
        ({"position": "utg"}, 2),
        ({"position": "BB"}, 1),
        ({"result": "won"}, 2),
        ({"result": "even"}, 1),
        ({"result": "lost"}, 0),
        ({"position": "UTG", "result": "won"}, 1),
        ({"first_day": "2026-01-12"}, 1),
        ({"last_day": "2026-01-11"}, 2),
        ({"first_day": "2026-01-10", "last_day": "2026-01-12"}, 3),
    ],
)
def test_filters(imported: TestClient, params: dict[str, str], count: int) -> None:
    page = imported.get("/hands", params=params).json()
    assert (page["total"], len(page["hands"])) == (count, count)


def test_session_filter(imported: TestClient) -> None:
    session_id = imported.get("/hands").json()["hands"][-1]["session_id"]
    page = imported.get("/hands", params={"session_id": session_id}).json()
    assert page["total"] == 2


def test_complete_hand(imported: TestClient) -> None:
    summary = imported.get("/hands", params={"position": "UTG", "result": "won"}).json()["hands"][0]
    assert (summary["cards"], summary["pot_bb"], summary["result_bb"]) == ("Ah Kd", 75, 36)

    hand = imported.get(f"/hands/{summary['id']}").json()
    assert hand["board"] == "As 9c 4h 2d Jc"
    assert hand["raw_text"].startswith("Winamax Poker - CashGame")
    assert [player["seat"] for player in hand["players"]] == [1, 2, 3, 4, 5, 6]
    alice = hand["players"][0]
    assert (alice["pseudo"], alice["cards"], alice["is_hero"]) == ("Alice", "Qs Qh", False)
    assert len(hand["actions"]) == 16
    assert hand["actions"][2] == {
        "street": "preflop",
        "player_id": hand["players"][2]["player_id"],
        "pseudo": "Hero",
        "type": "raise",
        "amount_bb": 3,
        "street_total_bb": 3,
        "all_in": False,
        "pot_before_bb": 1.5,
        "to_call_bb": 1,
    }


def test_profile(imported: TestClient) -> None:
    hand_id = imported.get("/hands").json()["hands"][-1]["id"]
    alice = imported.get(f"/hands/{hand_id}").json()["players"][0]
    url = f"/players/{alice['player_id']}/profile"

    profile = imported.get(url).json()
    assert (profile["pseudo"], profile["hands"]) == ("Alice", 3)
    assert (profile["profile"], profile["confidence"]) == ("Indéterminé", "faible")
    assert (profile["stats"]["vpip"]["made"], profile["stats"]["vpip"]["chances"]) == (1, 3)

    assert imported.get(url, params={"first_day": "2026-01-12"}).json()["hands"] == 1
    assert imported.get(url, params={"first_day": "2026-02-01"}).status_code == 404


def test_unknown_ids(api: TestClient) -> None:
    assert api.get("/hands/999999").json() == {"detail": "Main introuvable."}
    assert api.get("/players/999999/profile").status_code == 404
    assert api.get(f"/hands/{2**63}").status_code == 422


def test_hand_without_hero_is_listed(api: TestClient, db: Session) -> None:
    Table(db).play("Ann sb 0.5, Bob bb 1, Ann fold")
    store_stats(db)
    hand = api.get("/hands").json()["hands"][0]
    assert (hand["position"], hand["cards"], hand["result_bb"]) == (None, None, None)


def test_days_are_whole_local_days() -> None:
    day = date(2026, 1, 10)
    hands = HandFilter.for_days(first=day, last=day)
    assert hands.since == datetime(2026, 1, 10).astimezone()
    assert hands.until - hands.since == timedelta(days=1)
