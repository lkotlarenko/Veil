# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Drop of the household: only there if the owner wants it, and separate from what everybody has alone."""

from __future__ import annotations

import hashlib
import sqlite3
from typing import Any

import pytest

from tests.files import picture
from tests.helpers import Browser, Reply
from tests.household import Person, invite
from veil.addons.drop.addon import DropAddon
from veil.addons.drop.together import TOGETHER
from veil.app import Application
from veil.core.household import common as common_module

OWN, SHARED = "/api/addons/drop", "/api/addons/drop/household"


@pytest.fixture
def people(veil: Application, browser: Browser) -> tuple[Person, Person]:
    return invite(veil, browser, "Anna"), invite(veil, browser, "Ben", "green")


@pytest.fixture
def on(browser: Browser, people: tuple[Person, Person]) -> None:
    assert switch(browser, on=True).status == 200


def switch(browser: Browser, **values: Any) -> Reply:
    return browser.post("/api/household/together", {"addon": "drop", "values": values})


def put(browser: Browser, name: str, data: bytes = b"data", at: str = SHARED) -> str:
    begun = browser.post(f"{at}/start", {"name": name, "size": len(data)})
    assert begun.status == 200, begun.json
    file_id = str(begun.json["id"])
    path = f"{at}/part/{file_id}?from=0&sum={hashlib.sha256(data).hexdigest()}"
    assert browser.send("POST", path, data, {"Content-Type": "application/octet-stream"}).status == 200
    assert browser.post(f"{at}/finish", {"id": file_id}).status == 200
    return file_id


def listed(browser: Browser, at: str = SHARED) -> list[tuple[str, str, bool]]:
    return [(file["name"], file["who"], file.get("mine", True)) for file in browser.get(f"{at}/files").json["files"]]  # fmt: skip


def test_it_does_not_exist_before_the_owner_wants_it(
    veil: Application, browser: Browser, people: tuple[Person, Person]
) -> None:
    anna, _ = people
    for person in (browser, anna.browser):
        assert person.get(f"{OWN}/files").json["household"] is False
        assert person.get(f"{SHARED}/files").status == 404
        assert person.post(f"{SHARED}/start", {"name": "a", "size": 1}).status == 404
    assert not (veil.folders.household / "shared").exists(), "nothing is made for something that nobody uses"
    assert switch(anna.browser, on=True).status == 403


@pytest.mark.usefixtures("on")
def test_everybody_sees_what_is_there(browser: Browser, people: tuple[Person, Person]) -> None:
    anna, ben = people
    file_id = put(anna.browser, "holiday.png", picture(1))
    put(anna.browser, "diary.txt", b"only mine", OWN)
    put(browser, "taxes.pdf", b"only mine", OWN)
    assert listed(anna.browser) == [("holiday.png", "Anna", True)]
    assert listed(ben.browser) == [("holiday.png", "Anna", False)]
    assert listed(browser) == [("holiday.png", "Anna", True)], "the owner looks after the computer"
    assert [name for name, *_ in listed(anna.browser, OWN)] == ["diary.txt"]
    assert listed(ben.browser, OWN) == []
    for person in (browser, ben.browser):
        assert person.get(f"{SHARED}/download/{file_id}").body == picture(1)
        assert person.get(f"{SHARED}/media/{file_id}").headers["Content-Type"] == "image/png"
        assert person.get(f"{OWN}/download/{file_id}").status == 404, "the two never mix"
    assert Browser(browser.port).get(f"{SHARED}/download/{file_id}").status == 401


@pytest.mark.usefixtures("on")
def test_only_who_added_a_file_and_the_owner_delete_it(browser: Browser, people: tuple[Person, Person]) -> None:  # fmt: skip
    anna, ben = people
    first, second = put(anna.browser, "one.txt"), put(anna.browser, "two.txt")
    refused = ben.browser.post(f"{SHARED}/remove", {"ids": [first]})
    assert refused.status == 403 and "Only the person" in refused.json["error"]
    assert ben.browser.post(f"{SHARED}/remove", {"ids": [put(ben.browser, "his.txt"), second]}).status == 403
    assert len(listed(ben.browser)) == 3, "all or nothing"
    assert anna.browser.post(f"{SHARED}/remove", {"ids": [first]}).status == 200
    assert browser.post(f"{SHARED}/remove", {"ids": [second]}).status == 200
    assert [name for name, *_ in listed(anna.browser)] == ["his.txt"]


@pytest.mark.usefixtures("on")
def test_an_upload_belongs_to_who_began_it(browser: Browser, people: tuple[Person, Person]) -> None:
    anna, ben = people
    file_id = anna.browser.post(f"{SHARED}/start", {"name": "a.txt", "size": 4}).json["id"]
    path = f"{SHARED}/part/{file_id}?from=0&sum={hashlib.sha256(b'data').hexdigest()}"
    for other in (ben.browser, browser):
        replies = [
            other.send("POST", path, b"evil", {"Content-Type": "application/octet-stream"}),
            other.get(f"{SHARED}/sent/{file_id}"), other.post(f"{SHARED}/finish", {"id": file_id}),
        ]  # fmt: skip
        unknown = other.get(f"{SHARED}/sent/{'0' * 32}")
        assert [(reply.status, reply.json["error"]) for reply in replies] == [
            (404, unknown.json["error"])
        ] * 3
        other.post(f"{SHARED}/cancel", {"id": file_id})
    assert (
        anna.browser.send("POST", path, b"data", {"Content-Type": "application/octet-stream"}).status == 200
    )
    assert anna.browser.post(f"{SHARED}/finish", {"id": file_id}).status == 200


@pytest.mark.usefixtures("on")
def test_it_has_its_own_room(veil: Application, browser: Browser, people: tuple[Person, Person], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    anna, _ = people
    monkeypatch.setattr("veil.addons.drop.together.GIGABYTE", 1000)
    assert switch(browser, capacity=2).status == 200
    put(anna.browser, "large", bytes(1500))
    assert anna.browser.post(f"{SHARED}/start", {"name": "more", "size": 600}).status == 507
    put(anna.browser, "more", bytes(600), OWN)
    said = anna.browser.get(f"{SHARED}/files").json
    assert (said["used"], said["capacity"]) == (1500, 2000)
    assert anna.browser.get(f"{OWN}/files").json["used"] == 600


@pytest.mark.usefixtures("on")
def test_news_say_only_that_something_changed(veil: Application, people: tuple[Person, Person]) -> None:
    anna, ben = people
    before = ben.space.events.last_id
    put(anna.browser, "private.txt", b"x", OWN)
    assert ben.space.events.last_id == before
    put(anna.browser, "for all.txt")
    news = [event for event in ben.space.events._recent if event.kind == "addon"]
    assert news and all(event.data == {"addon": "drop", "data": {"household": True}} for event in news)


@pytest.mark.usefixtures("on")
def test_switching_it_off_closes_it_and_keeps_the_files(
    veil: Application, browser: Browser, people: tuple[Person, Person]
) -> None:
    anna, _ = people
    file_id = put(anna.browser, "one.txt")
    database = veil.household.commons._open["drop"].database
    assert switch(browser, on=False).status == 200
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        database.read("SELECT 1")
    assert anna.browser.get(f"{SHARED}/download/{file_id}").status == 404
    assert anna.browser.get(f"{OWN}/files").json["household"] is False
    assert not veil.household.commons._open, "nothing of it is open or waits for anything"
    assert switch(browser, on=True).status == 200
    assert anna.browser.get(f"{SHARED}/download/{file_id}").body == b"data"


@pytest.mark.usefixtures("on")
def test_other_addons_can_use_its_files(people: tuple[Person, Person], browser: Browser) -> None:
    anna, ben = people
    file_id = put(anna.browser, "holiday.png", picture(1))
    for person in people:
        drop = person.space.addons.addons["drop"]
        assert isinstance(drop, DropAddon)
        found = drop.locate_file(f"household-{file_id}")
        assert found and found.name == "holiday.png"
        assert drop.locate_file(file_id) is None
    switch(browser, on=False)
    drop = ben.space.addons.addons["drop"]
    assert drop.locate_file(f"household-{file_id}") is None


@pytest.mark.usefixtures("on")
def test_the_files_of_somebody_who_left_stay(browser: Browser, people: tuple[Person, Person]) -> None:
    anna, ben = people
    put(anna.browser, "one.txt")
    browser.post("/api/household/delete", {"id": anna.id})
    assert listed(ben.browser) == [("one.txt", "", False)]
    assert listed(browser) == [("one.txt", "", True)]


def test_wrong_wishes_are_refused(browser: Browser) -> None:
    for body in ({}, {"addon": "notes", "values": {"on": True}}, {"addon": "drop"}, {"addon": "drop", "values": {"on": "yes"}},
                 {"addon": "drop", "values": {"capacity": 0}}, {"addon": "drop", "values": {"network": True}}):  # fmt: skip
        assert browser.post("/api/household/together", body).status == 400, body
    (said,) = browser.get("/api/household").json["together"]
    assert said["name"] == TOGETHER.name and said["values"]["on"] is False
    assert {item["name"] for item in said["settings"]} == {"capacity", "keep"}
    assert common_module.ALONE.commons is None
