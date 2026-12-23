# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The settings in a real browser: addons on and off, another port, and the icon."""

from __future__ import annotations

import re
import socket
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

expect = playwright.expect
PHONE = {"viewport": {"width": 360, "height": 740}, "has_touch": True, "is_mobile": True}


@pytest.mark.parametrize("size", [{}, PHONE], ids=["desktop", "phone"])
def test_an_addon_disappears_and_comes_back(
    open_page: OpenPage, filled: Application, size: dict[str, Any]
) -> None:
    page = open_page("#/gallery", **size)
    other = open_page("", **size)
    expect(other.locator(".addon-card", has_text="Gallery")).to_be_visible()
    page.evaluate("location.hash = '#/settings/addons'")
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
    expect(other.get_by_role("heading", name="There is nothing at this address")).to_be_visible()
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
    page.get_by_role("link", name="Program").click()
    page.get_by_text("Advanced").click()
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
    expect(page.get_by_role("heading", name="Settings")).to_be_visible()
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    expect(other).to_have_url(re.compile(rf":{new}/#/gallery"))
    expect(other.locator(".tile img.ready").first).to_be_visible()
    assert filled.server.port == new


def test_a_taken_port_is_explained_and_a_free_one_is_named(open_page: OpenPage, filled: Application) -> None:
    wanted = free_port()
    page = open_page("#/settings", expect="409")
    page.get_by_text("Advanced").click()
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
        pad.walk_to("Program")
        pad.press("A")
        pad.walk_to("Advanced")
        pad.press("A")
        pad.walk_to("Port")
        expect(page.get_by_label("Port")).to_be_focused()
        pad.press("B")
        expect(page.get_by_role("heading", name="What would you like to do?")).to_be_visible()
    finally:
        context.close()
