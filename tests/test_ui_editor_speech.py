# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Speech in the Editor, in the browser: written down, seen over the video, corrected and used."""

# ruff: noqa: F811 - fixtures
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad
from tests.test_ui_film import DESKTOP, clips, expect, from_gallery, ready, section  # noqa: F401
from tests.test_ui_sound import from_gallery as sounds_from_gallery
from tests.tools import film, needs_tools, pretend_speech, use_tools
from veil.core.subtitles import Cue

pytestmark = needs_tools
NARROW = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
ZOOMED = {"viewport": {"width": 640, "height": 400}}  # A laptop at 200 %.
SIZES = pytest.mark.parametrize("size", [DESKTOP, NARROW, ZOOMED], ids=["desktop", "narrow", "zoomed"])
WORDS = (Cue(0, 2000, "Hello <b>there</b> & welcome."), Cue(2500, 5500, "This is the second sentence."))


@pytest.fixture(autouse=True)
def speech(monkeypatch: pytest.MonkeyPatch) -> None:
    pretend_speech(monkeypatch, WORDS)


def look(page: Any, name: str) -> None:
    if folder := os.environ.get("VEIL_SCREENS"):
        page.wait_for_timeout(300)
        page.screenshot(path=Path(folder) / f"{name}.png", full_page=True)
    assert page.evaluate(CHECK_DESIGN) == [], name


def write_down(page: Any) -> None:
    section(page, "Speech")
    page.get_by_role("button", name="Write down what is said").click()
    page.get_by_role("dialog").get_by_role("button", name="Start").click()
    expect(page.get_by_role("list", name="What is said").get_by_role("listitem")).to_have_count(
        2, timeout=30_000
    )


@pytest.mark.parametrize("theme", ["light", "dark"])
@SIZES
def test_a_video_gets_subtitles_with_one_click(open_page: OpenPage, clips: Path, size: dict[str, Any], theme: str, request: pytest.FixtureRequest) -> None:  # fmt: skip
    page = open_page("#/gallery", color_scheme=theme, **size)
    from_gallery(page, "clip one")
    ready(page)
    section(page, "Speech")
    row = page.locator(".ed-tabs")
    assert row.evaluate("row => row.scrollWidth <= row.clientWidth")
    look(page, f"speech-{request.node.callspec.id}-before")
    write_down(page)
    look(page, f"speech-{request.node.callspec.id}")
    over = page.locator(".subtitle-lines")
    expect(over).to_have_text("Hello <b>there</b> & welcome.")  # At once, and only as text.
    page.get_by_role("button", name=re.compile("second sentence")).click()
    expect(over).to_have_text("This is the second sentence.")
    # A corrected line is seen at once, too.
    page.get_by_role("button", name=re.compile("Correct.*0:02.5")).click()
    field = page.get_by_role("dialog").get_by_role("textbox")
    expect(field).to_have_value("This is the second sentence.")
    field.fill("It is the third one.")
    look(page, f"speech-{request.node.callspec.id}-correct")
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    expect(over).to_have_text("It is the third one.")
    expect(page.get_by_role("button", name=re.compile("Correct.*0:02.5"))).to_be_focused()
    page.reload()  # Nothing is lost.
    expect(over).to_have_text("Hello <b>there</b> & welcome.", timeout=20_000)
    section(page, "Export")
    page.get_by_role("group", name=re.compile("^Subtitles in a file")).get_by_role("button", name="SRT").click()  # fmt: skip
    look(page, f"speech-{request.node.callspec.id}-export")
    page.get_by_role("button", name="Export video").click()
    expect(page.get_by_text("The subtitles are next to it")).to_be_visible(timeout=60_000)


def test_the_text_is_copied_and_the_subtitles_are_saved(open_page: OpenPage, clips: Path) -> None:
    page = open_page("#/gallery", permissions=["clipboard-read", "clipboard-write"], **DESKTOP)
    from_gallery(page, "clip one")
    ready(page)
    write_down(page)
    page.get_by_role("button", name="Copy text").click()
    expect(page.get_by_text("The text was copied.")).to_be_visible()
    assert (
        page.evaluate("navigator.clipboard.readText()")
        == "Hello <b>there</b> & welcome. This is the second sentence."
    )
    page.get_by_role("group", name="Kind of subtitles").get_by_role("button", name="VTT").click()
    page.get_by_role("button", name="Save subtitles").click()
    with page.expect_download() as saved:
        page.get_by_role("dialog").get_by_role("button", name="Save on this device").click()
    assert saved.value.suggested_filename == "clip one.vtt"
    content = Path(saved.value.path()).read_text("utf-8")
    assert content.startswith("WEBVTT") and "&lt;b&gt;" in content
    page.get_by_role("button", name="Use text").click()
    page.get_by_role("dialog").get_by_role("button", name=re.compile("Keep as a note|Send to Notes")).click()
    expect(page).to_have_url(re.compile("#/notes"))


def test_the_window_for_subtitles_can_make_them(open_page: OpenPage, clips: Path) -> None:
    page = open_page("#/gallery", **DESKTOP)
    from_gallery(page, "clip one")
    ready(page)
    page.get_by_role("group", name="Video").get_by_role("button", name="Subtitles").click()
    page.get_by_role("dialog").get_by_role("button", name="Make them from speech").click()
    page.get_by_role("dialog", name="Write down what is said").get_by_role("button", name="Start").click()
    expect(page.locator(".subtitle-lines")).to_have_text(re.compile("^Hello"), timeout=30_000)


def test_it_is_stopped_and_found_again_after_loading(open_page: OpenPage, clips: Path) -> None:
    page = open_page("#/gallery", **DESKTOP)
    from_gallery(page, "clip one")
    ready(page)
    section(page, "Speech")
    page.get_by_role("button", name="Write down what is said").click()
    page.get_by_role("dialog").get_by_role("button", name="Start").click()
    panel = page.locator(".ed-panel")
    panel.get_by_role("button", name="Stop").click()
    expect(panel.get_by_role("button", name="Write down what is said")).to_be_visible(timeout=20_000)
    panel.get_by_role("button", name="Write down what is said").click()
    page.get_by_role("dialog").get_by_role("button", name="Start").click()
    expect(panel.get_by_role("button", name="Stop")).to_be_visible()
    page.reload()
    section(page, "Speech")
    expect(page.get_by_role("list", name="What is said").get_by_role("listitem")).to_have_count(
        2, timeout=30_000
    )


def test_a_silent_video_has_no_section_for_speech(open_page: OpenPage, clips: Path) -> None:
    page = open_page("#/gallery", **DESKTOP)
    from_gallery(page, "clip two")
    ready(page)
    expect(page.get_by_role("group", name="Tools").get_by_role("button", name="Speech")).to_be_hidden()


@SIZES
def test_a_long_sound_is_shown_in_pages(open_page: OpenPage, filled: Any, tmp_path: Path, size: dict[str, Any], monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:  # fmt: skip
    use_tools(filled)
    pretend_speech(
        monkeypatch, tuple(Cue(at * 100, at * 100 + 90, f"Sentence number {at}") for at in range(50))
    )
    film(tmp_path / "media" / "talk one.m4a", "-vn", "-c:a", "aac", seconds=6)
    page = open_page("#/gallery", **size)
    sounds_from_gallery(page, "talk one")
    section(page, "Speech")
    page.get_by_role("button", name="Write down what is said").click()
    page.get_by_role("dialog").get_by_role("button", name="Start").click()
    entries = page.get_by_role("list", name="What is said").get_by_role("listitem")
    expect(entries).to_have_count(20, timeout=30_000)
    later, earlier = (page.get_by_role("button", name=f"{name} lines") for name in ("Later", "Earlier"))
    expect(earlier).to_be_disabled()
    later.click()
    look(page, f"speech-sound-{request.node.callspec.id}")
    later.click()
    expect(entries).to_have_count(10)
    expect(earlier).to_be_focused()  # The other one cannot be used any more.
    expect(page.get_by_text("Page 3 of 3")).to_be_visible()
    expect(page.get_by_role("button", name="Save subtitles")).to_have_count(0)


def test_speech_with_nothing_but_a_gamepad(open_page: OpenPage, clips: Path) -> None:
    page = open_page("#/gallery", **DESKTOP)
    page.context.add_init_script(FAKE_PAD)
    from_gallery(page, "clip one")
    page.reload()
    ready(page)
    pad = Pad(page)
    pad.go_to("Trim", ("DOWN", "RIGHT", "UP"))
    pad.press("RB", "RB", "RB", "RB")
    assert pad.focused() == "Speech"
    pad.go_to("Write down what is said")
    pad.press("A")
    pad.go_to("Start")
    pad.press("A")
    expect(page.get_by_role("list", name="What is said").get_by_role("listitem")).to_have_count(
        2, timeout=30_000
    )
    pad.go_to("second sentence")
    pad.press("A")
    expect(page.locator(".subtitle-lines")).to_have_text("This is the second sentence.")
    assert "second" in pad.focused()
    pad.press("RIGHT")
    assert pad.focused() == "Correct: 0:02.5"
    pad.press("A")
    expect(page.get_by_role("dialog", name="Correct the text")).to_be_visible()
    pad.press("B")
    expect(page.get_by_role("dialog", name="Correct the text")).to_be_hidden()
