# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The settings in a real browser: addons on and off, another port, and the icon."""

from __future__ import annotations

import json
import os
import re
import socket
from pathlib import Path
from typing import Any

import pytest

from tests.browser import (  # type: ignore[attr-defined]
    CHECK_DESIGN,
    FAKE_PAD,
    OpenPage,
    Pad,
    playwright,
)
from tests.helpers import Browser, wait_for
from tests.test_moving import free_port
from veil.app import Application
from veil.core.agent import guide

expect = playwright.expect
PHONE = {"viewport": {"width": 360, "height": 740}, "has_touch": True, "is_mobile": True}


@pytest.mark.parametrize("size", [{}, PHONE], ids=["desktop", "phone"])
def test_an_addon_disappears_and_comes_back(
    open_page: OpenPage, filled: Application, size: dict[str, Any]
) -> None:
    page = open_page("#/gallery", **size)
    expect(page.locator(".tile img.ready").first).to_be_visible()
    other = open_page("", **size)
    expect(other.locator(".addon-card", has_text="Gallery")).to_be_visible()
    wait_for(lambda: not filled.jobs.is_busy("gallery"))  # Veil would ask first.
    page.goto(f"{page.url.split('#')[0]}#/settings/addons")
    page.reload()
    switch = page.get_by_role("switch", name="Gallery")
    switch.click()
    expect(page.get_by_text("Gallery is off. Its settings and data stay.")).to_be_visible()
    expect(switch).not_to_be_checked()
    expect(switch).to_be_focused()
    expect(page.get_by_role("navigation", name="Main").get_by_role("link", name="Gallery")).to_have_count(0)
    # The other device notices it without being touched.
    expect(other.locator(".addon-card", has_text="Gallery")).to_have_count(0)
    expect(other.locator(".addon-card", has_text="Drop")).to_be_visible()
    other.evaluate("location.hash = '#/gallery'")
    expect(other.get_by_role("heading", name="Page not found")).to_be_visible()
    assert "gallery" not in filled.addons.addons
    switch.click()
    expect(switch).to_be_checked()
    expect(page.get_by_role("navigation", name="Main").get_by_role("link", name="Gallery")).to_have_count(1)
    page.evaluate("location.hash = '#/gallery'")
    expect(page.locator(".tile img.ready").first).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []


def test_a_page_of_an_addon_that_goes_away_leads_home(open_page: OpenPage, filled: Application) -> None:
    page = open_page("#/text")
    expect(page.get_by_role("heading", name="Text", exact=True)).to_be_visible()
    filled.addons.switch("text", False)
    expect(page.get_by_role("heading", name="What would you like to do?")).to_be_visible()


def test_without_any_addon_the_homepage_shows_the_way(open_page: OpenPage, filled: Application) -> None:
    for addon in list(filled.addons.addons):
        filled.addons.switch(addon, False)
    page = open_page()
    page.get_by_role("button", name="Choose addons").click()
    expect(page.get_by_role("switch", name="Gallery")).to_be_visible()


@pytest.mark.parametrize("size", [{}, PHONE], ids=["desktop", "phone"])
def test_every_open_page_follows_to_another_port(
    open_page: OpenPage, filled: Application, browser: Browser, size: dict[str, Any]
) -> None:
    new = free_port()
    second = Browser(browser.port)  # Another device has its own session.
    second.login()
    own, browser.cookie = browser.cookie, second.cookie
    other = open_page("#/gallery", **size)
    browser.cookie = own
    expect(other.locator(".tile img.ready").first).to_be_visible()
    page = open_page("#/settings/appearance", expect="400", **size)
    page.get_by_role("button", name="Dark", exact=True).click()
    page.evaluate("location.hash = '#/settings/advanced'")
    page.get_by_label("Port").fill("6666")
    page.get_by_role("button", name="Change port").click()
    page.get_by_role("button", name="Move").click()
    expect(page.get_by_role("alert")).to_have_text("Browsers refuse to open this number. Choose another one.")
    page.get_by_label("Port").fill(str(new))
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="Change port").click()
    page.get_by_role("button", name="Move").click()
    here = re.compile(rf"^http://127\.0\.0\.1:{new}/#/")
    expect(page).to_have_url(here)
    expect(page.get_by_role("heading", name="Network port")).to_be_visible()
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    expect(other).to_have_url(re.compile(rf":{new}/#/gallery"))
    expect(other.locator(".tile img.ready").first).to_be_visible()
    assert filled.server.port == new


def test_a_taken_port_is_explained_and_a_free_one_is_named(open_page: OpenPage, filled: Application) -> None:
    wanted = free_port()
    page = open_page("#/settings/advanced", expect="409")
    page.get_by_label("Port").fill(str(wanted))
    with socket.create_server(("127.0.0.1", wanted)):
        page.get_by_role("button", name="Change port").click()
        page.get_by_role("button", name="Move").click()
        expect(page.get_by_role("alert")).to_contain_text(f"Another program is using {wanted}.")
    expect(page.get_by_role("alert")).to_contain_text("is free.")
    expect(page.get_by_label("Port")).to_be_focused()


def test_the_icon_next_to_the_clock_can_be_hidden(open_page: OpenPage, filled: Application) -> None:
    page = open_page("#/settings")
    expect(page.get_by_text("Run Veil automatically")).to_be_visible()
    expect(page.get_by_role("switch", name="Show the icon next to the clock")).to_have_count(0)
    filled.has_icon = True
    page.reload()
    page.get_by_text("Show the icon next to the clock").click()
    expect(page.get_by_text("Veil runs without an icon.")).to_be_visible()
    assert filled.options.icon is False


def test_the_settings_work_with_a_gamepad_alone(chromium: Any, filled: Application, browser: Browser) -> None:
    context = chromium.new_context(viewport={"width": 1280, "height": 800}, reduced_motion="reduce")
    context.add_init_script(FAKE_PAD)
    name, _, value = browser.cookie.partition("=")
    context.add_cookies([{"name": name, "value": value, "url": f"http://127.0.0.1:{browser.port}"}])
    page = context.new_page()
    try:
        page.goto(f"http://127.0.0.1:{browser.port}/#/settings")
        expect(page.get_by_text("Run Veil automatically")).to_be_visible()
        pad = Pad(page)
        pad.press("DOWN")
        pad.walk_to("Addons")
        pad.press("A")
        expect(page.get_by_role("switch", name="Cards")).to_be_visible()
        pad.walk_to("Cards")
        pad.press("A")
        expect(page.get_by_role("switch", name="Cards")).not_to_be_checked()
        wait_for(lambda: "cards" not in filled.addons.addons)
        # The list at the side stays in view, so one step to the left is enough.
        pad.go_to("What is in Advanced", ways=("LEFT", "DOWN"))
        pad.press("LEFT", "A")
        pad.walk_to("Port")
        expect(page.get_by_label("Port")).to_be_focused()
        pad.press("B")
        expect(page.get_by_role("heading", name="What would you like to do?")).to_be_visible()
    finally:
        context.close()


READ_MAP = "import('/shell/settings-map.js').then(map => map.SECTIONS.map(part => ({ id: part.id, name: part.name, cards: part.cards.map(card => ({ slug: map.slug(card.title), title: card.title, options: (card.options || []).map(map.slug) })) })))"
# Every card on the page, and every name that something in it has.
READ_PAGE = """() => import('/shell/settings-map.js').then(({ slug }) => [...document.querySelectorAll('.settings-place [data-card]')].map(card => ({ slug: card.dataset.card,
  names: [...card.querySelectorAll('.label, .switch .text > span:first-child, .slider-head > .grow, label, button, a, summary')].map(item => slug(item.textContent)) })))"""
# They only appear while somebody does something, or in some copies of Veil.
SOMETIMES = {"show-the-icon-next-to-the-clock"}


def test_the_map_of_the_settings_is_true(open_page: OpenPage, filled: Application) -> None:
    """The search leads to places. All of them exist, and no card is missing in it."""
    filled.notifications.change({"on": True})  # Most cards of this part only appear then.
    page = open_page("#/settings/general")
    known = page.evaluate(READ_MAP)
    for part in known:
        page.evaluate("id => { location.hash = `#/settings/${id}`; }", part["id"])
        wanted = {card["slug"]: set(card["options"]) - SOMETIMES for card in part["cards"]}

        def shown(wanted: dict[str, set[str]] = wanted) -> bool:
            found = {card["slug"]: set(card["names"]) for card in page.evaluate(READ_PAGE)}
            return found.keys() == wanted.keys() and all(wanted[slug] <= found[slug] for slug in wanted)

        try:
            wait_for(shown)
        except AssertionError:
            raise AssertionError(f"{part['id']}: {wanted} is not {page.evaluate(READ_PAGE)}") from None


READ_ALL = """() => import('/shell/settings-map.js').then(map => map.SECTIONS.map(({ id, name, text, owner = false, cards }) => ({ id, name, text, owner,
  cards: cards.map(({ title, options = [], words = '', owner: only = false, hidden = [] }) => ({ title, options, words, owner: only, hidden })) })))"""
PLACES = Path(guide.__file__).parent / "places.json"


def test_models_know_the_same_places(open_page: OpenPage) -> None:
    """The file is the map of the page. After a change there, run this test once with WRITE_PLACES=1 to write it again."""
    known = open_page("#/settings", locale="en").evaluate(READ_ALL)
    if os.environ.get("WRITE_PLACES"):
        PLACES.write_text(json.dumps(known, ensure_ascii=False, indent=1) + "\n", "utf-8")
    assert json.loads(PLACES.read_text("utf-8")) == known


@pytest.mark.parametrize("size", [{}, PHONE], ids=["desktop", "phone"])
def test_a_setting_is_found_by_its_name(open_page: OpenPage, size: dict[str, Any]) -> None:
    page = open_page("#/settings", **size)
    search = page.get_by_role("searchbox", name="Search the settings")
    parts = page.get_by_role("navigation", name="Parts of the settings")
    for text, title, control in (
        ("font", "Text and button size", None), ("sync", None, None), ("wifi", "Devices", None), ("contrast", "Contrast", ("button", "Match this device")),
        ("deadzone", "Sticks", None), ("dead zone", "Dead zone", ("slider", "Dead zone")), ("uninstall", "Uninstall Veil", None), ("time of day", None, None),
        ("Kana", "Kana", ("switch", "Kana")),
    ):  # fmt: skip
        search.fill(text)
        if title is None:
            expect(parts.get_by_text("No matches.")).to_be_visible()
            continue
        if text == "font":  # Another word for a card also finds it.
            expect(parts.get_by_role("link", name="Accessibility")).to_be_visible()
            continue
        assert page.evaluate(CHECK_DESIGN) == []
        parts.get_by_role("link", name=title).first.click()
        if control:
            expect(page.get_by_role(control[0], name=control[1]).and_(page.locator(":focus"))).to_be_visible()
        else:
            expect(page.locator(".settings-place .card:focus h2")).to_have_text(title)
        page.evaluate("location.hash = '#/settings'")
        expect(search).to_be_visible()


def test_a_phone_shows_parts_first_and_goes_back(open_page: OpenPage) -> None:
    page = open_page("#/settings", **PHONE)
    parts = page.get_by_role("navigation", name="Parts of the settings")
    expect(parts.get_by_role("link")).to_have_count(
        page.evaluate("import('/shell/settings-map.js').then(map => map.SECTIONS.length)")
    )
    expect(page.locator(".settings-place")).to_be_empty()
    parts.get_by_role("link", name="Privacy & Security").click()
    expect(page.get_by_role("heading", name="Privacy & Security")).to_be_visible()
    expect(parts).to_be_hidden()
    page.keyboard.press("Escape")
    expect(parts).to_be_visible()
    parts.get_by_role("link", name="Backup & Restore").click()
    page.get_by_role("link", name="All settings").click()
    expect(parts).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.get_by_role("heading", name="What would you like to do?")).to_be_visible()
    # A window that grows gets the list at the side, and stays where it was.
    page.evaluate("location.hash = '#/settings/gamepad'")
    page.set_viewport_size({"width": 1200, "height": 800})
    expect(parts).to_be_visible()
    expect(parts.locator("[aria-current=page]")).to_contain_text("Gamepad & Input")


@pytest.mark.parametrize(("old", "part"), [
    ("program", "General"), ("general/easier-to-see-and-use", "Appearance"), ("home", "Home & Navigation"), ("bar", "Home & Navigation"),
    ("updates", "General"), ("nothing-like-this", "General"), ("backup/nothing", "Backup & Restore"),
])  # fmt: skip
def test_old_addresses_still_lead_to_their_place(open_page: OpenPage, old: str, part: str) -> None:
    page = open_page(f"#/settings/{old}")
    expect(page.locator(".settings-rail [aria-current=page]")).to_contain_text(part)
    if old == "bar":
        expect(page.locator(".card:focus h2")).to_have_text("Navigation bar")


def test_the_parts_open_and_close_with_a_gamepad(open_page: OpenPage) -> None:
    page = open_page("#/settings", viewport={"width": 1280, "height": 800})
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.get_by_role("heading", name="Language and region")).to_be_visible()
    pad = Pad(page)
    pad.press("DOWN")
    pad.walk_to("What is in Gamepad & Input")
    pad.press("A")
    pad.walk_to("Sticks")
    pad.press("A")
    expect(page.locator(".settings-place .card:focus h2")).to_have_text("Sticks")


@pytest.mark.parametrize(("word", "title"), [
    ("port", "Port"), ("theme", "Theme"), ("tray", "This computer"), ("whisper", "Helper programs"), ("backup", "Make a backup"), ("notifications", "Delivery"),
    ("gamepad", "Your gamepad"), ("bar", "Navigation bar"), ("language", "Language of Veil"), ("12", "Language and region"), ("alphabetical", "Navigation bar"), ("density", "Layout & style"), ("dark", "Theme"),
])  # fmt: skip
def test_everyday_words_find_the_setting(open_page: OpenPage, word: str, title: str) -> None:
    page = open_page("#/settings")
    page.get_by_role("searchbox", name="Search the settings").fill(word)
    expect(page.get_by_role("navigation", name="Parts of the settings").get_by_text(title, exact=True).locator("visible=true").first).to_be_visible()  # fmt: skip


def test_every_part_says_what_it_is_for(open_page: OpenPage) -> None:
    page = open_page("#/settings/general")
    for part in page.evaluate("import('/shell/settings-map.js').then(map => map.SECTIONS.map(({ id, name, text }) => ({ id, name, text })))"):  # fmt: skip
        page.evaluate("id => { location.hash = `#/settings/${id}`; }", part["id"])
        expect(page.locator(".settings-about h2")).to_have_text(part["name"])
        expect(page.locator(".settings-about p")).to_have_text(part["text"])
