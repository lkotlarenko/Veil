# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Cleaning the sound of a video in the browser, with the same tools as for sound."""

# ruff: noqa: F811 - fixtures
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad
from tests.test_ui_editor import unfold
from tests.test_ui_editor_looks import ONE_LINE
from tests.test_ui_film import DESKTOP, clips, expect, from_gallery, parts, ready, section  # noqa: F401
from tests.tools import needs_tools

pytestmark = needs_tools
NARROW = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
LOOK = "() => JSON.parse(sessionStorage.getItem('veil.editor.film')).look"
# Learns which filters the browser really uses.
WATCH = """() => { window.used = [];
  const Real = window.BiquadFilterNode;
  window.BiquadFilterNode = class extends Real { constructor(context, options) { super(context, options); used.push([options.type, options.frequency]); } };
  const Gain = window.GainNode;
  window.GainNode = class extends Gain { constructor(context, options) { super(context, options); used.push(['gain', options.gain]); } };
  const Context = window.AudioContext;
  window.AudioContext = class extends Context { constructor() { super(); used.push(['context', 0]); } }; }"""


def look(page: Any) -> dict[str, Any]:
    found: dict[str, Any] = page.evaluate(LOOK)
    return found


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [DESKTOP, NARROW], ids=["desktop", "narrow"])
def test_the_sound_of_a_film_is_cleaned_while_cutting(
    open_page: OpenPage, clips: Path, theme: str, size: dict[str, Any]
) -> None:
    page = open_page("#/gallery", color_scheme=theme, **size)
    from_gallery(page, "clip one", "clip two")

    def check(place: str) -> None:
        if folder := os.environ.get("SHOTS"):
            page.wait_for_timeout(300)
            page.screenshot(
                path=Path(folder) / f"film-{theme}-{size['viewport']['width']}-{place}.png", full_page=True
            )
        assert page.evaluate(CHECK_DESIGN) == [], place

    section(page, "Clean up")
    expect(page.get_by_text("Changes count for")).to_be_hidden()  # It is always about the whole film.
    check("clean")
    # On the smallest phones, “Clean up” has two lines, so that all tools stay in view.
    assert page.evaluate(ONE_LINE if size is DESKTOP else ONE_LINE.replace("1.8", "2.6"))
    assert page.locator(".ed-tabs").evaluate("row => row.scrollWidth <= row.clientWidth")
    page.get_by_role("switch", name="Remove background noise").check()
    page.get_by_role("switch", name="Remove rumble").check()
    unfold(page, "Hum of power lines")
    page.get_by_role("button", name="50 Hz").click()
    page.get_by_role("button", name="Podcast").click()
    page.get_by_role("button", name="Voice clarity").click()
    unfold(page, "Own equalizer")
    unfold(page, "Fades")
    check("everything")
    found = look(page)
    assert (found["noise"], found["low"], found["hum"], found["loudness"]) == (50, 80, 50, "voice")
    assert found["bands"][0] == -4
    page.reload()  # Nothing is lost.
    section(page, "Clean up")
    expect(page.get_by_role("switch", name="Remove rumble")).to_be_checked()
    assert look(page) == found
    page.get_by_role("button", name="Reset this section").click()
    assert look(page)["noise"] == 0 and look(page)["loudness"] == "off"
    page.get_by_role("button", name="Undo", exact=True).click()
    assert look(page) == found
    section(page, "Export")
    page.get_by_role("button", name="Export video").click()
    expect(page.get_by_role("heading", name="Finished")).to_be_visible(timeout=60_000)


def test_cleaning_is_heard_at_once_and_only_when_it_is_used(open_page: OpenPage, clips: Path) -> None:
    page = open_page("#/gallery")
    from_gallery(page, "clip one")
    ready(page)
    page.evaluate(WATCH)
    play = page.get_by_role("group", name="Video").get_by_role("button", name=re.compile("Play|Pause"))
    play.click()
    page.wait_for_function("() => document.querySelector('video').currentTime > 0.1")
    play.click()
    assert page.evaluate("() => used") == []  # The browser plays an unchanged video by itself.

    section(page, "Clean up")
    page.get_by_role("switch", name="Remove rumble").check()
    page.get_by_role("button", name="Bass boost").click()
    play.click()
    page.wait_for_function("() => used.some(([kind]) => kind === 'peaking')")
    used = page.evaluate("() => used")
    assert used.count(["context", 0]) == 1 and used.count(["highpass", 80]) >= 1
    assert ["peaking", 60] in used and ["peaking", 15000] not in used
    page.evaluate("() => { used.length = 0; }")
    page.get_by_role("button", name="Before", exact=True).click()
    page.wait_for_timeout(200)
    assert page.evaluate("() => used") == []  # Nothing is left in between.
    page.get_by_role("button", name="Before", exact=True).click()
    # Louder than the original can be heard, too.
    section(page, "Sound")
    page.get_by_role("slider", name="Volume").fill("200")
    page.wait_for_function("() => used.some(([kind, value]) => kind === 'gain' && value === 2)")
    play.click()

    # What the browser cannot do is made by Veil.
    section(page, "Clean up")
    page.get_by_role("switch", name="Remove background noise").check()
    with page.expect_response(re.compile("films/heard")) as answer:
        page.get_by_role("button", name="Listen with all changes").click()
    assert answer.value.status in {200, 206}
    expect(page.get_by_role("button", name="Stop", exact=True)).to_be_visible()
    page.get_by_role("slider", name="Strength").fill("80")  # What is heard would be wrong now.
    expect(page.get_by_role("button", name="Listen with all changes")).to_be_visible()


def test_a_silent_video_shows_nothing_for_sound(open_page: OpenPage, clips: Path) -> None:
    page = open_page("#/gallery")
    from_gallery(page, "clip two")
    tools = page.get_by_role("group", name="Tools")
    expect(tools.get_by_role("button")).to_have_count(4)
    expect(tools.get_by_role("button", name="Clean up")).to_be_hidden()
    section(page, "Sound")
    expect(page.get_by_text("This video has no sound.")).to_be_visible()


def test_work_of_the_version_before_is_still_there(open_page: OpenPage, clips: Path) -> None:
    page = open_page("#/gallery")
    from_gallery(page, "clip one")
    page.evaluate(
        "() => { const old = JSON.parse(sessionStorage.getItem('veil.editor.film')); delete old.look; delete old.tags; sessionStorage.setItem('veil.editor.film', JSON.stringify(old)); }"
    )
    page.reload()
    section(page, "Clean up")
    page.get_by_role("switch", name="Remove hiss").check()
    assert look(page)["high"] == 8000 and len(parts(page)) == 1


def test_cleaning_with_nothing_but_a_gamepad(open_page: OpenPage, clips: Path) -> None:
    page = open_page("#/gallery")
    from_gallery(page, "clip one")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    ready(page)
    pad = Pad(page)
    pad.go_to("Trim", ("DOWN", "RIGHT", "UP"))
    pad.press("RB", "RB", "RB")
    assert pad.focused() == "Clean up"
    pad.walk_to("Remove rumble")
    pad.press("A", "DOWN")
    expect(page.get_by_role("slider", name="Remove below")).to_be_focused()
    pad.press("RIGHT", "RT")
    assert 80 < look(page)["low"] <= 110
    pad.walk_to("Music")
    pad.press("A")
    assert look(page)["loudness"] == "music"
    pad.press("Y")
    assert look(page)["loudness"] == "off"
