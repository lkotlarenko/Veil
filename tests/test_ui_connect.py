# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Connecting a phone: what the computer shows, and what the phone shows afterwards."""

from __future__ import annotations

import pytest

from tests.browser import CHECK_DESIGN, OpenPage, playwright  # type: ignore[attr-defined]
from veil.app import Application

expect = playwright.expect
FIREFOX = "Mozilla/5.0 (Android 16; Mobile; rv:162.0) Gecko/162.0 Firefox/162.0"
CHROME = "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Mobile Safari/537.36"  # fmt: skip


@pytest.fixture
def allowed(veil: Application, monkeypatch: pytest.MonkeyPatch) -> None:
    """Network access without opening a real port to the network."""
    public = {"enabled": True, "can_change": True, "address": "https://192.168.1.5:8765/", "port": 8765}
    monkeypatch.setattr(type(veil.network), "allowed", property(lambda self: True))
    monkeypatch.setattr(veil.network, "public", lambda: public)
    monkeypatch.setattr(veil.network, "links", lambda: ["https://192.168.1.5:8765/"])


@pytest.mark.usefixtures("allowed")
@pytest.mark.parametrize("width", [320, 1280])
def test_the_warning_of_each_browser_is_explained_next_to_the_code(open_page: OpenPage, width: int) -> None:
    """Firefox calls it "Secure Connection Failed". Without a word about that, everybody stops there."""
    page = open_page("#/settings/security", viewport={"width": width, "height": 800})
    page.get_by_role("button", name="Connect a phone").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("img", name="QR code")).to_be_visible()
    for words in ("“Secure Connection Failed”", "Accept the Risk and Continue", "“Your connection is not private”", "“This Connection Is Not Private”"):  # fmt: skip
        text = dialog.get_by_text(words)
        text.scroll_into_view_if_needed()
        expect(text).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []


@pytest.mark.parametrize(("agent", "steps", "last"), [(FIREFOX, 4, "Use third party CA certificates"), (CHROME, 3, "Install anyway")])  # fmt: skip
def test_a_phone_sees_the_steps_of_its_own_browser(
    open_page: OpenPage, agent: str, steps: int, last: str
) -> None:
    page = open_page("#/settings/security", viewport={"width": 360, "height": 740}, user_agent=agent)
    page.get_by_role("button", name="Remove the browser warning").click()
    items = page.get_by_role("dialog").locator(".steps > li")
    expect(items).to_have_count(steps)
    expect(items.last).to_contain_text(last)
    assert page.evaluate(CHECK_DESIGN) == []
