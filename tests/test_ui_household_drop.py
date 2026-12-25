# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The page of the Drop that a household shares."""

from __future__ import annotations

from typing import Any

import pytest

from tests.browser import OpenPage
from tests.files import picture
from tests.helpers import Browser
from tests.household import Person, invite
from tests.test_household_drop import put, switch
from tests.test_ui_household import check
from veil.app import Application


@pytest.fixture
def anna(filled: Application, browser: Browser) -> Person:
    return invite(filled, browser, "Anna")


def enter(open_page: OpenPage, person: Person, place: str, **options: Any) -> Any:
    page = open_page(place, login=False, expect="401", **options)
    page.get_by_role("button", name="Anna", exact=True).click()
    page.get_by_label("Password").fill(person.password)
    page.get_by_role("button", name="Log in").click()
    return page


def test_files_go_from_one_person_to_another(open_page: OpenPage, browser: Browser, anna: Person) -> None:
    mine = open_page("#/drop")
    mine.get_by_role("button", name="Drop files").wait_for()
    assert not mine.get_by_role("link", name="Household").is_visible()
    settings = open_page("#/settings/household/shared-by-everybody")
    settings.get_by_label("Household Drop").check(force=True)
    settings.get_by_text("Room for the files", exact=True).wait_for()
    mine.get_by_role("link", name="Household").click()
    mine.get_by_text("Everybody in your household can see and get them.").wait_for()
    mine.locator("input[type=file]").set_input_files({"name": "holiday.png", "mimeType": "image/png", "buffer": picture(3)})  # fmt: skip
    mine.get_by_text("From Owner").wait_for()

    page = enter(open_page, anna, "#/drop/household")
    row = page.locator("li", has_text="holiday.png")
    row.get_by_text("From Owner").wait_for()
    check(page)
    assert row.get_by_role("button", name="Delete holiday.png").count() == 0
    assert not page.get_by_role("button", name="Clear all").is_visible()
    row.get_by_role("button", name="Open holiday.png").click()
    page.get_by_role("dialog").locator("img").wait_for()
    page.keyboard.press("Escape")
    row.get_by_role("button", name="Use holiday.png").click()
    page.get_by_role("dialog").get_by_role("button", name="Edit").click()
    page.locator(".addon-editor img, .addon-editor canvas").first.wait_for()

    page.goto(f"{page.evaluate('() => location.origin')}/#/drop")
    page.get_by_text("Nothing here yet").wait_for()
    assert page.get_by_text("holiday.png").count() == 0, "the own Drop is another place"


def test_it_goes_away_when_the_owner_switches_it_off(open_page: OpenPage, browser: Browser, anna: Person) -> None:  # fmt: skip
    switch(browser, on=True)
    put(anna.browser, "for all.txt")
    page = enter(open_page, anna, "#/drop/household")
    page.get_by_role("button", name="Delete for all.txt").wait_for()
    page.context.set_default_timeout(8000)
    switch(browser, on=False)
    page.get_by_role("link", name="Household").wait_for(state="hidden")
    page.get_by_text("They stay on your computer with Veil.").wait_for()


@pytest.mark.parametrize("size", [100, 150])
def test_it_fits_on_a_small_phone(open_page: OpenPage, browser: Browser, anna: Person, size: int) -> None:
    switch(browser, on=True)
    put(browser, "a very long name of a file that somebody made on a phone.png", picture(2))
    page = enter(open_page, anna, "#/drop/household", viewport={"width": 320, "height": 640}, has_touch=True)
    page.get_by_text("From Owner").wait_for()
    page.evaluate(f"() => {{ document.documentElement.style.fontSize = '{size}%'; }}")
    page.wait_for_timeout(200)
    check(page)
