# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Words for pictures in a real browser: on the page of Caption, and in the Gallery."""

from __future__ import annotations

from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, OpenPage, playwright  # type: ignore[attr-defined]
from tests.captions import SAID, Eyes, pretend
from tests.files import picture
from tests.helpers import finish
from tests.looks import CHECK_STRUCTURE
from veil.addons.gallery.addon import GalleryAddon
from veil.core.captions.words import FULL, SHORT

expect = playwright.expect


@pytest.fixture
def eyes(monkeypatch: pytest.MonkeyPatch) -> Eyes:
    return pretend(monkeypatch)


@pytest.fixture
def filled(gallery: GalleryAddon) -> GalleryAddon:
    folder = gallery.context.folders("folders")[0]
    for number, name in enumerate(("cat.png", "sea.png", "wood.png"), 60):
        (folder / name).write_bytes(picture(number))
    finish(gallery.context._jobs, gallery.start_scan()["id"])
    return gallery


def check(page: Any) -> None:
    assert page.evaluate(CHECK_DESIGN) == [] and page.evaluate(CHECK_STRUCTURE) == []


@pytest.mark.parametrize("large", [False, True], ids=["usual", "large"])
def test_a_picture_gets_its_words(open_page: OpenPage, eyes: Eyes, large: bool) -> None:
    page = open_page("#/caption", viewport={"width": 390, "height": 844} if large else {"width": 1200, "height": 900})  # fmt: skip
    if large:
        page.evaluate("document.documentElement.style.fontSize = '150%'")
    page.locator("input[type=file]").set_input_files({"name": "Holiday at the sea with everyone 2024.png", "mimeType": "image/png", "buffer": picture(3)})  # fmt: skip
    page.get_by_role("button", name="Continue").click()
    expect(page.get_by_role("heading", name="Holiday at the sea")).to_be_visible()
    expect(page.get_by_text("There is no text yet.")).to_be_visible()
    check(page)
    page.get_by_role("button", name="Describe", exact=True).click()
    expect(page.get_by_text(SAID[SHORT])).to_be_visible()
    expect(page.get_by_text("It can be wrong.")).to_be_visible()
    check(page)
    page.get_by_role("button", name="Edit").click()
    page.get_by_role("textbox", name="Description").fill("What I see.")
    check(page)
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_text("What I see.")).to_be_visible()
    expect(page.get_by_text("Locked. Only you can change it.")).to_be_visible()
    expect(page.get_by_role("button", name="Edit")).to_be_focused()
    expect(page.get_by_role("button", name="Write it again")).to_have_count(0)
    page.get_by_role("button", name="Unlock").click()
    expect(page.get_by_role("button", name="Lock", exact=True)).to_be_focused()
    page.get_by_role("button", name="Alternative text").click()
    page.get_by_role("button", name="Describe", exact=True).click()
    expect(page.get_by_text(SAID[FULL])).to_be_visible()
    page.get_by_role("link", name="All pictures").click()
    expect(page.locator(".caption-tile")).to_contain_text("Holiday")
    check(page)


def test_the_gallery_shows_words_below_a_picture(
    open_page: OpenPage, eyes: Eyes, filled: GalleryAddon
) -> None:
    filled.context.settings.set("describe", True)
    page = open_page("#/gallery")
    page.locator(".tile").first.click()
    expect(page.locator(".stage-caption")).to_have_text(SAID[SHORT])
    check(page)
    page.get_by_role("button", name="Details", exact=True).click()
    panel = page.locator(".stage-panel")
    expect(panel.get_by_text(SAID[SHORT])).to_be_visible()
    expect(panel.get_by_role("switch", name="Describe every picture that I open")).to_be_checked()
    panel.locator("[data-do=copy]").scroll_into_view_if_needed()
    check(page)
    page.keyboard.press("Escape")
    assert len(eyes.asked) == 1


def test_without_the_switch_no_picture_is_described(
    open_page: OpenPage, eyes: Eyes, filled: GalleryAddon
) -> None:
    page = open_page("#/gallery")
    page.locator(".tile").first.click()
    page.wait_for_timeout(1500)
    assert not eyes.asked and page.locator(".stage-caption").is_hidden()


def test_quick_steps_through_pictures_ask_for_nothing(open_page: OpenPage, eyes: Eyes, filled: GalleryAddon) -> None:  # fmt: skip
    filled.context.settings.set("describe", True)
    page = open_page("#/gallery")
    page.locator(".tile").first.click()
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    expect(page.locator(".stage-caption")).to_have_text(SAID[SHORT])
    assert len(eyes.asked) == 1


def test_many_pictures_are_described_at_once(open_page: OpenPage, eyes: Eyes, filled: GalleryAddon) -> None:
    page = open_page("#/gallery")
    page.get_by_role("button", name="Select", exact=True).click()
    page.locator(".tile").nth(0).click()
    page.locator(".tile").nth(1).click()
    page.get_by_role("button", name="More").click()
    page.get_by_role("button", name="Describe in words").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("heading")).to_have_text("Describe 2 pictures")
    check(page)
    dialog.get_by_role("button", name="Describe", exact=True).click()
    expect(page.get_by_text("2 texts written.")).to_be_visible()
    assert len(eyes.asked) == 2


def test_everything_that_is_shown_is_described(open_page: OpenPage, eyes: Eyes, filled: GalleryAddon) -> None:
    page = open_page("#/gallery")
    page.locator(".addon-tools input[type=search]").fill("wood")
    expect(page.locator(".tile")).to_have_count(1)
    page.get_by_role("button", name="Select", exact=True).click()
    page.get_by_role("group", name="Selected files").get_by_role("button", name="More", exact=True).click()
    page.get_by_role("button", name="Describe all pictures that are shown").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("button", name="Describe", exact=True).click()
    expect(page.get_by_text("1 text written.")).to_be_visible()
    assert len(eyes.asked) == 1


def test_the_set_up_is_offered_first(open_page: OpenPage, filled: GalleryAddon) -> None:
    page = open_page("#/gallery")
    page.locator(".tile").first.click()
    page.get_by_role("button", name="Details", exact=True).click()
    page.locator(".stage-panel").get_by_role("button", name="Describe", exact=True).click()
    expect(page.locator(".stage-panel").get_by_text("nothing is sent anywhere")).to_be_visible()
    expect(page.locator(".stage-panel").get_by_role("link", name="Connect a service")).to_be_visible()
    check(page)


@pytest.mark.parametrize("size", [{"width": 360, "height": 740}, {"width": 1200, "height": 900}], ids=["phone", "desktop"])  # fmt: skip
def test_detail_and_an_own_question(open_page: OpenPage, filled: GalleryAddon, eyes: Eyes, size: Any) -> None:
    page = open_page("#/caption", viewport=size)
    page.locator("input[type=file]").set_input_files({"name": "cat.png", "mimeType": "image/png", "buffer": picture(3)})  # fmt: skip
    page.get_by_role("button", name="Continue").click()
    page.get_by_role("button", name="Language, model and detail").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("button", name="Rich")).to_have_attribute("aria-pressed", "true")
    dialog.get_by_role("button", name="Exhaustive").click()
    dialog.get_by_text("Custom prompt", exact=True).click()
    dialog.get_by_role("textbox", name="Custom prompt").fill("Which hats are there?")
    dialog.get_by_role("button", name="Use this prompt").click()
    expect(page.get_by_text("Your prompt is used from now on.")).to_be_visible()
    check(page)
    dialog.get_by_role("button", name="Done").click()
    page.get_by_role("button", name="Describe", exact=True).click()
    expect(page.get_by_text(SAID[SHORT])).to_be_visible()
    ((wish, _),) = eyes.asked
    assert (wish.detail, wish.own) == ("whole", "Which hats are there?")


def test_one_look_finds_words_and_tags(open_page: OpenPage, eyes: Eyes, filled: GalleryAddon) -> None:
    filled.context.settings.set("describe", True)
    filled.context.settings.set("autotag", True)
    page = open_page("#/gallery")
    page.locator(".tile").first.click()
    expect(page.locator(".stage-caption")).to_have_text('A "red" square.')
    assert [wish.both for wish, _ in eyes.asked] == [True]
    page.keyboard.press("t")
    expect(page.get_by_role("button", name="Remove square")).to_be_visible()
    expect(page.get_by_text("From Veil: paper, red, square.")).to_be_visible()
    page.get_by_role("button", name="Remove red").click()
    eyes.say = lambda wish: "red, boat, lake"
    page.get_by_role("button", name="Let Veil find tags").click()
    expect(page.get_by_role("button", name="Remove boat")).to_be_visible()
    expect(page.get_by_role("button", name="Remove red")).to_have_count(0)
