# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Making subtitles in a real browser: in the Gallery, on the page of Caption, and for many videos."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.captions import Tongue, pretend_translator
from tests.helpers import Browser, finish
from tests.looks import CHECK_STRUCTURE
from tests.tools import film, needs_tools, pretend_speech, use_tools
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application
from veil.core.subtitles import Cue

expect = playwright.expect
pytestmark = needs_tools
PHONE = {"viewport": {"width": 360, "height": 740}, "has_touch": True, "is_mobile": True}
SAID = (Cue(0, 60_000, "Buy bread and milk."), Cue(60_000, 90_000, "Call Ana tomorrow."))


@pytest.fixture
def tongue(monkeypatch: pytest.MonkeyPatch) -> Tongue:
    return pretend_translator(monkeypatch)


@pytest.fixture
def filled(veil: Application, gallery: GalleryAddon, monkeypatch: pytest.MonkeyPatch, tongue: Tongue) -> Path:
    use_tools(veil)
    pretend_speech(monkeypatch, SAID)
    folder = gallery.context.folders("folders")[0]
    for name in ("beach.webm", "wood.webm"):
        film(folder / name, "-c:v", "libvpx-vp9", "-c:a", "libopus", seconds=2 if name[0] == "b" else 3)
    finish(gallery.context._jobs, gallery.start_scan()["id"])
    return folder


def check(page: Any) -> None:
    assert page.evaluate(CHECK_DESIGN) == [] and page.evaluate(CHECK_STRUCTURE) == []


def subtitles_of(page: Any, name: str = "beach.webm") -> Any:
    page.get_by_role("button", name=name).click()
    expect(page.locator(".stage-media video")).to_be_visible()
    page.get_by_role("button", name="Subtitles", exact=True).click()
    return page.get_by_role("complementary", name="Subtitles")


@pytest.mark.parametrize("size", [{}, PHONE], ids=["desktop", "phone"])
def test_a_video_is_heard_corrected_and_translated(
    open_page: OpenPage, filled: Path, size: dict[str, Any]
) -> None:
    page = open_page("#/gallery", locale="en-GB", **size)
    panel = subtitles_of(page)
    panel.get_by_role("button", name="Make subtitles", exact=True).click()
    dialog = page.get_by_role("dialog", name="Make subtitles")
    expect(dialog.get_by_role("group", name="Spoken language")).to_be_visible()
    check(page)
    dialog.get_by_role("button", name="Make subtitles", exact=True).click()
    expect(page.locator(".subtitles")).to_have_text(SAID[0].text)  # They are shown at once.
    expect(panel.get_by_text("Written by the model “Fast”.")).to_be_visible()
    panel.get_by_text("2 lines").click()
    panel.get_by_role("button", name=SAID[0].text).click()
    page.get_by_role("textbox", name="Said at 0:00").fill("Buy bread and tea.")
    check(page)
    page.get_by_role("dialog", name="Said at 0:00").get_by_role("button", name="Save", exact=True).click()
    expect(page.locator(".subtitles")).to_have_text("Buy bread and tea.")
    expect(panel.get_by_text("Locked. Only you can change them.")).to_be_visible()
    check(page)

    panel.get_by_role("button", name="Translate", exact=True).click()
    dialog = page.get_by_role("dialog", name="Translate the subtitles")
    expect(dialog.get_by_role("group", name="Spoken language")).to_have_count(0)
    dialog.get_by_role("button", name="Spanish").click()
    expect(dialog.get_by_role("group", name="Who translates")).to_be_visible()
    check(page)
    dialog.get_by_role("button", name="Translate", exact=True).click()
    expect(page.locator(".subtitles")).to_have_text("Buy bread and tea. (es)")
    choice = panel.get_by_role("group", name="Language of the subtitles")
    choice.get_by_role("button", name="English, as it is spoken").click()
    expect(page.locator(".subtitles")).to_have_text("Buy bread and tea.")
    panel.get_by_role("button", name="Save next to the video").click()
    expect(page.get_by_text("Saved as “beach.en.srt”")).to_be_visible()
    assert (filled / "beach.en.srt").is_file()
    check(page)


def test_all_videos_get_subtitles_at_once(open_page: OpenPage, filled: Path, veil: Application) -> None:
    page = open_page("#/gallery")
    page.get_by_role("button", name="Select", exact=True).click()
    page.get_by_role("button", name="More", exact=True).click()
    page.get_by_role("button", name="Make subtitles for all videos that are shown").click()
    dialog = page.get_by_role("dialog", name="Make subtitles for all videos that are shown")
    expect(dialog.get_by_role("group", name="Videos that have such subtitles already")).to_be_visible()
    check(page)
    dialog.get_by_role("button", name="Make subtitles", exact=True).click()
    expect(page.get_by_text("Veil makes the subtitles while the computer has time.")).to_be_visible()
    expect(page.get_by_text("Subtitles for 2 videos are ready.")).to_be_visible()
    assert len(veil.database.read("SELECT * FROM caption_speech")) == 2


def test_opened_videos_get_subtitles_if_somebody_wants_that(
    open_page: OpenPage, filled: Path, veil: Application
) -> None:
    page = open_page("#/gallery")
    panel = subtitles_of(page)
    panel.get_by_role("switch", name="Make subtitles for every video that I open").click()
    page.wait_for_timeout(900)
    assert veil.database.read("SELECT * FROM caption_speech") == []  # Only from the next one on.
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    page.get_by_role("button", name="wood.webm").click()
    expect(page.locator(".subtitles")).to_have_text(SAID[0].text)


def test_a_video_on_the_page_of_caption(open_page: OpenPage, filled: Path) -> None:
    page = open_page("#/caption", viewport={"width": 390, "height": 844})
    page.locator("input[type=file]").set_input_files(filled / "beach.webm")
    page.get_by_role("button", name="Continue").click()
    expect(page.get_by_role("heading", name="Subtitles")).to_be_visible()
    check(page)
    page.get_by_role("button", name="Make subtitles", exact=True).click()
    dialog = page.get_by_role("dialog", name="Make subtitles")
    dialog.get_by_role("button", name="Portuguese").last.click()
    dialog.get_by_role("button", name="Make subtitles", exact=True).click()
    expect(page.get_by_text("Translated by “Translation”. It can be wrong.")).to_be_visible()
    check(page)
    page.get_by_role("link", name="All pictures").click()
    expect(page.locator(".caption-tile")).to_contain_text("Video with subtitles")
    check(page)


def test_subtitles_are_made_with_a_gamepad(chromium: Any, filled: Path, browser: Browser) -> None:
    context = chromium.new_context(
        viewport={"width": 1280, "height": 900}, reduced_motion="reduce", locale="en-GB"
    )
    context.add_init_script(FAKE_PAD)
    name, _, value = browser.cookie.partition("=")
    context.add_cookies([{"name": name, "value": value, "url": f"http://127.0.0.1:{browser.port}"}])
    page = context.new_page()
    try:
        page.goto(f"http://127.0.0.1:{browser.port}/#/gallery")
        expect(subtitles_of(page).get_by_role("button", name="Make subtitles", exact=True)).to_be_visible()
        pad = Pad(page)
        pad.go_to("Make subtitles", ("DOWN",))
        pad.press("A")
        expect(page.get_by_role("dialog", name="Make subtitles")).to_be_visible()
        pad.press("B")
        expect(page.get_by_role("dialog", name="Make subtitles")).to_have_count(0)
        expect(page.get_by_role("button", name="Make subtitles", exact=True)).to_be_focused()
    finally:
        context.close()
