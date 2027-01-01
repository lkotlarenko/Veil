# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The homepage: how it looks, what is on it, and the small summaries of the addons."""

from __future__ import annotations

import contextlib
import json
import random
import threading
from typing import Any

import pytest

from tests.comics import UPRIGHT, cbz, chapters, choose, folio_of
from tests.files import picture
from tests.helpers import Browser, finish
from tests.household import invite
from veil.addons.gallery.addon import GalleryAddon
from veil.app import ADDONS, Application
from veil.core.errors import Problem
from veil.core.glances import Glance, shorten, size_text
from veil.core.home import CHOICES, USUAL


def shown(browser: Browser) -> dict[str, dict[str, Any]]:
    reply = browser.get("/api/home/glances")
    assert reply.status == 200, reply.body
    return {item["id"]: item for item in reply.json["glances"]}


def test_every_device_gets_the_same_homepage(veil: Application, browser: Browser) -> None:
    before = browser.get("/api/addons").json["home"]
    assert before == {**USUAL, "order": [addon.id for addon in ADDONS]}
    told: list[str] = []
    veil.events.publish = lambda kind, data: told.append(kind)  # type: ignore[method-assign]
    wanted = {"layout": "list", "greeting": "own", "title": " Hello, sofa ", "subtitle": "What now?", "grouped": False,
              "pinned": ["notes", "cards"], "start": "notes", "density": "cozy", "corners": "pill", "pattern": "dots", "sidebar": "auto"}  # fmt: skip
    reply = browser.post("/api/home", wanted)
    assert reply.json["home"] == {**before, **wanted, "title": "Hello, sofa"}
    assert told == ["addons"]
    assert browser.get("/api/addons").json["home"] == reply.json["home"]
    assert browser.post("/api/home/reset", {}).json["home"] == before


def test_changes_from_two_devices_at_once_both_count(
    veil: Application, monkeypatch: pytest.MonkeyPatch
) -> None:
    home, both = veil.home, threading.Barrier(2, timeout=0.5)
    read = home._choices

    def slowly() -> dict[str, Any]:
        found = read()
        with contextlib.suppress(threading.BrokenBarrierError):
            both.wait()  # Both would have read the old choices before either writes.
        return found

    monkeypatch.setattr(home, "_choices", slowly)
    changes = [{"layout": "list"}, {"pattern": "dots"}]
    threads = [threading.Thread(target=home.change, args=(change,)) for change in changes]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    monkeypatch.undo()
    assert (home.public()["layout"], home.public()["pattern"]) == ("list", "dots")


@pytest.mark.parametrize("wanted", [
    {}, {"layout": "spiral"}, {"layout": None}, {"layout": ["grid"]}, {"title": "x" * 61}, {"title": 7}, {"subtitle": "x" * 141},
    {"grouped": 1}, {"start": "nothing"}, {"start": 7}, {"start": ["notes"]}, {"order": ["nothing"]}, {"order": "notes"}, {"pinned": ["notes", "notes"]}, {"pinned": [[]]},
    {"widgets": ["veil/secrets"]}, {"widgets": ["drop/other"]}, {"widgets": [None]}, {"unknown": 1}, {"layout": "list", "only": 2},
])  # fmt: skip
def test_nonsense_is_refused_and_changes_nothing(
    veil: Application, browser: Browser, wanted: dict[str, Any]
) -> None:
    reply = browser.post("/api/home", wanted)
    assert reply.status in {400, 409} and reply.json["error"]
    assert veil.database.read("SELECT * FROM home") == []


def test_random_requests_never_break_it(veil: Application, browser: Browser) -> None:
    dice = random.Random(13)  # noqa: S311 - no secret
    odd: list[Any] = [None, True, 0, -1, 1e99, "", "x", "\x00", "notes", [], ["notes"], ["veil/tasks"], {}, {"a": []}, "ü" * 200]  # fmt: skip
    names = [*USUAL, "x", ""]
    for _ in range(300):
        wanted = {dice.choice(names): dice.choice(odd) for _ in range(dice.randint(0, 4))}
        try:
            veil.home.change(wanted)
        except Problem as problem:
            assert problem.status < 500
        now = veil.home.public()
        assert all(now[name] in options for name, options in CHOICES.items())
        assert len(now["order"]) == len(ADDONS)
    assert browser.get("/api/addons").status == 200


def test_what_is_gone_leaves_no_gap(veil: Application) -> None:
    veil.home.change({"start": "notes", "widgets": ["notes/pinned", "veil/tasks"], "pinned": ["notes"]})
    veil.addons.switch("notes", False)
    now = veil.home.public()
    assert (now["start"], now["widgets"], now["pinned"]) == ("", ["veil/tasks"], ["notes"])
    veil.addons.switch("notes", True)
    now = veil.home.public()
    assert (now["start"], now["widgets"]) == ("notes", ["notes/pinned", "veil/tasks"]), "it comes back"
    veil.database.write("UPDATE home SET choices = '[]'")
    assert veil.home.public()["layout"] == "grid"


# --- The summaries ---


def test_nobody_is_asked_before_somebody_wants_it(
    veil: Application, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []
    for addon in veil.addons.addons.values():
        monkeypatch.setattr(addon, "glance", lambda name, me=addon.id: asked.append(me))
    assert shown(browser) == {} and asked == []
    offered = {item["id"] for item in browser.get("/api/home/glances").json["all"]}
    assert offered == {"veil/network", "veil/tasks", "veil/computer", "gallery/random", "kana/streak", "tunes/continue", "health/today", "tunes/listened", "books/reading", "books/goal", "feeds/unread", "finances/budget", "finances/bills", "health/water", "health/habit", "health/days", "docs/last", "drop/meter", "notes/pinned", "cards/due", "folio/reading", "meds/today", "calendar/next", "calendar/countdown", "seek/saved"}  # fmt: skip
    veil.home.change({"widgets": ["cards/due"]})
    assert shown(browser) == {} and asked == ["cards"], "and nothing to say is no fault"


def test_they_say_what_is_going_on(
    veil: Application, browser: Browser, tmp_path_factory: pytest.TempPathFactory
) -> None:
    veil.home.change({"widgets": ["folio/reading", "cards/due", "notes/pinned", "drop/meter", "veil/tasks", "veil/network"]})  # fmt: skip
    first = shown(browser)
    assert list(first) == ["cards/due", "drop/meter", "veil/tasks", "veil/network"], (
        "nothing to read or pinned yet"
    )
    assert first["cards/due"]["value"] == "All done" and first["drop/meter"]["value"] == "Empty"
    assert first["veil/network"]["value"] == "Only on this computer" and " GB free of " in first["veil/network"]["text"]  # fmt: skip
    assert 0 < first["veil/network"]["part"] < 1

    deck = browser.post("/api/addons/cards/deck", {"name": "Words::Easy"}).json["id"]
    for word in ("one", "two"):
        browser.post("/api/addons/cards/add", {"kind": 1, "deck": deck, "fields": [word, "x"], "tags": []})
    browser.post("/api/addons/notes/share", {"text": "Door  code\n42"})
    clip = browser.get("/api/addons/notes/clips").json["clips"][0]["id"]
    browser.post("/api/addons/notes/pin", {"id": clip, "pinned": True})
    shelf = tmp_path_factory.mktemp("comics")
    cbz(shelf / "Moon" / "Moon 3.cbz", [UPRIGHT] * 4)
    folio = folio_of(veil)
    choose(folio, shelf)
    chapter = chapters(folio, "Moon")[0]["id"]
    folio.desk.library.progress(chapter, 1)
    now = shown(browser)
    assert now["cards/due"]["value"] == "2 cards"
    assert (now["notes/pinned"]["value"], now["notes/pinned"]["path"]) == ("Door code 42", "")
    assert now["folio/reading"]["value"] == "Moon" and now["folio/reading"]["path"] == f"read/{chapter}"
    note = browser.post("/api/addons/notes/save", {"title": "Shopping", "body": "Milk and bread", "pinned": True}).json["note"]  # fmt: skip
    pinned = shown(browser)["notes/pinned"]
    assert (pinned["value"], pinned["text"], pinned["path"]) == (
        "Shopping",
        "Milk and bread",
        f"note/{note['id']}",
    )


def test_one_that_fails_does_not_take_the_page_away(
    veil: Application, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(name: str) -> Glance:
        raise RuntimeError("a fault with /home/someone in it")

    monkeypatch.setattr(veil.addons.addons["cards"], "glance", fail)
    veil.home.change({"widgets": ["cards/due", "drop/meter"]})
    reply = browser.get("/api/home/glances")
    assert [item["id"] for item in reply.json["glances"]] == ["drop/meter"] and b"somebody" not in reply.body


def test_only_logged_in_browsers_see_them(veil: Application, server: Browser) -> None:
    veil.owner.set("a long password for this test")
    assert server.get("/api/home/glances").status == 401
    assert server.post("/api/home", {"layout": "list"}).status in {401, 403}


@pytest.mark.parametrize(("size", "text"), [(0, "0 B"), (999, "999 B"), (1500, "2 KB"), (2_000_000, "2 MB"), (1_440_000_000, "1.4 GB"), (3e15, "3000 TB")])  # fmt: skip
def test_sizes_for_people(size: int, text: str) -> None:
    assert size_text(size) == text


@pytest.mark.parametrize(("text", "kept"), [
    ("two\nlines\u00a0here ", "two lines here"), ("\u202egnp.exe\x00", "gnp.exe"), ("\U0001f468\u200d\U0001f469\u200d\U0001f467 home", "\U0001f468\u200d\U0001f469\u200d\U0001f467 home"),
    ("a\ud800b", "ab"), ("\n\t", ""),
])  # fmt: skip
def test_a_greeting_is_one_harmless_line(veil: Application, text: str, kept: str) -> None:
    veil.home.change({"title": text})
    assert veil.home.public()["title"] == kept


def test_texts_stay_short() -> None:
    assert shorten("a  b\n c", 20) == "a b c" and shorten("abcdef", 4) == "abc…"
    assert len(json.dumps(Glance("x" * 9999, "y" * 9999, part=7).public())) < 400


STRANGE = [
    "nonsense", "[]", "7", '{"layout": "<b>"}', '{"layout": ["grid"]}', '{"title": 7}', '{"greeting": "own", "title": "' + "x" * 5000 + '"}', '{"order": 7}',
    '{"order": [[]]}', '{"pinned": {"a": 1}}', '{"pinned": [["notes"]]}', '{"start": ["notes"]}', '{"widgets": [{}]}', '{"widgets": "veil/tasks"}', '{"grouped": "no"}',
    '{"more": 1}', "[" * 100_000,
]  # fmt: skip


@pytest.mark.parametrize("kept", STRANGE, ids=range(len(STRANGE)))
def test_strange_choices_in_the_database_do_no_harm(kept: str, veil: Application, browser: Browser) -> None:
    """They can come from a backup that somebody else made."""
    veil.database.write("INSERT INTO home (only, choices) VALUES (1, ?)", kept)
    home = browser.get("/api/addons").json["home"]
    assert home == {**USUAL, "order": home["order"], "greeting": home["greeting"]}
    assert home["order"] == [addon.id for addon in ADDONS] and home["greeting"] in CHOICES["greeting"]
    assert shown(browser) == {}
    assert browser.post("/api/home", {"layout": "list"}).json["home"]["layout"] == "list"


def test_the_state_of_the_computer_is_for_the_owner(veil: Application, browser: Browser) -> None:
    veil.home.change({"widgets": ["veil/computer"]})
    assert shown(browser)["veil/computer"]["path"] == "settings/health"
    memory = browser.get("/api/computer/now").json["memory"]
    assert memory["total"] is None or memory["total"] > memory["veil"]
    anna = invite(veil, browser, "Anna").browser
    offered = {item["id"] for item in anna.get("/api/home/glances").json["all"]}
    assert "veil/computer" not in offered and "gallery/random" in offered
    assert anna.post("/api/home", {"widgets": ["veil/computer"]}).status == 409


def test_a_random_picture_comes_from_the_own_folders_only(
    veil: Application, browser: Browser, gallery: GalleryAddon
) -> None:
    veil.home.change({"widgets": ["gallery/random", "drop/meter"]})
    assert "gallery/random" not in shown(browser), "there is nothing to show yet"
    folder = gallery.context.folders("folders")[0]
    names = {"red.png", "green.png", "blue.png"}
    for number, name in enumerate(sorted(names)):
        (folder / name).write_bytes(picture(number))
    (folder / "film.mp4").write_bytes(b"x")
    job = gallery.start_scan()
    finish(veil.jobs, job["id"])
    found = set()
    for _ in range(60):
        (one,) = browser.get("/api/home/glances?only=gallery/random").json["glances"]
        found.add(one["value"])
        assert one["again"] and one["path"].startswith("file/")
    assert found == names
    assert browser.get(f"/api/addons/gallery/{one['picture']}").status == 200
    anna = invite(veil, browser, "Anna").browser
    assert anna.post("/api/home", {"widgets": ["gallery/random"]}).status == 200
    assert anna.get("/api/home/glances").json["glances"] == [], "nobody gave Anna this folder"
