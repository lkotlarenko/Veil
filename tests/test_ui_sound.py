# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Editing sound in a real browser: with a mouse, with fingers, with keys, and with nothing but a gamepad."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.browser import (  # type: ignore[attr-defined]
    CHECK_DESIGN,
    FAKE_PAD,
    OpenPage,
    Pad,
    playwright,
)
from tests.helpers import wait_for
from tests.test_sounds import Heard, tone
from tests.test_ui_editor import unfold
from tests.test_ui_film import handle
from tests.tools import needs_tools, use_tools
from veil.app import Application

pytestmark = needs_tools
expect = playwright.expect
DESKTOP = {"viewport": {"width": 1280, "height": 800}}
PHONE = {"viewport": {"width": 360, "height": 740}, "has_touch": True, "is_mobile": True}
SMALL_PHONE = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
STATE = "() => JSON.parse(sessionStorage.getItem('veil.editor.sound')).state"
# Three words, each followed by a pause.
TALK = "aevalsrc='if(between(mod(t,2),0.5,1.3),0.5*sin(2*PI*220*t),0)+0.002*(random(0)*2-1)':d=6"


@pytest.fixture
def talks(filled: Application, tmp_path: Path) -> Path:
    use_tools(filled)
    media = tmp_path / "media"
    tone(media / "talk one.wav", "-metadata", "title=First talk", source=TALK)
    tone(media / "talk two.mp3", source="sine=frequency=700:duration=2")
    return media


def from_gallery(page: Any, *names: str) -> None:
    page.get_by_role("button", name="Sort and filter").click()
    page.get_by_role("dialog").get_by_role("button", name="Sound", exact=True).click()
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Select", exact=True).click()
    for name in names:
        page.get_by_role("button", name=re.compile(f"^{name}")).click()
    page.get_by_role("button", name="Use in another tool").click()
    page.get_by_role("dialog").get_by_role("button", name="Edit").click()
    ready(page)


def ready(page: Any) -> None:
    """The sound was read, so its picture is drawn."""
    expect(page.get_by_role("slider", name="Position in the sound")).to_be_visible(timeout=20_000)
    expect(page.locator(".ed-wave[aria-busy=false]")).to_be_visible(timeout=20_000)


def section(page: Any, name: str) -> None:
    page.get_by_role("group", name="Tools").get_by_role("button", name=name, exact=True).click()


def state(page: Any) -> dict[str, Any]:
    found: dict[str, Any] = page.evaluate(STATE)
    return found


def cuts(page: Any) -> list[tuple[float, float]]:
    return [(round(part["from"], 2), round(part["to"], 2)) for part in state(page)["parts"]]


def go_to(page: Any, seconds: float, length: float) -> None:
    box = page.locator(".ed-wave .ed-track").bounding_box()
    page.mouse.click(box["x"] + box["width"] * seconds / length, box["y"] + 20)


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [DESKTOP, PHONE, SMALL_PHONE], ids=["desktop", "phone", "small"])
def test_a_sound_goes_from_the_gallery_through_the_editor_and_back(
    open_page: OpenPage, talks: Path, theme: str, size: dict[str, Any]
) -> None:
    before = {path.name: path.read_bytes() for path in talks.glob("talk*")}
    page = open_page("#/gallery", color_scheme=theme, **size)

    def check(place: str) -> None:
        assert page.evaluate(CHECK_DESIGN) == [], place

    from_gallery(page, "talk one")
    expect(page.get_by_role("heading", name="talk one.wav")).to_be_visible()
    check("trim")
    # Cut out the word in the middle.
    for seconds in (2, 4):
        go_to(page, seconds, 6)
        page.get_by_role("button", name="Split here").click()
    row = page.get_by_role("group", name="Parts")
    expect(row.get_by_role("button")).to_have_count(3)
    row.get_by_role("button").nth(1).click()
    page.get_by_role("button", name="Delete this part").click()
    expect(row.get_by_role("button")).to_have_count(2)
    ends = [end for cut in cuts(page) for end in cut]
    assert ends == pytest.approx([0, 2, 4, 6], abs=0.06)

    section(page, "Clean up")
    page.get_by_role("switch", name="Remove background noise").check()
    expect(page.get_by_role("slider", name="Strength")).to_be_visible()
    unfold(page, "Mains hum")
    page.get_by_role("button", name="50 Hz").click()
    check("clean up")
    section(page, "Sound")
    page.get_by_role("button", name="Voice clarity").click()
    page.get_by_role("button", name="Podcast").click()
    unfold(page, "Custom equalizer")
    unfold(page, "Fades and channels")
    expect(page.get_by_role("slider", name="6 kHz")).to_have_value("3")
    page.get_by_role("button", name="Mono").click()
    check("sound")
    page.reload()  # Nothing is lost.
    ready(page)
    expect(row.get_by_role("button")).to_have_count(2)
    look = state(page)["look"]
    assert (look["noise"], look["hum"], look["loudness"], look["mono"]) == (50, 50, "voice", True)

    section(page, "Export")
    unfold(page, "Details inside the file")
    expect(page.get_by_role("textbox", name="Title")).to_have_value("First talk")
    page.get_by_role("textbox", name="Artist").fill("Somebody")
    expect(page.get_by_text(re.compile(r"^About 0:04 · "))).to_be_visible()
    check("export")
    page.get_by_role("button", name="Export sound").click()
    expect(page.get_by_role("heading", name="Finished")).to_be_visible(timeout=40_000)
    check("finished")
    (result,) = (talks / "Edited").iterdir()
    heard = Heard(result)
    assert result.name == "talk one.mp3" and heard.channels == 1 and abs(heard.seconds - 4) < 0.15
    data = result.read_bytes()
    assert b"First talk" in data or "First talk".encode("utf-16-le") in data
    assert {path.name: path.read_bytes() for path in talks.glob("talk*")} == before
    page.get_by_role("button", name="Keep editing").click()
    expect(row.get_by_role("button")).to_have_count(2)


def test_silence_is_cut_out_with_one_press(open_page: OpenPage, talks: Path) -> None:
    page = open_page("#/gallery")
    from_gallery(page, "talk one")
    section(page, "Clean up")
    page.get_by_role("button", name="At the ends").click()
    ((start, end),) = cuts(page)
    assert start == pytest.approx(0.38, abs=0.06) and end == pytest.approx(5.42, abs=0.06)
    page.get_by_role("button", name="Undo", exact=True).click()
    page.get_by_role("button", name="Everywhere").click()
    expect(page.locator(".toast").last).to_contain_text("of silence cut out")
    found = cuts(page)
    assert len(found) == 3
    for number, (start, end) in enumerate(found):
        assert start == pytest.approx(number * 2 + 0.38, abs=0.06) and end == pytest.approx(number * 2 + 1.42, abs=0.06)  # fmt: skip
    page.get_by_role("button", name="Everywhere").click()
    expect(page.locator(".toast").last).to_have_text("No silence was found.")
    page.get_by_role("button", name="Undo", exact=True).click()
    assert cuts(page) == [(0, 6)]


def test_playing_jumps_over_what_was_cut_out_and_repeats(open_page: OpenPage, talks: Path) -> None:
    page = open_page("#/gallery")
    from_gallery(page, "talk one")
    for at in (1, 5):
        go_to(page, at, 6)
        page.get_by_role("button", name="Split here").click()
    row = page.get_by_role("group", name="Parts")
    row.get_by_role("button").nth(1).click()
    page.get_by_role("button", name="Delete this part").click()
    section(page, "Sound")
    page.get_by_role("button", name="Bass boost").click()  # The browser plays this by itself.
    page.evaluate(
        "() => { window.seen = []; const audio = document.querySelector('.ed-sound audio'); setInterval(() => seen.push(audio.currentTime), 20); }"
    )
    row.get_by_role("button").nth(0).click()
    page.get_by_role("button", name="Play", exact=True).click()
    expect(page.locator(".ed-time")).to_have_text(re.compile(r"^0:02\.0 of 0:02\.0$"), timeout=10_000)
    expect(page.get_by_role("button", name="Play", exact=True)).to_be_visible()
    seen = page.evaluate("() => seen")
    assert not [at for at in seen if 1.15 < at < 4.9] and max(seen) > 5.8
    page.get_by_role("button", name="Repeat this part").click()
    row.get_by_role("button").nth(0).click()
    page.evaluate("() => { seen.length = 0; }")
    page.get_by_role("button", name="Play", exact=True).click()
    page.wait_for_function(
        "() => seen.some((at, index) => index && at < 0.5 && seen[index - 1] > 0.8)", timeout=8000
    )
    page.get_by_role("button", name="Pause", exact=True).click()


def test_changes_can_be_heard_before_the_export(open_page: OpenPage, talks: Path) -> None:
    page = open_page("#/gallery")
    from_gallery(page, "talk one")
    section(page, "Clean up")
    page.get_by_role("switch", name="Remove background noise").check()
    with page.expect_response(re.compile("sounds/heard")) as answer:
        page.get_by_role("button", name="Preview with all changes").click()
    assert answer.value.status in {200, 206}
    expect(page.get_by_role("button", name="Stop", exact=True)).to_be_visible()
    page.get_by_role("slider", name="Strength").fill("80")  # What is heard would be wrong now.
    expect(page.get_by_role("button", name="Preview with all changes")).to_be_visible()
    assert not (talks / "Edited").exists()


def test_the_picture_of_a_sound_follows_zoom_and_theme(open_page: OpenPage, talks: Path) -> None:
    page = open_page("#/gallery", color_scheme="light")
    from_gallery(page, "talk one")
    colours = """() => { const canvas = document.querySelector('.ed-wave canvas'); const copy = new OffscreenCanvas(canvas.width, canvas.height).getContext('2d', { willReadFrequently: true }); copy.drawImage(canvas, 0, 0);
      const data = copy.getImageData(0, 0, canvas.width, canvas.height).data;
      const seen = {}; for (let at = 0; at < data.length; at += 4) if (data[at + 3] === 255) { const key = [data[at], data[at + 1], data[at + 2]].join(','); seen[key] = (seen[key] || 0) + 1; }
      return seen; }"""
    page.wait_for_function(
        f"() => Object.keys(({colours})()).length > 0"
    )  # It is drawn once the sound was read.
    light = page.evaluate(colours)
    page.emulate_media(color_scheme="dark")
    wait_for(lambda: page.wait_for_timeout(20) or ((found := page.evaluate(colours)) and not set(light) & set(found)))  # fmt: skip
    track = page.locator(".ed-wave .ed-track")
    width = track.bounding_box()["width"]
    for _ in range(2):
        page.get_by_role("button", name="Show less, but larger").click()
    assert track.bounding_box()["width"] > width * 3.5
    go_to_middle = page.locator(".ed-wave-scroll").bounding_box()
    page.mouse.click(go_to_middle["x"] + go_to_middle["width"] / 2, go_to_middle["y"] + 20)
    at = float(page.get_by_role("slider", name="Position in the sound").get_attribute("aria-valuenow"))
    page.get_by_role("slider", name="End of this part").focus()
    page.keyboard.press("ArrowLeft")
    assert cuts(page)[0][1] == pytest.approx(5.95, abs=0.01) and 0 < at < 3
    for _ in range(2):
        page.get_by_role("button", name="Show more", exact=True).click()
    assert track.bounding_box()["width"] == pytest.approx(width, abs=2)
    expect(page.get_by_role("button", name="Show more", exact=True)).to_be_disabled()


def test_sounds_are_added_and_joined(open_page: OpenPage, talks: Path) -> None:
    page = open_page("#/gallery")
    from_gallery(page, "talk two")
    page.get_by_role("button", name="Add sounds").click()
    dialog = page.get_by_role("dialog", name="Add sounds")
    dialog.get_by_role("button", name="From Gallery").click()
    page.get_by_role("button", name=re.compile("^talk one")).click()
    page.get_by_role("button", name="Use 1 file").click()
    dialog.get_by_role("button", name="Add these sounds").click()
    expect(page.get_by_role("group", name="Parts").get_by_role("button")).to_have_count(2)
    expect(page.get_by_role("heading", name="2 sounds")).to_be_visible()
    section(page, "Export")
    page.get_by_role("button", name=re.compile("^FLAC")).click()
    page.get_by_role("button", name="Export sound").click()
    expect(page.get_by_role("heading", name="Finished")).to_be_visible(timeout=40_000)
    heard = Heard(talks / "Edited" / "talk two.flac")
    assert abs(heard.seconds - 8) < 0.1 and abs(heard.pitch(0.5, 1.5) - 700) < 5


def test_a_file_that_is_chosen_while_the_page_loads_stays(open_page: OpenPage, filled: Application) -> None:
    """The page shows its field at once, but asks for more before it is ready."""
    page = open_page("#/gallery")
    waiting: list[Any] = []
    page.route("**/api/addons/editor/motion/options", waiting.append)
    page.evaluate("location.hash = '#/editor'")
    chooser = page.locator("input[type=file]").first
    chooser.wait_for(state="attached")
    wait_for_page(page, lambda: bool(waiting))
    chooser.set_input_files({"name": "early.mp3", "mimeType": "audio/mpeg", "buffer": b"ID3\x04" + b"\x01\xfe" * 900})  # fmt: skip
    expect(page.get_by_text("early.mp3", exact=True)).to_be_visible()
    waiting[0].continue_()
    expect(page.get_by_role("button", name="Edit sound")).to_be_visible()
    expect(page.get_by_text("early.mp3", exact=True)).to_be_visible()


def wait_for_page(page: Any, done: Callable[[], bool]) -> None:
    """Wait for something here that the browser causes. The page has to go on meanwhile."""
    for _ in range(200):
        if done():
            return
        page.wait_for_timeout(50)
    raise AssertionError("Nothing happened.")


def test_a_damaged_sound_is_explained(open_page: OpenPage, filled: Application, talks: Path) -> None:
    page = open_page("#/editor", expect="Failed to load resource")
    chooser = page.locator("input[type=file]").first
    chooser.set_input_files({"name": "broken.mp3", "mimeType": "audio/mpeg", "buffer": b"ID3\x04" + b"\x01\xfe" * 900})  # fmt: skip
    page.get_by_role("button", name="Edit sound").click()
    expect(page.locator(".toast").last).to_contain_text("could not be read")
    expect(page.get_by_role("heading", name="Editor", exact=True)).to_be_visible()


def test_nothing_but_a_gamepad(open_page: OpenPage, talks: Path) -> None:
    page = open_page("#/gallery")
    from_gallery(page, "talk one")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    ready(page)
    pad = Pad(page)
    pad.walk_to("Split here")
    pad.press(*["RT"] * 6)
    pad.press("A")
    assert len(cuts(page)) == 2 and cuts(page)[0][1] == pytest.approx(0.3, abs=0.02)
    pad.press("Y")  # Undo.
    assert cuts(page) == [(0, 6)]
    pad.go_to("End of this part", ("LEFT",))
    handle(pad, "Beginning of this part")
    pad.press("RIGHT", "RIGHT")
    handle(pad, "End of this part")
    pad.press("LEFT")
    ((start, end),) = cuts(page)
    assert start == pytest.approx(0.1, abs=0.01) and end == pytest.approx(5.95, abs=0.01)
    pad.press("X")
    expect(page.get_by_role("button", name="Before", exact=True)).to_have_attribute("aria-pressed", "true")
    pad.press("X", "UP")  # Away from the handle, where left and right would move it.
    pad.walk_to("Trim")
    pad.press("RB")
    pad.walk_to("Remove background noise")
    pad.press("A")
    assert state(page)["look"]["noise"] == 50
    pad.walk_to("Everywhere")
    pad.press("A")
    assert len(cuts(page)) == 3
    pad.walk_to("Export")
    pad.press("A")
    pad.walk_to("Export sound")
    pad.press("A")
    expect(page.get_by_role("heading", name="Finished")).to_be_visible(timeout=40_000)
