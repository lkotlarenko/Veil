# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Every screen of Veil on every size of display, in every kind of theme, and with every help for the eyes."""

from __future__ import annotations

import json
import os
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, OpenPage, playwright  # type: ignore[attr-defined]
from tests.community import Repository, allow, install, manifest
from tests.files import picture
from tests.helpers import Answer, Browser, FakeWeb, finish
from tests.household import invite
from tests.music import mp3
from tests.test_household_drop import put, switch
from tests.test_tunes_podcasts import FEED, XML, feed, item
from tests.test_ui_cards import Cards
from tests.test_ui_folio import folio  # noqa: F401 - a fixture
from veil.addons.scan.addon import ScanAddon
from veil.addons.tunes.addon import TunesAddon
from veil.addons.tunes.library import Choice
from veil.app import Application
from veil.core.notifications.notes import Note
from veil.core.recognition import PageText

expect = playwright.expect

# What a page needs for people who listen to it instead of looking at it.
CHECK_STRUCTURE = """() => {
  const problems = [];
  const visible = e => e.checkVisibility({ visibilityProperty: true, opacityProperty: true }) && e.getBoundingClientRect().width > 1;
  const all = kind => [...document.querySelectorAll(kind)].filter(visible);
  const name = e => (e.getAttribute('aria-label') || (e.getAttribute('aria-labelledby') || '').split(' ').map(id => document.getElementById(id)?.textContent || '').join('')
    || e.labels?.[0]?.textContent || e.textContent || e.title || e.alt || '').trim();
  // A heading may be only for people who listen.
  const headings = [...document.querySelectorAll('h1, h2, h3, h4')].filter(e => visible(e) || (e.checkVisibility() && e.classList.contains('hidden-label')));
  const main = headings.filter(e => e.tagName === 'H1');
  if (main.length !== 1) problems.push(`${main.length} main headings`);
  let before = 0;
  for (const heading of headings) { const level = Number(heading.tagName[1]); if (level > before + 1) problems.push(`heading ${level} after ${before}: ${heading.textContent}`); before = level; }
  for (const item of all('button, a[href], input, textarea, select, summary, [role=button], [role=slider], [role=switch], [tabindex="0"], iframe, progress, [role=progressbar], [role=group], [role=region], nav')) if (!name(item)) problems.push(`no name: ${item.outerHTML.slice(0, 120)}`);
  for (const image of all('img')) if (!image.hasAttribute('alt')) problems.push(`picture without a text: ${image.outerHTML.slice(0, 120)}`);
  for (const drawing of all('svg')) if (!drawing.closest('[aria-hidden=true]') && !drawing.getAttribute('aria-label') && drawing.getAttribute('role') !== 'img') problems.push(`drawing without a text: ${drawing.outerHTML.slice(0, 120)}`);
  for (const field of all('main textarea')) { const wide = field.getBoundingClientRect().width; if (wide < 200) problems.push(`narrow field: ${Math.round(wide)}`); }
  const ids = [...document.querySelectorAll('[id]')].map(e => e.id);
  for (const id of new Set(ids.filter((id, at) => ids.indexOf(id) !== at))) problems.push(`the id ${id} exists twice`);
  if (all('main').length !== 1) problems.push(`${all('main').length} main areas`);
  if (!document.querySelector('[aria-live], [role=status], [role=log]')) problems.push('nothing tells news to a screen reader');
  // Nothing is pushed out of the screen, except in a place that can be scrolled sideways.
  const scrolls = e => { for (let p = e.parentElement; p; p = p.parentElement) if (['auto', 'scroll', 'hidden', 'clip'].includes(getComputedStyle(p).overflowX) && p !== document.body && p !== document.documentElement) return true; return false; };
  for (const e of all('main *')) { const box = e.getBoundingClientRect(); if ((box.right > Math.min(innerWidth, screen.width) + 1 || box.left < -1) && !scrolls(e)) { problems.push(`outside of the screen: ${e.className || e.tagName} ${e.textContent.slice(0, 40)}`); break; } }
  // Words are not broken in the middle, and nothing covers its neighbour.
  for (const e of all('button, .nav-item, .choice > *, .pill, .chip, .badge')) {
    const range = document.createRange();
    for (const node of e.childNodes) if (node.nodeType === 3 || node.nodeName === 'SPAN') {
      const text = node.nodeType === 3 ? node : node.firstChild; if (!text || text.nodeType !== 3) continue;
      for (const word of text.textContent.matchAll(/[^\\s\\u00ad-]{2,}/gu)) {
        range.setStart(text, word.index); range.setEnd(text, word.index + word[0].length);
        const lines = new Set([...range.getClientRects()].map(box => Math.round(box.top))); if (lines.size > 1 && word[0].length < 16) { problems.push(`word broken: ${word[0]}`); break; }
      }
    }
  }
  return problems;
}"""

SCREENS = [
    "", "settings", "settings/general", "settings/navigation", "settings/addons", "settings/notifications", "settings/users", "settings/services", "settings/backup", "settings/gamepad", "settings/security", "settings/advanced",
    "settings/studio", "settings/studio/build", "settings/studio/look",
    "gallery", "gallery/albums", "gallery/saved", "gallery/folders", "gallery/folder/2", "gallery/all/2", "booru", "drop", "drop/everybody", "text",
    "folio", "folio/discover", "folio/history", "folio/marks", "cards", "cards/browse", "cards/stats", "cards/add", "cards/study/1",
    "settings/statistics", "settings/statistics/tool/cards", "settings/statistics/tool/meds", "kana", "kana/chart", "kana/words", "kana/learn/h-a", "kana/practise/read", "kana/practise/marks", "kana/practise/joined", "kana/practise/length", "kana/practise/loan", "kana/reading", "kana/speed", "math", "math/calculator", "math/three", "math/percent", "math/statistics", "math/units",
    "meds", "meds/medicines", "meds/medicine/1", "meds/edit/new", "meds/edit/1", "meds/history", "calendar", "calendar/week", "calendar/day", "calendar/agenda", "calendar/calendars",
    "calendar/new", "calendar/event/1", "guide", "guide/start", "guide/phone", "guide/together", "guide/gamepad", "guide/keyboard", "guide/privacy",
    "tunes", "tunes/songs", "tunes/albums", "tunes/artists", "tunes/genres", "tunes/places", "tunes/album/1", "tunes/artist/1", "tunes/song/1", "tunes/mix/new", "tunes/playlists", "tunes/playlists/1",
    "tunes/podcasts", "tunes/podcasts/1", "tunes/podcasts/1/1", "tunes/statistics", "tunes/now",
    "health", "health/body", "health/habits", "health/habit/1", "health/habit/2", "health/trends/weight", "health/trends/water", "health/trends/mood", "health/import",
    "finances", "finances/entries", "finances/entry/1", "finances/plans", "finances/insights", "finances/account/1", "finances/categories", "finances/import", "finances/new/out",
    "notes", "docs", "scan", "scan/document/1", "pdf", "fetch", "compressor", "converter", "editor", "downloader", "x-hello", "nowhere",
]  # fmt: skip
DESKTOP, FULL, WINDOW = [{"viewport": {"width": w, "height": h}} for w, h in ((1366, 768), (1920, 1080), (1024, 768))]  # fmt: skip
PHONE, SMALL = [{"viewport": {"width": w, "height": 740}, "has_touch": True, "is_mobile": True} for w in (390, 320)]  # fmt: skip
# Zooming to 200 percent halves the room that a page has.
ZOOMED: dict[str, Any] = {"viewport": {"width": 683, "height": 384}, "device_scale_factor": 2}
DARK: dict[str, Any] = {"color_scheme": "dark"}
OWN = {"name": "Own", "accent": "#c026d3", "surface": "#fff7ed", "raised": "#fffbeb", "text": "#1c1917", "roundness": 200, "density": "compact", "contrast": "normal"}  # fmt: skip
WIDE = '"DejaVu Sans", Verdana, sans-serif'
LOOKS: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {
    "desktop-light": (DESKTOP, {}), "desktop-dark": ({**DESKTOP, **DARK}, {}), "full-light": (FULL, {}), "full-dark": ({**FULL, **DARK}, {}),
    "window-own": (WINDOW, {"theme": "own:1", "look": OWN}), "phone-light": (PHONE, {}), "phone-dark": ({**PHONE, **DARK}, {}),
    "phone-large": (PHONE, {"textSize": 130}), "small-light": (SMALL, {}), "small-contrast": ({**SMALL, **DARK}, {"contrast": "high"}),
    "small-largest": (SMALL, {"textSize": 150}), "window-largest": (WINDOW, {"textSize": 150, "contrast": "high"}),
    "desktop-contrast": (DESKTOP, {"contrast": "high"}), "desktop-largest": (DESKTOP, {"textSize": 150, "strongFocus": True}),
    # Some systems have much wider letters.
    "desktop-wide-letters": (DESKTOP, {"font": WIDE}), "phone-wide-letters": (SMALL, {"font": WIDE, "textSize": 150}),
    "zoomed": (ZOOMED, {}), "wide-menu": ({**DESKTOP, **DARK}, {"wideRail": True}),
}  # fmt: skip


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


@pytest.fixture
def lived_in(filled: Application, browser: Browser, web: FakeWeb, folio: Any, tmp_path: Path) -> Application:  # noqa: F811
    """Veil after some weeks of use."""
    cards = Cards(browser)
    deck = cards.deck("Words")
    for front, back in (("Hund", "dog"), ("Katze", "cat"), ("Donaudampfschifffahrtsgesellschaft", "a long word")):  # fmt: skip
        cards.add(deck, front, back, tags=("animals",))
    cards.deck("A deck with a name that is quite a lot longer than usual")
    browser.send("POST", "/api/addons/drop/upload?name=notes.txt", b"text", {"Content-Type": "application/octet-stream"})  # fmt: skip
    share(filled, browser)
    scan(filled, browser)
    plan(browser)
    spend(browser)
    feel_well(browser)
    listen(filled, web, tmp_path / "songs")
    allow(filled)
    Repository(web).offer(manifest())
    install(filled)
    filled.notifications.change({"on": True, "quiet": True})
    for source in filled.notifications.options()["sources"]:
        filled.notifications.choose(source["id"], "", True)
    filled.notifications.notify("fetch", Note("downloads", "Downloads finished", "3 downloads finished.", "a-long-name-without-any-space-in-it-at-all.tar.gz"))  # fmt: skip
    return filled


@pytest.mark.parametrize("name", LOOKS)
def test_every_screen_fits(open_page: OpenPage, lived_in: Application, name: str) -> None:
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
    for screen in SCREENS:
        page.evaluate("place => { location.hash = `#/${place}`; }", screen)
        page.wait_for_timeout(120)
        page.wait_for_function("() => !document.querySelector('main .spinner')", timeout=30_000)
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
