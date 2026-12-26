# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Medicine, health and money on the screen: nothing goes by accident, and messages keep to themselves what they are about."""

from __future__ import annotations

import re
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, OpenPage, playwright  # type: ignore[attr-defined]
from tests.helpers import Browser, wait_for
from tests.test_careful_data import contents, fill
from veil.app import Application

expect = playwright.expect
DESKTOP = {"viewport": {"width": 1280, "height": 900}, "color_scheme": "light"}
PHONE = {
    "viewport": {"width": 320, "height": 640},
    "has_touch": True,
    "is_mobile": True,
    "color_scheme": "dark",
}
SIZES = pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])


@SIZES
def test_messages_about_medicine_say_nothing_until_somebody_wants_it(
    open_page: OpenPage, filled: Application, size: dict[str, Any]
) -> None:
    filled.notifications.change({"on": True})
    for name in ("meds", "cards"):
        filled.notifications.choose(name, "", True)
    page = open_page("", **size)
    page.evaluate("localStorage.setItem('veil.prefs', JSON.stringify({ guideSeen: true, textSize: 150 }))")
    page.evaluate("location.hash = '#/settings/notifications'")
    page.reload()

    def row(name: str) -> Any:
        return page.get_by_role("listitem").filter(has=page.get_by_role("switch", name=name, exact=True))

    meds, cards = (
        row(name).get_by_role("switch", name="Hide sensitive details") for name in ("Meds", "Cards")
    )
    expect(meds).to_be_checked()
    expect(cards).not_to_be_checked()
    meds.click()
    expect(meds).not_to_be_checked()
    wait_for(lambda: not filled.notifications.hides("meds"))
    cards.click()
    wait_for(lambda: filled.notifications.hides("cards"))
    assert page.evaluate(CHECK_DESIGN) == []


# Where one thing of each tool is, and what leads to the button that deletes it.
WAYS = {
    "meds": ("medicine/1", ""),
    "health": ("habit/1", "Change"),
    "finances": ("entry/1", ""),
}


@pytest.mark.parametrize("tool", WAYS)
def test_nothing_is_deleted_without_a_question(
    open_page: OpenPage, filled: Application, browser: Browser, tool: str
) -> None:
    fill(browser)
    before = contents(filled.own)
    place, first = WAYS[tool]
    page = open_page(f"#/{tool}/{place}", **DESKTOP)
    if first:
        page.get_by_role("button", name=first, exact=True).click()
    delete = page.get_by_role("button", name="Delete", exact=True)
    for way in ("Cancel", "Escape"):
        delete.first.click()
        question = page.get_by_role("dialog").last
        expect(question.get_by_role("heading")).to_contain_text("Delete")
        if way == "Cancel":
            question.get_by_role("button", name="Cancel").click()
        else:
            page.keyboard.press("Escape")
        expect(page.get_by_role("heading", name=re.compile("^Delete"))).to_have_count(0)
        assert contents(filled.own) == before
    delete.first.click()
    page.get_by_role("dialog").last.get_by_role("button", name="Delete").click()
    wait_for(lambda: contents(filled.own) != before)
    changed = {
        name.split("_")[0].split("/")[0] for name in before if contents(filled.own).get(name) != before[name]
    }
    assert changed == {tool}
