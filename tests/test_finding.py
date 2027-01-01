# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The search over everything: what the server finds, and that it never says too much."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from pathlib import Path
from urllib.parse import urlencode

import pytest

from tests.comics import cbz, choose, folio_of, works
from tests.files import picture
from tests.helpers import Browser, finish
from veil.app import Application
from veil.core.contract import Addon
from veil.core.errors import Problem
from veil.core.finding import MAX_QUERY, PATIENCE, PER_ADDON, Found, Query, best_first, find_everywhere


def search(browser: Browser, text: str) -> dict[str, list[dict[str, str]]]:
    reply = browser.get(f"/api/search?{urlencode({'text': text})}")
    assert reply.status == 200, reply.body
    assert reply.json["complete"] is True
    return {group["addon"]: group["items"] for group in reply.json["groups"]}


class Shelf:
    """Something that can be searched, like an addon."""

    name, icon = "Shelf", "library"

    def __init__(self, *found: Found | Exception) -> None:
        self.found = found
        self.asked: list[Query] = []

    def find_items(self, query: Query) -> Sequence[Found]:
        self.asked.append(query)
        for item in self.found:
            if isinstance(item, Exception):
                raise item
        return [item for item in self.found if isinstance(item, Found)]


def test_what_is_in_the_addons_is_found_and_leads_to_its_place(veil: Application, browser: Browser) -> None:
    note = browser.post(
        "/api/addons/notes/save", {"title": "Zebra crossing", "body": "Look left first", "tags": ["street"]}
    ).json["note"]["id"]
    clip = browser.post("/api/addons/notes/share", {"text": "The zebra is on the loose"}).json["clips"][0][
        "id"
    ]
    deck = browser.post("/api/addons/cards/deck", {"name": "Animals::Zebras"})
    assert deck.status == 200, deck.body
    found = search(browser, "ZEBRA")
    assert [(item["title"], item["path"]) for item in found["notes"]] == [
        ("Zebra crossing", f"note/{note}"), ("The zebra is on the loose", f"clip/{clip}"),
    ]  # fmt: skip
    assert found["cards"][0]["title"] == "Animals › Zebras"
    assert found["cards"][0]["path"].startswith("browse/")
    assert set(found) == {"notes", "cards"}
    assert set(search(browser, "crossing street")) == {"notes"}, "words may be in different parts of a note"
    assert search(browser, "crossing giraffe") == {}, "all words have to be there"


def test_a_book_is_found(veil: Application, browser: Browser, tmp_path: Path) -> None:
    cbz(tmp_path / "books" / "Quiet Harbour" / "Chapter 1.cbz")
    choose(folio_of(veil), tmp_path / "books")
    work = works(folio_of(veil))["Quiet Harbour"]["id"]
    (found,) = search(browser, "harbour")["folio"]
    assert (found["title"], found["path"]) == ("Quiet Harbour", f"work/{work}")


@pytest.mark.parametrize(
    ("text", "path"), [("か", "chart/h-ka"), ("ka", "chart/h-ka"), ("シ", "chart/k-shi")]
)
def test_a_character_is_found_by_its_sign_and_sound(browser: Browser, text: str, path: str) -> None:
    assert search(browser, text)["kana"][0]["path"] == path


def test_an_addon_that_is_off_is_not_asked(veil: Application, browser: Browser) -> None:
    browser.post("/api/addons/notes/save", {"title": "Zebra", "body": ""})
    assert "notes" in search(browser, "zebra")
    veil.addons.switch("notes", False)
    assert "notes" not in search(browser, "zebra")
    veil.addons.switch("notes", True)
    assert "notes" in search(browser, "zebra")


def test_only_the_owner_can_search(server: Browser, veil: Application) -> None:
    veil.owner.set("correct-horse-battery")
    assert server.get("/api/search?text=zebra").status == 401


def test_every_addon_answers_every_odd_question(veil: Application, caplog: pytest.LogCaptureFixture) -> None:
    odd = ["%", "_", "' OR 1=1 --", "\\", "\x00", "\ud800", "*", '"', "é", "が", "::", "a" * 100, "🦓", "/", "..", "[a-z", ") ", "\u202e"]  # fmt: skip
    for text in odd:
        for addon in veil.addons.addons.values():
            query = Query.of(text)
            if query.words:
                assert isinstance(list(addon.find_items(query)), list), (addon.id, text)
    assert caplog.records == []


def test_one_addon_that_fails_does_not_stop_the_others(caplog: pytest.LogCaptureFixture) -> None:
    good = Shelf(Found("A zebra", "item/1"))
    addons = {"bad": Shelf(ValueError("my secret zebra")), "good": good}
    with caplog.at_level(logging.DEBUG):
        reply = find_everywhere(addons, "zebra")
    assert [group["addon"] for group in reply["groups"]] == ["good"]
    assert reply["complete"] is False
    assert "bad could not search: ValueError" in caplog.text
    assert "secret" not in caplog.text and "zebra" not in caplog.text


def test_a_slow_addon_does_not_keep_people_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("veil.core.finding.PATIENCE", PATIENCE)
    now = [0.0]

    class Slow(Shelf):
        def find_items(self, query: Query) -> Sequence[Found]:
            now[0] += PATIENCE + 1
            return super().find_items(query)

    last = Shelf(Found("Never", "item/2"))
    reply = find_everywhere({"slow": Slow(Found("One", "item/1")), "last": last}, "o", clock=lambda: now[0])
    assert [group["addon"] for group in reply["groups"]] == ["slow"]
    assert reply["complete"] is False
    assert last.asked == []


def test_answers_are_short_and_only_lead_into_the_addon() -> None:
    bad = [
        "",
        "/etc",
        "a//b",
        "../notes",
        "a?b",
        "a#b",
        "a b",
        "javascript:alert(1)",
        "a/%2e%2e\n",
        "x" * 1001,
    ]
    shelf = Shelf(*(Found("Bad", path) for path in bad))
    shelf.found = shelf.found[:PER_ADDON]
    assert find_everywhere({"shelf": shelf}, "bad")["groups"] == []
    shelf.found = tuple(Found("Bad", path) for path in bad[PER_ADDON:])
    assert find_everywhere({"shelf": shelf}, "bad")["groups"] == []
    long = Shelf(
        Found("w\n" * 500, "a/1", "x\u202e" * 900, "no icon!"), *(Found("n", f"a/{n}") for n in range(50))
    )
    (group,) = find_everywhere({"long": long}, "w")["groups"]
    assert len(group["items"]) == PER_ADDON
    first = group["items"][0]
    assert len(first["title"]) <= 120 and len(first["text"]) <= 160
    assert "\n" not in first["title"] and "\u202e" not in first["text"]
    assert first["icon"] == "library"


def test_a_question_has_limits() -> None:
    with pytest.raises(Problem):
        find_everywhere({}, "x" * (MAX_QUERY + 1))
    assert len(Query.of(" ".join("abcdefghijkl")).words) == 8
    assert find_everywhere({"shelf": Shelf(Found("A", "a"))}, "  \t ") == {"groups": [], "complete": True}


def test_accents_and_capitals_do_not_matter_but_other_letters_do() -> None:
    assert Query.of("CAFE").fits("Café crème")
    assert Query.of("creme café").fits("Café crème")
    assert not Query.of("か").fits("が")
    assert [item.title for item in best_first([Found("My zebra", "a"), Found("Zebra", "b")], Query.of("zebra"))] == ["Zebra", "My zebra"]  # fmt: skip


def test_an_addon_finds_nothing_until_it_says_how(veil: Application) -> None:
    pdf = veil.addons.addons["pdf"]
    assert type(pdf).find_items is Addon.find_items
    assert list(pdf.find_items(Query.of("a"))) == []


def test_the_tools_of_every_addon_are_named(browser: Browser) -> None:
    addons = {addon["id"]: addon for addon in browser.get("/api/addons").json["addons"]}
    assert {"three", "percent", "units"} <= {shortcut["path"] for shortcut in addons["math"]["shortcuts"]}
    assert all(
        shortcut["title"] and shortcut["path"] for addon in addons.values() for shortcut in addon["shortcuts"]
    )


def test_names_in_the_gallery(veil: Application, browser: Browser, tmp_path: Path) -> None:
    root = tmp_path / "Photos"
    for name in ("Zebra/one.png", "Zebra/two.png", "Zoo/Africa/zebra 7.png", "Zoo/lion.png"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(picture(1, 20, 20))
    outside = tmp_path / "zebra secrets.png"
    outside.write_bytes(picture(1, 20, 20))
    gallery = veil.addons.addons["gallery"]
    gallery.context.settings.set("folders", [str(root)])
    finish(veil.jobs, browser.post("/api/addons/gallery/scan", {}).json["job"]["id"])
    found = search(browser, "zebra")["gallery"]
    assert [(item["title"], item["text"], item["path"].split("/")[0]) for item in found] == [
        ("Zebra", "Folder · Zebra", "folder"), ("zebra 7.png", "Zoo/Africa", "file"),
    ]  # fmt: skip
    assert str(tmp_path) not in str(found), "no place on this computer is told"
    assert [item["title"] for item in search(browser, "photos")["gallery"]] == ["Photos"]
    gallery.context.settings.set("folders", [])
    assert "gallery" not in search(browser, "zebra")
