# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Setting up the private way from outside, in a real browser. Tailscale is pretended."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.browser import OpenPage, playwright  # type: ignore[attr-defined]
from tests.tailscale import NAME, Tailscale
from veil.app import Application

expect = playwright.expect
CARD = "[data-card=away-from-home-and-blocked-wi-fi]"


@pytest.fixture
def scale(veil: Application) -> Tailscale:
    return Tailscale().put(veil)


def come_back(page: Any) -> None:
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")


@pytest.mark.parametrize("width", [360, 1280])
def test_the_three_steps(open_page: OpenPage, scale: Tailscale, width: int) -> None:
    scale.there = False
    page = open_page("#/settings/remote", viewport={"width": width, "height": 800})
    card = page.locator(CARD)
    expect(card.locator(".remote-sign")).to_have_text("Not set up")
    expect(card.get_by_role("link", name="Get Tailscale")).to_have_attribute(
        "href", "https://tailscale.com/download"
    )
    expect(card.get_by_role("link", name="For Android")).to_be_visible()
    expect(card.get_by_role("button", name="Turn on private remote access")).to_have_count(0)
    scale.there, scale.state = True, "NeedsLogin"
    come_back(page)
    expect(card.locator(".remote-sign")).to_have_text("Needs sign-in")
    scale.state = "Running"
    come_back(page)
    expect(card.locator(".remote-sign")).to_have_text("Off")
    card.get_by_role("button", name="Turn on private remote access").click()
    expect(card.locator(".remote-sign")).to_have_text("On: only your own devices")
    expect(card).to_contain_text(f"https://{NAME}/")
    assert (
        page.evaluate("document.activeElement.closest('[data-card]')?.dataset.card")
        == "away-from-home-and-blocked-wi-fi"
    )
    card.get_by_role("button", name="Show the code").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.locator(".qr")).to_be_visible()
    expect(dialog).to_contain_text(NAME)
    expect(dialog).not_to_contain_text("same Wi-Fi")
    page.keyboard.press("Escape")
    card.get_by_role("button", name="Turn off").click()
    expect(card.locator(".remote-sign")).to_have_text("Off")
    assert scale.target() == ""


def test_a_system_that_has_to_allow_it(
    open_page: OpenPage, scale: Tailscale, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("veil.core.tailnet.sys.platform", "linux")
    monkeypatch.setattr("veil.core.tailnet.find_binary", lambda name: Path("/usr/bin") / name)
    scale.denies = True
    page = open_page("#/settings/remote")
    card = page.locator(CARD)
    card.get_by_role("button", name="Turn on private remote access").click()
    expect(card).to_contain_text("only an administrator may change Tailscale")
    card.get_by_role("button", name="Ask my system").click()
    expect(card.locator(".remote-sign")).to_have_text("On: only your own devices")


def test_an_account_that_has_to_agree(open_page: OpenPage, scale: Tailscale) -> None:
    scale.agree = "https://login.tailscale.com/f/serve?node=nABC"
    page = open_page("#/settings/remote")
    card = page.locator(CARD)
    card.get_by_role("button", name="Turn on private remote access").click()
    expect(card.get_by_role("link", name="Open the page of Tailscale")).to_have_attribute("href", scale.agree)
    scale.agree = ""
    card.get_by_role("button", name="I have agreed, go on").click()
    expect(card.locator(".remote-sign")).to_have_text("On: only your own devices")


def test_nothing_is_asked_while_nobody_looks(open_page: OpenPage, scale: Tailscale) -> None:
    page = open_page("#/settings/remote")
    expect(page.locator(CARD).locator(".remote-sign")).to_have_text("Off")
    asked = len(scale.asked)
    page.wait_for_timeout(1500)
    page.evaluate("location.hash = '#/settings/general'")
    page.get_by_role("heading", name="General").wait_for()
    come_back(page)
    page.wait_for_timeout(300)
    assert len(scale.asked) == asked


def test_an_open_address_is_called_what_it_is(open_page: OpenPage, scale: Tailscale) -> None:
    page = open_page("#/settings/remote")
    card = page.locator(CARD)
    card.get_by_role("button", name="Turn on private remote access").click()
    expect(card.locator(".remote-sign")).to_have_text("On: only your own devices")
    scale.config["AllowFunnel"] = {f"{NAME}:443": True}
    come_back(page)
    expect(card.locator(".remote-sign")).to_have_text("Not private")
    expect(card.get_by_role("button", name="Show the code")).to_have_count(0)
