# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""All folders in the settings, in a real browser: names, order, the default folder and who may open them."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.helpers import Browser
from tests.household import invite
from veil.app import Application

expect = playwright.expect
PHONE: dict[str, Any] = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}


@pytest.fixture
def two(filled: Application, tmp_path: Path) -> Path:
    other = tmp_path / "A second folder with quite a long name"
    other.mkdir()
    filled.addons.stands["gallery"].context.settings.set("folders", [str(tmp_path / "media"), str(other)])
    return other


def order(page: Any) -> list[str]:
    return list(page.get_by_role("list", name="Gallery").locator("li strong").all_inner_texts())


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [{}, PHONE], ids=["desktop", "phone"])
def test_folders_are_named_ordered_and_chosen(open_page: OpenPage, two: Path, size: dict[str, Any], theme: str) -> None:  # fmt: skip
    page = open_page("#/settings/folders", color_scheme=theme, **size)
    more = page.get_by_role("button", name="More: media")
    expect(more).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    more.click()
    page.get_by_role("dialog").get_by_role("button", name="Change the name in Veil").click()
    page.get_by_role("dialog").get_by_label("Name").fill("Holidays")
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    expect(page.get_by_text("on the computer: media")).to_be_visible()
    page.get_by_role("button", name="Down: Holidays").click()
    expect(page.get_by_role("button", name="Up: Holidays")).to_be_focused()
    page.wait_for_function(
        "() => document.querySelector('ol.order strong').textContent.startsWith('A second')"
    )
    page.get_by_role("button", name="More: Holidays").click()
    page.get_by_role("dialog").get_by_role("button", name="Use as default folder").click()
    expect(page.get_by_text("New files go to “Holidays” now.")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.reload()
    expect(page.get_by_role("button", name="More: Holidays")).to_be_visible()
    assert order(page) == [two.name, "Holidays"]
    # Every tool that saves files suggests it now.
    shared = page.evaluate("fetch('/api/shared-folders').then(answer => answer.json())")
    assert [folder["name"] for folder in shared["folders"] if folder["main"]] == ["Holidays"]


def test_the_owner_opens_a_folder_for_somebody(open_page: OpenPage, filled: Application, browser: Browser, two: Path) -> None:  # fmt: skip
    person = invite(filled, browser, "Anna")
    page = open_page("#/settings/folders")
    page.get_by_role("button", name=f"More: {two.name}").click()
    page.get_by_role("dialog").get_by_role("button", name="Who may open it").click()
    page.get_by_role("group", name="Anna").get_by_role("button", name="Only look").click()
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    groups = person.browser.get("/api/my-folders").json["groups"]
    assert [(one["name"], one["change"]) for group in groups for one in group["folders"]] == [
        (two.name, False)
    ]


def test_a_folder_leaves_the_list_and_stays_on_the_disk(open_page: OpenPage, two: Path) -> None:
    page = open_page("#/settings/folders")
    page.get_by_role("button", name=f"More: {two.name}").click()
    page.get_by_role("dialog").get_by_role("button", name="Remove from this list").click()
    page.get_by_role("dialog").get_by_role("button", name="Remove", exact=True).click()
    expect(page.get_by_role("button", name=f"More: {two.name}")).to_have_count(0)
    assert two.is_dir()


def test_folders_with_a_gamepad(open_page: OpenPage, two: Path) -> None:
    page = open_page("#/settings/folders")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.get_by_role("button", name="More: media")).to_be_visible()
    pad = Pad(page)
    pad.press("DOWN")
    pad.press("RIGHT")  # Out of the list of all settings.
    pad.walk_to("More: media")
    pad.press("A")
    pad.go_to("Use as default folder")
    pad.press("A")
    expect(page.get_by_text("New files go to “media” now.")).to_be_visible()
