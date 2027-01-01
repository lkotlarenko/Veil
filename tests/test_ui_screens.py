# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Every screen of Veil on every size of display, in every kind of theme, and with every help for the eyes."""

from __future__ import annotations

import json
import os
import re
from contextlib import suppress
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, OpenPage, playwright  # type: ignore[attr-defined]
from tests.community import Repository, allow, install, manifest
from tests.files import picture
from tests.helpers import Answer, Browser, FakeWeb, finish
from tests.household import invite
from tests.looks import CHECK_STRUCTURE, LOOKS, SCREENS, SMALL
from tests.music import mp3
from tests.speaking import open_mouth, says, uses
from tests.test_chat import Talk
from tests.test_community_reach import FIELDS, NEW, PROGRAM
from tests.test_household_drop import put, switch
from tests.test_tunes_podcasts import FEED, XML, feed, item
from tests.test_ui_books import books  # noqa: F401 - a fixture
from tests.test_ui_cards import Cards
from tests.test_ui_feeds import subscribe
from tests.test_ui_folio import folio  # noqa: F401 - a fixture
from veil.addons.scan.addon import ScanAddon
from veil.addons.tunes.addon import TunesAddon
from veil.addons.tunes.library import Choice
from veil.app import Application
from veil.core.notifications.notes import Note
from veil.core.recognition import PageText

expect = playwright.expect


def scan(veil: Application, browser: Browser) -> None:
    """A document with three pages: one was read, one was changed since then, and one has no text yet."""
    addon = veil.addons.addons["scan"]
    assert isinstance(addon, ScanAddon)
    document = browser.post("/api/addons/scan/create", {"name": "A letter with quite a long name"}).json["document"]["id"]  # fmt: skip
    for number in range(3):
        sent = browser.send("POST", f"/api/addons/scan/photo?document={document}", picture(number), {"Content-Type": "application/octet-stream"})  # fmt: skip
        if number < 2:
            text = "Donaudampfschifffahrtsgesellschaft" * 3 + "\n\nsecond paragraph"
            addon.texts.keep(sent.json["page"]["id"], number, ["tesseract-deu"], PageText(9, 9, [], text))


def describe(veil: Application, browser: Browser) -> None:
    """A picture with a long name and every kind of text, one of them locked."""
    name = "Donaudampfschifffahrtsgesellschaft-" * 3 + "holiday.png"
    sent = browser.send("POST", "/api/files/upload", picture(7), {"Content-Type": "application/octet-stream", "X-Veil-Name": name})  # fmt: skip
    job = browser.post("/api/addons/caption/add", {"files": [sent.json["file"]["ref"]]}).json["job"]["id"]
    assert finish(veil.jobs, job).state == "succeeded"
    words = {"short": "A ship on a river.", "full": "Donaudampfschifffahrtsgesellschaft " * 9, "tags": "Donaudampfschifffahrt, ship, river, holiday"}  # fmt: skip
    for style, text in words.items():
        saved = browser.post("/api/addons/caption/captions/save", {"id": "1", "style": style, "language": "en", "text": text})  # fmt: skip
        assert saved.status == 200, saved.json


def share(veil: Application, browser: Browser) -> None:
    """A household with long names, somebody without a password, and a Drop for all of them."""
    invite(veil, browser, "Maximiliane-Alexandra von Hohenstein")
    veil.household.create("Donaudampfschifffahrtsgesellschaft", "purple")
    switch(browser, on=True)
    put(browser, "a-long-name-without-any-space-in-it-at-all.tar.gz")


def plan(browser: Browser) -> None:
    """A medicine and an event with long names, and the dates of all tools in the calendar."""
    times = [{"at": "00:05", "amount": 1.5}, {"at": "23:55", "amount": 2}]
    medicine = {"name": "Acetylsalicylsäurezubereitung", "strength": 0.125, "unit": "mg", "form": "tablet", "colour": "teal", "note": "With a glass of water and something to eat", "stock": 12, "low": 10,
                "remind": True, "plan": {"kind": "times", "times": times, "days": {"kind": "all"}, "from": "2020-01-01", "until": ""}}  # fmt: skip
    assert browser.post("/api/addons/meds/save", medicine).status == 200
    needed = {"kind": "needed", "amount": 1, "gap": 6, "most": 3}
    assert browser.post("/api/addons/meds/save", {**medicine, "name": "Nose spray", "form": "other", "plan": needed}).status == 200  # fmt: skip
    base = "/api/addons/calendar"
    state = browser.get(f"{base}/state").json
    for overlay in state["overlays"]:
        browser.post(f"{base}/overlay", {"source": overlay["source"], "feed": overlay["feed"], "colour": "orange"})  # fmt: skip
    event = {"calendar": state["calendars"][0]["id"], "title": "Jahreshauptversammlungsvorbereitung", "place": "Donaudampfschifffahrtsgesellschaft", "note": "https://example.org/a/very/long/address/without/any/space",
             "all_day": False, "start": f"{state['today']}T10:00", "finish": f"{state['today']}T10:45", "reminders": [10, 1440], "rule": {"freq": "daily"}}  # fmt: skip
    assert browser.post(f"{base}/save", event).status == 200


def spend(browser: Browser) -> None:
    """Accounts, entries and plans with long names and large amounts."""
    api, word = "/api/addons/finances", "Donaudampfschifffahrtsgesellschaftskonto"
    account = {"name": word, "kind": "checking", "currency": "BRL", "start": -123_456_789, "colour": "blue"}
    first = browser.post(f"{api}/account/save", account).json["id"]
    browser.post(
        f"{api}/account/save", {**account, "name": "Cash", "currency": "KWD", "start": 9_876_543_210}
    )
    basics = browser.get(f"{api}/basics").json
    today, groceries = basics["today"], basics["categories"][0]["id"]
    entry = {"kind": "out", "account": first, "amount": 1_234_567_890, "day": today, "category": groceries, "payee": word, "tags": [word[:30]], "note": word}  # fmt: skip
    bill = {"name": word, "kind": "out", "account": first, "amount": 99_999_999, "every": 3, "unit": "month", "first": today, "before": 2}  # fmt: skip
    goal = {"name": word, "currency": "BRL", "target": 99_999_999, "saved": 5, "colour": "teal", "day": ""}
    debt = {"name": word, "side": "owe", "currency": "BRL", "total": 99_999_999, "parts": 36, "first": today}
    budget = {"name": word, "category": None, "currency": "BRL", "amount": 1000, "period": "month"}
    for path, data in (("save", entry), ("bill/save", bill), ("goal/save", goal), ("debt/save", debt), ("budget/save", budget)):  # fmt: skip
        assert browser.post(f"{api}/{path}", data).status == 200, path


def feel_well(browser: Browser) -> None:
    """Some weeks of health data, with long names."""
    api, word = "/api/addons/health", "Donaudampfschifffahrtsgesellschaftskur"
    today = date.fromisoformat(browser.get(f"{api}/day").json["today"])
    tracker = browser.post(f"{api}/tracker/save", {"name": word, "kind": "number", "unit": "pages", "icon": "star", "colour": "teal"}).json["id"]  # fmt: skip
    for name, kind in (("Headache", "yes"), ("Calm", "scale")):
        browser.post(f"{api}/tracker/save", {"name": name, "kind": kind, "icon": "brain", "colour": "purple"})
    own = next(one["what"] for one in browser.get(f"{api}/day").json["trackers"] if one["id"] == tracker)
    for back in range(0, 40, 2):
        day = (today - timedelta(days=back)).isoformat()
        for what, value in (("water", 1500 + back * 20), ("weight", 80.2 + back / 9)):
            assert browser.post(f"{api}/add", {"what": what, "value": value, "day": day, "time": "00:00", "note": word}).status == 200  # fmt: skip
        marks = {"sleep": 7.5, "mood": 1 + back % 5, "energy": 3, own: 12_345}
        assert browser.post(f"{api}/check-in", {"day": day, "marks": marks, "note": word}).status == 200
    pressure = {"what": "pressure", "value": 128, "second": 84, "day": today.isoformat(), "time": "00:00"}
    assert browser.post(f"{api}/add", pressure).status == 200
    browser.post(f"{api}/goal", {"what": "weight", "low": 74, "high": 78})
    began = f"{(today - timedelta(days=30)).isoformat()}T08:00"
    habit = {"name": word, "kind": "quit", "began": began, "reason": word, "helps": word, "icon": "leaf", "colour": "green"}  # fmt: skip
    first = browser.post(f"{api}/habit/save", habit).json["id"]
    browser.post(f"{api}/habit/again", {"id": first, "at": f"{(today - timedelta(days=7)).isoformat()}T00:00", "note": word})  # fmt: skip
    browser.post(f"{api}/urge", {"id": first, "strength": 4, "trigger": word, "note": word})
    second = browser.post(f"{api}/habit/save", {**habit, "name": "Stretching", "kind": "build"}).json["id"]
    assert browser.post(f"{api}/habit/tick", {"id": second, "day": today.isoformat(), "done": True}).status == 200  # fmt: skip


def write(browser: Browser) -> None:
    """A document with everything that it can hold, and an empty PDF."""
    word = "Donaudampfschifffahrtsgesellschaft" * 2
    cell = {"b": [{"t": "p", "r": [word]}]}
    blocks = [
        {"t": "h", "n": 1, "r": [word]}, {"t": "p", "r": ["Some words, ", {"x": "bold", "b": 1}, " and ", {"x": word, "href": "https://example.org/"}]},
        {"t": "list", "k": "check", "items": [{**cell, "on": 1}, cell]}, {"t": "table", "rows": [[cell, cell, cell], [cell, cell, cell]]}, {"t": "pre", "x": word},
    ]  # fmt: skip
    assert browser.post("/api/addons/docs/save", {"title": word, "blocks": blocks}).status == 200
    assert browser.post("/api/addons/docs/paper/new", {}).json["id"] == 1


def listen(veil: Application, web: FakeWeb, folder: Path) -> None:
    """Songs with long names, a playlist, some hours of listening and a podcast."""
    addon = veil.addons.addons["tunes"]
    assert isinstance(addon, TunesAddon)
    long = "Donaudampfschifffahrtsgesellschaftskapitän"
    for number in (1, 2, 3):
        mp3(folder / f"{number}.mp3", 3700 * number, title=f"{long} {number}", artist=f"{long} and friends", album=f"{long}, live", genre="Schlagermusik", year=2019, track=number, cover=1, lyrics="La la la " * 30)  # fmt: skip
    addon.context.settings.set("folders", [str(folder)])
    assert finish(addon.context._jobs, addon.start_scan()["id"]).state == "succeeded"
    songs = addon.library.ids(Choice())
    addon.playlists.add(addon.playlists.save(0, f"{long}, for the evening"), songs)
    for song in songs:
        addon.listening.heard(song, 4000)
    web.pages["pod.example/feed"] = Answer(200, XML, feed(item(1), item(2), title=f"{long}, the podcast"))
    web.pages["pod.example/cover.png"] = Answer(200, {"Content-Type": "image/png"}, picture(3, 300, 300))
    addon.podcasts.follow(FEED)


def talk(veil: Application, browser: Browser) -> None:
    """A chat with an agent that used a tool, wrote with every sign of Markdown, and now waits for an answer."""
    word = "Donaudampfschifffahrtsgesellschaft"
    with open_mouth() as mouth:
        chat = Talk(veil, browser, mouth, f"service:{mouth.connect(veil, word)}/small")
        answers = [
            uses(("veil_calculate", {"sum": "3 * 1.99"}), text="First I calculate.", thought=word * 3),
            says(f"## {word}\n\n- one\n- **two**\n\n```python\nprint('{word * 3}')\n```\n\n| {word} | B | C |\n|---|---|---|\n| 1 | {word} | 3 |\n\n> Done."),
            uses(("notes_create", {"title": word, "text": f"- [ ] {word * 2}"})),
        ]  # fmt: skip
        mouth.answers = lambda question: answers.pop(0)
        first = chat.ask(f"{word} {word}?", agent={"on": True})
        assert chat.ask("Write it down.", chat=first["id"])["messages"][-1]["state"] == "waiting"


def build(browser: Browser) -> str:
    """A project with long names. One of its parts has mistakes, so that hints show up."""
    word = "Donaudampfschifffahrtsgesellschaft"
    project = browser.post(
        "/api/addons/creator/new", {"start": "list", "name": word[:30], "author": word}
    ).json
    design = project["design"]
    table = design["tables"][0]["id"]
    design["tables"][0]["label"] = word
    design["pages"][0]["parts"] += [
        {"kind": "heading", "text": word}, {"kind": "chart", "label": word, "table": "gone"}, {"kind": "number", "label": word, "table": table},
        {"kind": "button", "label": word, "actions": [{"do": "say", "text": word}, {"do": "ask", "text": word}]}, {"kind": "input", "name": "word", "label": word},
    ]  # fmt: skip
    design["pages"].append({"id": "second", "title": word, "parts": []})
    told = {"id": project["project"]["id"], "revision": project["project"]["revision"], "design": design}
    assert browser.post("/api/addons/creator/design", told).status == 200
    return str(told["id"])


@pytest.fixture
def lived_in(
    filled: Application,
    browser: Browser,
    web: FakeWeb,
    folio: Any,  # noqa: F811
    books: Any,  # noqa: F811
    tmp_path: Path,
) -> Application:
    """Veil after some weeks of use."""
    cards = Cards(browser)
    deck = cards.deck("Words")
    for front, back in (("Hund", "dog"), ("Katze", "cat"), ("Donaudampfschifffahrtsgesellschaft", "a long word")):  # fmt: skip
        cards.add(deck, front, back, tags=("animals",))
    cards.deck("A deck with a name that is quite a lot longer than usual")
    browser.send("POST", "/api/addons/drop/upload?name=notes.txt", b"text", {"Content-Type": "application/octet-stream"})  # fmt: skip
    share(filled, browser)
    scan(filled, browser)
    describe(filled, browser)
    plan(browser)
    spend(browser)
    feel_well(browser)
    write(browser)
    talk(filled, browser)
    build(browser)
    listen(filled, web, tmp_path / "songs")
    subscribe(browser, web)
    allow(filled)
    Repository(web).offer(manifest(permissions=NEW, **FIELDS), {"backend.js": PROGRAM})
    addon = install(filled)
    filled.own.guests.places.refused.note(
        addon, "network", "a-long-name-of-a-server.without-any-space.example.org"
    )
    filled.own.guests.places.refused.crashed(addon)
    filled.notifications.change({"on": True, "quiet": True})
    for source in filled.notifications.options()["sources"]:
        filled.notifications.choose(source["id"], "", True)
    filled.notifications.notify("fetch", Note("downloads", "Downloads finished", "3 downloads finished.", "a-long-name-without-any-space-in-it-at-all.tar.gz"))  # fmt: skip
    return filled


@pytest.mark.parametrize("name", LOOKS)
def test_every_screen_fits(open_page: OpenPage, lived_in: Application, browser: Browser, name: str) -> None:  # fmt: skip
    options, prefs = LOOKS[name]
    page = open_page("#/", **options)
    expect(page.locator(".addon-card").first).to_be_visible()
    if prefs.get("theme"):
        made = page.evaluate("async theme => { const { api } = await import('/kit/api.js'); return (await api('/api/themes', { theme })).id; }", prefs["look"])  # fmt: skip
        prefs = {**prefs, "theme": f"own:{made}"}
    page.evaluate("prefs => localStorage.setItem('veil.prefs', JSON.stringify(prefs))", {"guideSeen": True, **prefs})  # fmt: skip
    page.reload()
    expect(page.locator(".addon-card").first).to_be_visible()
    if look := prefs.get("look"):
        assert page.evaluate("JSON.parse(localStorage.getItem('veil.prefs')).theme").startswith("own:")
        assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--surface').trim()") == look["surface"]  # fmt: skip
    problems: list[str] = []
    if font := prefs.get("font"):
        page.evaluate("font => document.documentElement.style.setProperty('--font', font)", font)
    project = browser.get("/api/addons/creator/state").json["projects"][0]["id"]
    for screen in (place.replace("PROJECT", project) for place in SCREENS):
        page.evaluate("place => { location.hash = `#/${place}`; }", screen)
        page.wait_for_timeout(120)
        page.wait_for_function("() => !document.querySelector('main .spinner')", timeout=30_000)
        # A page that shows one thing gets its heading together with it.
        page.wait_for_function(
            "() => ![...document.querySelectorAll('main h1')].some(e => e.checkVisibility() && !e.textContent.trim())"
        )
        with suppress(
            playwright.TimeoutError
        ):  # A busy computer draws later. A page that never gets a heading is reported below.
            page.wait_for_function(
                "() => [...document.querySelectorAll('main h1')].some(item => item.checkVisibility())",
                timeout=10_000,
            )
        page.evaluate("() => { document.querySelectorAll('main details').forEach(item => { item.open = true; }); scrollTo(0, 0); }")  # fmt: skip
        page.wait_for_timeout(80)
        if folder := os.environ.get("SHOTS"):
            page.screenshot(path=Path(folder) / f"{name}--{screen.replace('/', '-') or 'home'}.png")
        found = [
            *page.evaluate(CHECK_DESIGN),
            *page.evaluate(CHECK_STRUCTURE),
        ]
        problems += [f"{screen or 'home'}: {' '.join(text.split())}" for text in dict.fromkeys(found)]
    assert problems == [], json.dumps(problems, indent=1, ensure_ascii=False)


@pytest.mark.parametrize("language", ["en-US", "pt-BR", "es-ES"])
def test_full_dialogs_and_long_names_keep_their_shape(open_page: OpenPage, lived_in: Application, language: str) -> None:  # fmt: skip
    page = open_page("#/", **SMALL, locale=language)
    page.evaluate("localStorage.setItem('veil.prefs', JSON.stringify({ guideSeen: true, textSize: 150 }))")
    page.reload()
    expect(page.locator(".addon-card").first).to_be_visible()
    for album in lived_in.own.addons.addons["tunes"].context.database.read(
        "SELECT DISTINCT album_id AS id FROM tunes_songs WHERE album_id != ''"
    ):
        page.evaluate("place => { location.hash = place; }", f"#/tunes/album/{album['id']}")
        expect(page.locator(".tn-head h2, .tn-head h1").first).to_be_visible()
        assert page.evaluate(CHECK_DESIGN) == [], album["id"]
    page.evaluate("place => { location.hash = place; }", "#/booru")
    page.locator("main button").filter(has_text=re.compile("^(Sources|Fontes|Fuentes)$")).click()  # fmt: skip
    row = page.locator("dialog[open] li").filter(has_text="API").first
    name = row.locator("p").first
    expect(name).to_be_visible()
    box = name.bounding_box()
    assert box is not None and box["width"] > 60, "the name stays readable beside its buttons"
    assert page.evaluate(CHECK_DESIGN) == []
    page.keyboard.press("Escape")
    folders = [{"id": str(at), "name": f"Folder {at}"} for at in range(9)]
    page.route("**/api/folders", lambda route: route.fulfill(json={"ok": True, "id": "", "name": "", "parent": None, "folders": folders, "total": len(folders)}))  # fmt: skip
    page.evaluate("place => { location.hash = place; }", "#/settings/addons")
    page.locator('details[data-addon="books"] > summary').click()
    page.locator('details[data-addon="books"] .field[role=group] > div > .button').first.click()
    expect(page.locator("dialog[open] .folder")).to_have_count(9)
    assert page.evaluate(CHECK_DESIGN) == []


@pytest.mark.parametrize("size", [100, 115, 150])
def test_the_menu_of_a_small_phone_holds_the_longest_names(open_page: OpenPage, filled: Application, size: int) -> None:  # fmt: skip
    for addon in list(filled.addons.addons):
        if addon not in {"compressor", "converter", "downloader"}:
            filled.addons.switch(addon, False)
    page = open_page("#/settings", **SMALL)
    expect(page.locator("main h1")).to_be_visible()
    page.evaluate("textSize => localStorage.setItem('veil.prefs', JSON.stringify({ textSize }))", size)
    page.reload()
    more = page.get_by_role("navigation", name="Main").get_by_role("button", name="More")
    expect(more).to_be_in_viewport(ratio=1)
    assert page.evaluate(CHECK_DESIGN) == []


def test_no_tool_changes_how_another_one_looks(open_page: OpenPage, lived_in: Application) -> None:
    """The styles of every tool stay loaded. So they must only be about its own parts."""
    measure = """() => [...document.querySelectorAll('main > *, main > * > *, main > * > * > *, main h1')].filter(e => e.checkVisibility())
      .map(e => { const { x, width } = e.getBoundingClientRect(); const { fontSize, color, display } = getComputedStyle(e); return [e.className || e.tagName, Math.round(x), Math.round(width), fontSize, color, display].join(' '); })"""
    places = ["cards", "tunes", "drop", "math", "kana", "text", "folio/history", "gallery/albums", "compressor", "converter", "editor", "booru"]  # fmt: skip

    def look(page: Any, place: str) -> Any:
        page.evaluate("place => { location.hash = `#/${place}`; }", place)
        page.wait_for_timeout(150)
        page.wait_for_function("() => !document.querySelector('main .spinner')")
        before, now = None, page.evaluate(measure)
        while before != now:
            page.wait_for_timeout(200)
            before, now = now, page.evaluate(measure)
        return now

    alone = {place: look(open_page(f"#/{place}"), place) for place in places}
    page = open_page("#/")
    for place in places:
        look(page, place)
    for place in places:
        assert look(page, place) == alone[place], place
