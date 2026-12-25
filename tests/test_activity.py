# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The list of what happened at the door: what it says, who sees it, and that nobody can fill the disk with it."""

from __future__ import annotations

from tests.helpers import PASSWORD, Browser
from tests.household import invite
from veil.app import Application
from veil.core.household.activity import KEPT, MOST, TOGETHER, Activity


def test_the_door_remembers_who_came_and_who_failed(veil: Application, browser: Browser) -> None:
    stranger = Browser(browser.port)
    assert stranger.login("a wrong one").status == 401
    assert stranger.login("another wrong one").status == 401
    items = browser.get("/api/activity").json["items"]
    assert [(item["what"], item["times"], item["failed"]) for item in items] == [("wrong_password", 2, True), ("login", 1, False)]  # fmt: skip
    assert items[0]["address"] == "127.0.0.1"
    assert b"wrong one" not in browser.get("/api/activity").body
    # Whoever logs in next hears about it once.
    fresh = Browser(browser.port)
    assert fresh.login().json["wrong_before"] == 2
    assert Browser(browser.port).login().json["wrong_before"] == 0
    assert browser.post("/api/activity/forget").status == 200
    assert browser.get("/api/activity").json["items"] == []


def test_members_only_see_their_own_door(veil: Application, browser: Browser) -> None:
    anna = invite(veil, browser, "Anna")
    assert (
        Browser(browser.port).post("/api/login", {"profile": anna.id, "password": "a wrong one"}).status
        == 401
    )
    assert Browser(browser.port).login("a wrong one").status == 401
    owner, hers = browser.get("/api/activity").json, anna.browser.get("/api/activity").json
    assert [item["what"] for item in hers["items"]] == ["wrong_password", "joined"] and hers["others"] == []
    assert [(item["what"], item["profile"]) for item in owner["others"]] == [("wrong_password", "Anna")]
    assert "joined" not in [item["what"] for item in owner["items"]]
    assert anna.browser.post("/api/activity/forget").status == 200
    assert browser.get("/api/activity").json["items"], "nobody clears the list of somebody else"


def test_somebody_who_does_not_exist_counts_as_the_owner(veil: Application, browser: Browser) -> None:
    reply = Browser(browser.port).post("/api/login", {"profile": "f" * 32, "password": PASSWORD})
    assert reply.status == 401
    assert browser.get("/api/activity").json["items"][0]["what"] == "wrong_password"
    assert Browser(browser.port).get("/api/activity").status == 401


def test_guessing_never_fills_the_list(veil: Application) -> None:
    now = [1_000_000.0]
    owner = veil.household.people.owner.id
    door = Activity(veil.host_database, lambda: now[0])
    door.forget(owner)
    door.note(owner, "login", "10.0.0.1")
    for n in range(MOST * 3):
        now[0] += 1
        door.note(owner, "wrong_password", f"10.0.{n % 256}.{n // 256}", "x" * 5000)
    items = door.of(owner)
    assert len(items) <= MOST and items[-1]["what"] == "login" and len(items[0]["device"]) == 200
    now[0] += TOGETHER + 1
    door.note(owner, "wrong_password", items[0]["address"])
    assert door.of(owner)[0]["times"] == 1, "a new hour, a new line"
    now[0] += KEPT
    assert door.of(owner) == []
