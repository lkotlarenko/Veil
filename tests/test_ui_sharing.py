# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Two people who show each other something, each with an own browser."""

from __future__ import annotations

import os
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.helpers import Browser, finish
from tests.household import Person, invite
from tests.test_drop import put
from veil.addons.calendar.addon import CalendarAddon
from veil.app import Application

expect = playwright.expect
DESKTOP: dict[str, Any] = {"viewport": {"width": 1280, "height": 800}}
PHONE: dict[str, Any] = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}


@pytest.fixture
def anna(filled: Application, browser: Browser) -> Person:
    return invite(filled, browser, "Anna", "pink")


def check(page: Any, name: str = "") -> None:
    if folder := os.environ.get("SHOT_OUT"):
        page.wait_for_timeout(300)
        page.screenshot(path=f"{folder}/sharing-{name}.png", full_page=True)
    assert page.evaluate(CHECK_DESIGN) == []
    assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth"), "nothing sticks out"


def as_anna(open_page: OpenPage, anna: Person, place: str = "", **options: Any) -> Any:
    page = open_page(place, login=False, expect="40", **options)
    page.get_by_role("button", name="Anna", exact=True).click()
    page.get_by_label("Password").fill(anna.password)
    page.get_by_role("button", name="Log in").click()
    page.locator(".rail").wait_for()
    return page


def give(browser: Browser, anna: Person, addon: str, kind: str, item: object, mode: str) -> str:
    reply = browser.post("/api/shares/give", {"addon": addon, "kind": kind, "item": str(item), "people": {anna.id: mode}})  # fmt: skip
    assert reply.status == 200, reply.body
    return str(anna.browser.get("/api/shares").json["got"][0]["id"])


def accept(browser: Browser, anna: Person, addon: str, kind: str, item: object, mode: str) -> str:
    share = give(browser, anna, addon, kind, item, mode)
    assert anna.browser.post("/api/shares/answer", {"id": share, "accept": True}).status == 200
    return share


def note(browser: Browser, title: str, body: str) -> int:
    return int(browser.post("/api/addons/notes/save", {"title": title, "body": body}).json["note"]["id"])


@pytest.mark.parametrize("device", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_a_note_is_shared_and_changed_together(open_page: OpenPage, browser: Browser, anna: Person, device: Any) -> None:  # fmt: skip
    number = note(browser, "Party", "Bring a **cake**")
    page = open_page(f"#/notes/note/{number}", **device)
    page.get_by_role("button", name="Share with somebody").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Anna may").wait_for()
    check(page, f"dialog-{device['viewport']['width']}")
    dialog.get_by_role("group", name="Anna may").get_by_role("button", name="Change together").click()
    dialog.get_by_role("button", name="Save", exact=True).click()
    page.get_by_text("Shared. The others see it as soon as they accept it.").wait_for()

    other = as_anna(open_page, anna, **device)
    other.get_by_text("Owner shares “Party”").wait_for()
    check(other, f"offer-{device['viewport']['width']}")
    other.get_by_role("button", name="Accept").click()
    other.get_by_role("heading", name="Party").wait_for()
    assert other.locator("strong").first.text_content() == "cake"
    check(other, f"note-{device['viewport']['width']}")
    other.get_by_role("button", name="Edit").click()
    other.get_by_role("textbox", name="Text").fill("Bring two cakes")
    check(other, f"edit-{device['viewport']['width']}")
    other.get_by_role("button", name="Save", exact=True).click()
    other.get_by_text("Bring two cakes").wait_for()
    # Whoever looks at it on another device sees it at once, and so does its owner.
    page.locator(".markdown").get_by_text("Bring two cakes").wait_for()

    page.goto(f"{page.url.split('#')[0]}#/shared")
    page.get_by_text("For Anna").wait_for()
    check(page, f"list-{device['viewport']['width']}")
    page.get_by_role("button", name="Stop sharing “Party” with Anna").click()
    page.get_by_text("Anna does not see it any more.").wait_for()
    other.get_by_text("This cannot be shown").wait_for()
    assert other.get_by_text("Bring two cakes").count() == 0


def test_somebody_keeps_a_copy(open_page: OpenPage, browser: Browser, anna: Person) -> None:
    share = accept(browser, anna, "notes", "note", note(browser, "Soup", "Two carrots"), "copy")
    page = as_anna(open_page, anna, f"#/shared/{share}")
    page.get_by_role("heading", name="Soup").wait_for()
    assert page.get_by_role("button", name="Edit").count() == 0
    page.get_by_role("button", name="Keep a copy").click()
    page.get_by_text("Copied to your Notes.").wait_for()
    page.get_by_role("button", name="Open", exact=True).click()
    page.get_by_role("button", name="Delete").wait_for()
    assert "#/notes/note/" in page.url
    page.goto(f"{page.url.split('#')[0]}#/shared/{share}")
    page.get_by_role("button", name="Remove from my list").click()
    page.get_by_role("dialog").get_by_role("button", name="Remove", exact=True).click()
    page.get_by_text("Nothing yet. What others share with you appears here.").wait_for()
    assert browser.get("/api/shares").json["given"] == []


def test_saying_no_ends_it(open_page: OpenPage, browser: Browser, anna: Person) -> None:
    page = as_anna(open_page, anna)
    give(browser, anna, "notes", "note", note(browser, "Soup", "x"), "read")
    page.get_by_role("button", name="No, thanks").click()  # It appeared on the open page.
    expect(page.get_by_text("Owner shares “Soup”")).to_have_count(0)
    assert browser.get("/api/shares").json["given"] == []


@pytest.mark.parametrize("device", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_every_kind_has_a_page(open_page: OpenPage, filled: Application, browser: Browser, anna: Person, device: Any) -> None:  # fmt: skip
    finish(filled.jobs, browser.post("/api/addons/gallery/scan", {}).json["job"]["id"])
    found = browser.post("/api/addons/gallery/browse", {}).json["list"]
    item = browser.get(f"/api/addons/gallery/items?list={found}").json["items"][0]
    album = browser.post("/api/addons/gallery/albums/new", {"name": "Italy"}).json["id"]
    ids = [one["id"] for one in browser.get(f"/api/addons/gallery/items?list={found}").json["items"]]
    browser.post("/api/addons/gallery/mark", {"ids": ids, "album": album})
    calendar = filled.addons.addons["calendar"]
    assert isinstance(calendar, CalendarAddon)
    event = browser.post("/api/addons/calendar/save", {"calendar": 1, "title": "Dentist", "place": "Main street 5", "note": "Bring papers",
                         "start": "2026-12-24T09:00", "finish": "2026-12-24T10:00"}).json["event"]["id"]  # fmt: skip
    deck = browser.post("/api/addons/cards/deck", {"name": "Spanish"}).json["id"]
    browser.post("/api/addons/cards/add", {"kind": 1, "deck": deck, "fields": ["perro", "dog"]})
    plan = {"kind": "times", "times": [{"at": "08:00", "amount": 1}], "days": {"kind": "all"}, "from": "2026-01-01", "until": ""}  # fmt: skip
    pill = browser.post("/api/addons/meds/save", {"name": "Salt", "strength": 5, "unit": "mg", "form": "tablet", "colour": "teal", "note": "With food",
                        "stock": 12, "low": 3, "remind": True, "plan": plan}).json["medicine"]["id"]  # fmt: skip
    habit = browser.post("/api/addons/health/habit/save", {"name": "Stretch", "reason": "", "helps": "", "icon": "flame", "colour": "teal", "kind": "build"}).json["id"]  # fmt: skip
    shares = {
        "medicine": accept(browser, anna, "meds", "medicine", pill, "copy"),
        "habit": accept(browser, anna, "health", "habit", habit, "copy"),
        "file": accept(browser, anna, "gallery", "file", item["id"], "copy"),
        "album": accept(browser, anna, "gallery", "album", album, "copy"),
        "event": accept(browser, anna, "calendar", "event", event, "change"),
        "deck": accept(browser, anna, "cards", "deck", deck, "copy"),
    }
    page = as_anna(open_page, anna, "#/shared", **device)
    width = device["viewport"]["width"]
    for name, share in shares.items():
        page.goto(f"{page.url.split('#')[0]}#/shared/{share}")
        page.get_by_role("button", name="Remove from my list").wait_for()
        page.wait_for_load_state("networkidle")
        check(page, f"{name}-{width}")
    page.goto(f"{page.url.split('#')[0]}#/shared/{shares['event']}")
    page.get_by_role("button", name="Edit").click()
    page.get_by_role("textbox", name="Place").fill("Side street")
    check(page, f"event-edit-{width}")
    page.get_by_role("button", name="Save", exact=True).click()
    page.get_by_text("Side street").wait_for()
    page.goto(f"{page.url.split('#')[0]}#/shared/{shares['album']}")
    page.locator(".pick").first.click()
    page.locator(".stage img, .stage video").first.wait_for()
    page.keyboard.press("Escape")
    page.goto(f"{page.url.split('#')[0]}#/shared")
    page.get_by_text("Spanish").wait_for()
    check(page, f"got-{width}")


def test_the_other_tools_offer_it(open_page: OpenPage, browser: Browser, anna: Person) -> None:
    album = browser.post("/api/addons/gallery/albums/new", {"name": "Italy"}).json["id"]
    page = open_page(f"#/gallery/album/{album}")
    page.get_by_role("button", name="Share with somebody").click()
    page.get_by_role("dialog").get_by_label("Anna may").wait_for()
    page.keyboard.press("Escape")
    browser.post("/api/addons/cards/deck", {"name": "Spanish"})
    page.goto(f"{page.url.split('#')[0]}#/cards")
    page.get_by_role("button", name="More for").first.click()
    page.get_by_role("button", name="Share with somebody").click()
    page.get_by_role("dialog").get_by_label("Anna may").wait_for()
    page.keyboard.press("Escape")
    put(browser, "report.pdf")
    page.goto(f"{page.url.split('#')[0]}#/drop")
    page.get_by_role("button", name="with somebody").first.click()
    page.get_by_role("dialog").get_by_label("Anna may").wait_for()
    page.keyboard.press("Escape")
    plan = {"kind": "needed", "amount": 1, "gap": 0, "most": 0}
    pill = browser.post("/api/addons/meds/save", {"name": "Salt", "form": "tablet", "colour": "teal", "plan": plan}).json["medicine"]["id"]  # fmt: skip
    habit = browser.post("/api/addons/health/habit/save", {"name": "Stretch", "icon": "flame", "colour": "teal", "kind": "build"}).json["id"]  # fmt: skip
    for place in (f"meds/medicine/{pill}", f"health/habit/{habit}"):
        page.goto(f"{page.url.split('#')[0]}#/{place}")
        page.get_by_role("button", name="Share with somebody").click()
        page.get_by_role("dialog").get_by_label("Anna may").wait_for()
        page.keyboard.press("Escape")


def test_a_gamepad_is_enough(open_page: OpenPage, browser: Browser, anna: Person) -> None:
    number = note(browser, "Party", "Bring cake")
    page = open_page(f"#/notes/note/{number}")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    page.get_by_role("button", name="Share with somebody").wait_for()
    pad = Pad(page)
    pad.press("DOWN")
    pad.walk_to("Share with somebody")
    pad.press("A")
    page.get_by_role("dialog").wait_for()
    pad.walk_to("Only look")
    pad.press("A")
    pad.walk_to("Save")
    pad.press("A")
    page.get_by_text("Shared. The others see it as soon as they accept it.").wait_for()
    assert anna.browser.get("/api/shares").json["got"][0]["mode"] == "read"


def test_large_letters_fit_on_a_small_phone(open_page: OpenPage, browser: Browser, anna: Person) -> None:
    title = "Somebodysverylongtitlewithoutanyspace " * 3
    first, second = (note(browser, title, "Text") for _ in range(2))
    share = accept(browser, anna, "notes", "note", first, "change")
    give(browser, anna, "notes", "note", second, "copy")
    page = as_anna(open_page, anna, "#/shared", **PHONE)
    for place in ("#/shared", f"#/shared/{share}", "#/"):
        page.goto(f"{page.url.split('#')[0]}{place}")
        page.evaluate("() => { document.documentElement.style.fontSize = '150%'; }")
        page.get_by_text("Somebodys").first.wait_for()
        check(page, f"large-{place[2:8]}")


@pytest.mark.parametrize("device", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_what_a_tool_made_goes_to_somebody(open_page: OpenPage, browser: Browser, anna: Person, device: Any) -> None:  # fmt: skip
    """A tool that has nothing to share itself puts its file into one that has."""
    page = open_page("#/text", **device)
    page.get_by_role("textbox", name="Your text").fill("Milk, bread, cake")
    page.get_by_role("button", name="Save", exact=True).click()
    page.get_by_role("textbox", name="Name").fill("Shopping")
    page.get_by_role("button", name="Use in another tool").click()
    page.get_by_role("dialog").get_by_role("button", name="Give to somebody here").click()
    dialog = page.get_by_role("dialog", name="Share “Shopping.txt”")
    dialog.get_by_role("group", name="Anna may").get_by_role("button", name="Look and copy").click()
    check(page, f"give-{device['viewport']['width']}")
    dialog.get_by_role("button", name="Save", exact=True).click()
    page.get_by_text("Shared. The others see it as soon as they accept it.").wait_for()
    (got,) = anna.browser.get("/api/shares").json["got"]
    assert (got["addon"], got["title"], got["mode"]) == ("drop", "Shopping.txt", "copy")


def test_alone_nobody_is_offered_to_share(open_page: OpenPage, browser: Browser) -> None:
    page = open_page(f"#/notes/note/{note(browser, 'Soup', 'x')}")
    page.get_by_role("button", name="Delete").wait_for()
    assert page.get_by_role("button", name="Share with somebody").count() == 0
