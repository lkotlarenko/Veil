# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The link collector of Fetch, whole batches, and what the page shows while files load."""

from __future__ import annotations

from itertools import pairwise
from typing import Any

import pytest

from tests.helpers import Answer, finish, wait_for
from tests.test_fetch import API, DATA, MB, Desk, Site
from tests.test_fetch import desk as desk  # A fixture.
from tests.test_fetch_sites import FILM, members_only, page
from veil.addons.fetch import collector
from veil.addons.fetch.collector import Collector
from veil.addons.fetch.links import Link


def batches(desk: Desk) -> list[dict[str, Any]]:
    return list(desk.browser.get(f"{API}state").json["batches"])


def test_a_batch_waits_until_somebody_starts_it(desk: Desk) -> None:
    for name in "abc":
        Site(desk.web, name.encode() * 10, path=f"files.example/{name}.bin")
    desk.look(
        "https://files.example/a.bin https://files.example/b.bin https://files.example/c.bin https://gone.example/d"
    )
    assert desk.items() == [], "nothing is loaded before somebody wants it"
    (batch,) = batches(desk)
    assert [(link["name"], link["state"], link["chosen"]) for link in batch["links"]] == [
        ("a.bin", "ready", True), ("b.bin", "ready", True), ("c.bin", "ready", True), ("d", "refused", False),
    ]  # fmt: skip
    # Another look at the collector, as after a restart, has the same.
    other = Collector(desk.addon.context, lambda: None)
    assert other.all() == batches(desk)
    a, b, c, _ = batch["links"]
    desk.do("collector/change", batch=batch["id"], name="  Three   letters ")
    desk.do("collector/change", batch=batch["id"], ids=[a["id"]], name="First.bin")
    desk.do("collector/change", batch=batch["id"], ids=[b["id"]], chosen=False)
    desk.do("collector/change", batch=batch["id"], ids=[c["id"]], checksum="0" * 64)
    reply = desk.do("collector/start", batches=[batch["id"]], folder=desk.folder(), connections=2)
    assert reply["added"] == 2 and reply["left_out"] == []
    assert batches(desk) == []
    found = {item["name"]: item["state"] for item in desk.ended(2)}
    assert found == {"First.bin": "done", "c.bin": "failed"}
    (package,) = desk.browser.get(f"{API}state").json["packages"]
    assert package["name"] == "Three letters"


def test_several_batches_start_together(desk: Desk) -> None:
    for name in "ab":
        Site(desk.web, name.encode() * 10, path=f"{name}.example/{name}.bin")
        desk.look(f"https://{name}.example/{name}.bin")
    ids = [batch["id"] for batch in batches(desk)]
    assert desk.do("collector/start", batches=ids, folder=desk.folder(), start=False)["added"] == 2
    packages = desk.browser.get(f"{API}state").json["packages"]
    assert {package["name"] for package in packages} == {"a.example", "b.example"}


def test_files_behind_a_login_stay_until_somebody_signs_in(desk: Desk) -> None:
    Site(desk.web, FILM, path="club.example/1.mp4").change = members_only
    Site(desk.web, b"free", path="files.example/free.bin")
    desk.look("https://club.example/1.mp4 https://files.example/free.bin")
    (batch,) = batches(desk)
    desk.do("collector/start", batches=[batch["id"]], folder=desk.folder())
    (batch,) = batches(desk)
    (link,) = batch["links"]
    assert link["login"] and link["host"] == "club.example"
    desk.do("sites/cookies", url="club.example", agent="Mine/1", cookies="member=yes")
    finish(desk.veil.jobs, desk.do("look", batch=batch["id"])["job"]["id"])
    (link,) = batches(desk)[0]["links"]
    assert (link["state"], link["chosen"], link["size"]) == ("ready", True, len(FILM))


def test_looking_again_keeps_what_was_found(desk: Desk) -> None:
    desk.web.pages["files.example/all/"] = page("<a href='a.zip'>a</a><a href='b.zip'>b</a>")
    desk.look("https://files.example/all/ https://gone.example/x")
    (batch,) = batches(desk)
    first = batch["links"][0]
    desk.do("collector/change", batch=batch["id"], ids=[first["id"]], name="Mine.zip", chosen=True)
    Site(desk.web, b"x", path="gone.example/x")
    finish(desk.veil.jobs, desk.do("look", batch=batch["id"])["job"]["id"])
    names = [link["name"] for link in batches(desk)[0]["links"]]
    assert "Mine.zip" in names and "x" in names and len(names) == 3
    assert desk.post("look", batch=batch["id"]).status == 400, "nothing is left to look at"


def test_the_collector_has_an_end(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(collector, "MAX_BATCHES", 1)
    desk.look("https://gone.example/1")
    reply = desk.post("look", text="https://gone.example/2")
    assert reply.status == 409 and "full" in reply.json["error"]
    desk.do("collector/remove", batch=batches(desk)[0]["id"])
    assert batches(desk) == []


def test_a_search_that_was_stopped_can_go_on(desk: Desk) -> None:
    """Closing Veil or stopping the search loses no link."""
    site = Site(desk.web, b"x" * 20, path="files.example/a.bin")
    batch = desk.addon.collector.add([Link(site.url)])
    (shown,) = batches(desk)
    assert shown["job"] == "" and shown["links"][0]["state"] == "new"
    assert desk.post("collector/start", batches=[batch]).status == 400
    finish(desk.veil.jobs, desk.do("look", batch=batch)["job"]["id"])
    assert batches(desk)[0]["links"][0]["state"] == "ready"


@pytest.mark.parametrize("data", [
    {"batch": 99, "name": "a"}, {"name": " "}, {"ids": "all", "chosen": True}, {"ids": [True, "1"], "chosen": True}, {"ids": [-1], "chosen": True},
    {"first": True, "name": ""}, {"first": True, "checksum": "xyz"}, {"first": True, "name": 7},
])  # fmt: skip
def test_strange_changes_are_refused(desk: Desk, data: dict[str, Any]) -> None:
    desk.look("https://gone.example/1")
    (batch,) = batches(desk)
    if data.get("first"):
        data = {**data, "ids": [batch["links"][0]["id"]]}
    assert desk.post("collector/change", **{"batch": batch["id"], **data}).status in {400, 404}
    assert batches(desk) == [batch]
    for wrong in (None, [], "1", ["1"], [99], [batch["id"]] * 101):
        assert desk.post("collector/start", batches=wrong).status in {400, 404}


def test_a_link_of_another_batch_is_not_changed(desk: Desk) -> None:
    desk.look("https://gone.example/1")
    desk.look("https://gone.example/2")
    new, old = batches(desk)
    desk.do("collector/change", batch=new["id"], ids=[old["links"][0]["id"]], name="Changed")
    assert batches(desk) == [new, old]


# --- The list ---


def test_the_page_sees_every_connection(desk: Desk) -> None:
    """Each piece has a start, a position and an end, and together they are the whole file."""
    site = Site(desk.web)
    site.gate.clear()
    desk.add(site.url, connections=3)
    number = desk.one()["id"]
    wait_for(lambda: len(desk.addon.runner.now().get(number, {}).get("parts", [])) == 3, 20)
    now = desk.browser.get(f"{API}state").json["now"][str(number)]
    assert now["connections"] == 3 and now["doing"] == "loading"
    parts = now["parts"]
    assert parts[0][0] == 0 and parts[-1][2] == len(DATA)
    assert all(before[2] == after[0] for before, after in pairwise(parts))
    assert all(start <= at <= end for start, at, end in parts)
    site.gate.set()
    desk.ended()
    state = desk.browser.get(f"{API}state").json
    assert state["now"] == {} and "history" not in state, "nothing moves while nothing is loaded"


def test_the_speed_of_the_last_minutes(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("veil.addons.fetch.runner.TELL_EVERY", 0.05)
    site = Site(desk.web)
    desk.add(site.url, speed=4000)
    wait_for(lambda: len(desk.addon.runner.pace()["history"]) > 3, 20)
    pace = desk.browser.get(f"{API}state").json
    assert pace["peak"] >= max(pace["history"]) > 0
    desk.ended()


def test_many_files_go_to_the_top(desk: Desk) -> None:
    desk.add("https://a.example/1", "https://a.example/2", "https://a.example/3", start=False)
    desk.add("https://b.example/4", "https://b.example/5", start=False)
    desk.add("https://c.example/6", start=False)
    ids = {item["name"]: item["id"] for item in desk.items()}
    desk.do("move", ids=[ids["5"], ids["3"]])
    assert [item["name"] for item in desk.items()] == ["3", "1", "2", "5", "4", "6"]
    desk.do("move", ids=[ids["6"]])
    assert [item["name"] for item in desk.items()][:2] == ["6", "3"]


def test_all_failed_files_are_tried_again(desk: Desk) -> None:
    wrong = Site(desk.web, b"wrong", path="files.example/wrong.bin")
    desk.add(wrong.url, checksum="0" * 64)
    desk.add("https://gone.example/a")
    desk.add("https://files.example/paused", start=False)
    desk.ended(2)
    Site(desk.web, b"back", path="gone.example/a")
    asked = len(wrong.asked)
    desk.do("retry")
    wait_for(lambda: len(wrong.asked) > asked, 20)
    found = {item["name"]: item["state"] for item in desk.ended(2)}
    assert found == {"wrong.bin": "failed", "a": "done", "paused": "paused"}


def test_a_finished_picture_is_found_in_the_gallery(desk: Desk) -> None:
    Site(desk.web, b"no real picture", path="files.example/a.png")
    Site(desk.web, b"x", path="files.example/a.bin")
    desk.add("https://files.example/a.png", "https://files.example/a.bin")
    picture, other = desk.ended(2)
    assert picture["seen"]["id"] == "gallery" and other["seen"] is None
    reply = desk.do("seen", id=picture["id"])
    assert reply["addon"] == "gallery" and reply["page"].startswith("file/")
    assert desk.post("seen", id=other["id"]).status == 404
    next(desk.media.rglob("a.png")).unlink()
    assert desk.post("seen", id=picture["id"]).status == 404


def test_a_page_may_also_be_wanted_as_a_file(desk: Desk) -> None:
    desk.web.pages["pages.example"] = Answer(200, {"Content-Type": "text/html"}, b"<html>")
    desk.look("https://pages.example/a")
    (batch,) = batches(desk)
    assert not batch["links"][0]["chosen"] and batch["links"][0]["page"]
    desk.do("collector/change", batch=batch["id"], ids=[batch["links"][0]["id"]], chosen=True)
    assert desk.do("collector/start", batches=[batch["id"]], folder=desk.folder())["added"] == 1
    assert desk.ended()[0]["size"] < MB


# --- A folder for each site ---


def test_the_folder_of_a_site_is_remembered(desk: Desk) -> None:
    Site(desk.web, b"x", path="www.films.example/a.bin")
    Site(desk.web, b"x", path="other.example/b.bin")
    folder = desk.folder()

    def start(url: str, **data: Any) -> None:
        desk.look(url)
        desk.do("collector/start", batches=[batches(desk)[0]["id"]], start=False, **data)

    def sites() -> dict[str, tuple[str, str]]:
        return {
            one["site"]: (one["kind"], one["id"]) for one in desk.browser.get(f"{API}places").json["sites"]
        }

    start("https://www.films.example/a.bin", folder=folder)
    assert sites() == {}, "a place that was only suggested is no choice"
    start("https://www.films.example/a.bin", folder=folder, remember=True)
    start("https://other.example/b.bin", remember=True)
    assert sites() == {"films.example": ("folder", folder), "other.example": ("here", "")}
    # A folder that is not there any more is not suggested.
    desk.addon.remembered.keep(["films.example"], "folder", "0" * 32)
    assert sites() == {"other.example": ("here", "")}
    desk.do("places/forget", site="other.example")
    assert sites() == {}


def test_only_so_many_sites_are_remembered(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("veil.addons.fetch.remembered.MAX_SITES", 2)
    for name in "abc":
        desk.addon.remembered.keep([f"{name}.example"], "here", "")
    assert list(desk.addon.remembered.all()) == ["b.example", "c.example"]
    desk.do("places/forget")
    assert desk.addon.remembered.all() == {}
