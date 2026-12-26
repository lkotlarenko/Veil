# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Who made Veil, and what it is made with."""

from __future__ import annotations

from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, OpenPage, playwright  # type: ignore[attr-defined]

expect = playwright.expect
PHONE = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}


@pytest.mark.parametrize("size", [{}, PHONE], ids=["desktop", "phone"])
def test_the_credits_are_found_from_the_guide(open_page: OpenPage, size: dict[str, Any]) -> None:
    page = open_page("#/guide", **size)
    page.get_by_role("link", name="See who made Veil").click()
    people = page.locator("[data-card=people]")
    expect(people.get_by_text("Elly (lkotlarenko)")).to_be_visible()
    expect(
        people.get_by_role("list", name="What Elly (lkotlarenko) did").get_by_role("listitem")
    ).to_have_text(["Made Veil", "Code", "Design", "Translations", "Addons"])
    about = page.locator("[data-card=about-veil]")
    expect(about.get_by_role("link", name="Source code")).to_have_attribute("href", "https://github.com/lkotlarenko/Veil")  # fmt: skip
    assert page.evaluate(CHECK_DESIGN) == []
    about.get_by_role("link", name="Report a problem").click()
    expect(page.get_by_role("button", name="Create a bug report")).to_be_visible()


def test_libraries_are_searched_and_their_licences_read(open_page: OpenPage) -> None:
    page = open_page("#/settings/credits/libraries-and-licences")
    card = page.locator("[data-card=libraries-and-licences]")
    expect(card.get_by_role("heading", name="Packages that Veil uses")).to_be_visible()
    search = card.get_by_role("searchbox", name="Search libraries and licences")
    search.fill("bsd pictures")
    expect(card.get_by_role("status")).to_have_text("Nothing has this name. Try another word.")
    search.fill("LUCIDE")
    expect(card.get_by_role("status")).to_have_text("1 library")
    expect(card.get_by_role("heading", level=3)).to_have_text(["Inside Veil"])
    card.get_by_text("Read the licence").click()
    expect(card.get_by_text("Permission to use, copy, modify")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
