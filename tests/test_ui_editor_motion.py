# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Editing moving pictures in a real browser."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from tests.animations import drawn, moving, pictures_in
from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.files import picture
from tests.helpers import wait_for
from tests.tools import film, needs_tools, use_tools
from veil.app import Application
from veil.core.binaries import Binaries

expect = playwright.expect
DESKTOP = {"viewport": {"width": 1280, "height": 800}}
NARROW = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
ZOOMED = {"viewport": {"width": 640, "height": 400}}  # A laptop at 200 %.
SIZES = pytest.mark.parametrize("size", [DESKTOP, NARROW, ZOOMED], ids=["desktop", "narrow", "zoomed"])
SECTIONS = ("Frames", "Speed", "Crop", "Adjust", "Effects", "Export")


@pytest.fixture
def media(filled: Application, tmp_path: Path) -> Path:
    folder = tmp_path / "media"
    frames = drawn(size=(300, 200), clear=False)
    (folder / "zz party.gif").write_bytes(moving("GIF", frames, [100] * len(frames)))
    for number, name in enumerate(("one", "two", "three")):
        (folder / f"zz photo {name}.png").write_bytes(picture(number + 90, 300, 200))
    return folder


def look(page: Any, name: str) -> None:
    if folder := os.environ.get("VEIL_SCREENS"):
        page.wait_for_timeout(500)
        page.screenshot(path=Path(folder) / f"{name}.png", full_page=True)
    assert page.evaluate(CHECK_DESIGN) == [], name


def choose(page: Any, *names: str) -> None:
    """Choose files in the Editor itself."""
    page.goto(page.url.split("#")[0] + "#/editor")
    page.get_by_role("button", name=re.compile("Gallery")).first.click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("searchbox").fill("zz")
    for name in names:
        dialog.get_by_role("button", name=re.compile(name)).click()
    dialog.get_by_role("button", name=re.compile("^Choose|^Use")).click()


def ready(page: Any, count: int) -> None:
    expect(page.locator(".ed-time").first).to_have_text(
        f"1 of {count:,}" if count >= 1000 else re.compile(f"of {count}$"), timeout=20_000
    )
    expect(page.locator(".ed-picture > canvas").first).to_be_visible(timeout=20_000)


def press(page: Any, name: str) -> None:
    page.get_by_role("button", name=name, exact=True).locator("visible=true").click()


def section(page: Any, name: str) -> None:
    page.get_by_role("group", name="Tools").get_by_role("button", name=name, exact=True).click()


def cell(page: Any, number: int) -> Any:
    return page.get_by_role("group", name="Frames", exact=True).get_by_role("button", name=re.compile(f"^Frame {number},"))  # fmt: skip


@pytest.mark.parametrize("theme", ["light", "dark"])
@SIZES
def test_every_tool_fits_and_is_in_line(open_page: OpenPage, media: Path, size: dict[str, Any], theme: str, request: pytest.FixtureRequest) -> None:  # fmt: skip
    page = open_page("#/editor", color_scheme=theme, **size)
    choose(page, "zz party")
    look(page, f"motion-{request.node.callspec.id}-files")
    press(page, "Edit moving picture")
    ready(page, 10)
    row = page.locator(".ed-tabs")
    assert row.evaluate("row => row.scrollWidth - row.clientWidth") <= 0
    for name in SECTIONS:
        section(page, name)
        for line in page.locator(".ed-panel summary").locator("visible=true").all():
            line.click()
        look(page, f"motion-{request.node.callspec.id}-{name}")
    section(page, "Frames")
    press(page, "Choose several frames")
    look(page, f"motion-{request.node.callspec.id}-several")


@pytest.mark.parametrize("theme", ["Light", "Midnight", "own"])
@SIZES
def test_every_tool_is_readable_with_more_contrast_and_other_colours(open_page: OpenPage, media: Path, size: dict[str, Any], theme: str, request: pytest.FixtureRequest) -> None:  # fmt: skip
    page = open_page("#/settings/general", **size)
    if theme == "own":
        page.get_by_role("button", name="Make your own theme").click()
        page.get_by_label("Name", exact=True).fill("Plum")
        page.locator("summary", has_text="Fine-tune").click()
        page.locator("summary", has=page.locator("strong", has_text="Background")).click()
        page.get_by_label("Background as a number").fill("#3b1f4a")
        page.get_by_label("Background as a number").press("Tab")
        page.get_by_role("button", name="Save theme", exact=True).click()
        expect(page.get_by_role("button", name="Plum", exact=True)).to_be_visible()
        expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    else:
        page.get_by_role("button", name=theme, exact=True).click()
        page.get_by_role("group", name="Contrast").get_by_role("button", name="High", exact=True).click()
    for file, edit in (("zz party", "Edit moving picture"), ("zz photo one", "Edit picture")):
        choose(page, file)
        press(page, edit)
        expect(page.locator(".ed-picture > canvas").first).to_be_visible(timeout=20_000)
        tools = page.get_by_role("group", name="Tools").get_by_role("button")
        for name in [tool.inner_text().strip() for tool in tools.all()]:
            section(page, name)
            closed = page.locator(".ed-panel details:not([open]) > summary").locator("visible=true")
            while closed.count():
                closed.first.click()
            look(page, f"contrast-{request.node.callspec.id}-{edit[5:11]}-{name}")
        page.goto(page.url.split("#")[0] + "#/editor")
        press(page, "Remove all") if page.get_by_role("button", name="Remove all").is_visible() else page.get_by_role("button", name=re.compile("^Remove zz")).click()  # fmt: skip


def test_frames_are_changed_undone_and_exported(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/editor", **DESKTOP)
    choose(page, "zz party")
    press(page, "Edit moving picture")
    ready(page, 10)
    before = (media / "zz party.gif").read_bytes()
    cell(page, 3).click()
    expect(page.locator(".ed-time").first).to_have_text("3 of 10")
    press(page, "Delete")
    ready(page, 9)
    press(page, "Duplicate")
    ready(page, 10)
    press(page, "Undo")
    ready(page, 9)
    # Several at once: 2, 3 and 4 go one place to the end.
    press(page, "Choose several frames")
    cell(page, 2).click()
    cell(page, 3).click()  # It was chosen from the beginning.
    cell(page, 3).click()
    cell(page, 4).click(modifiers=["Shift"])
    expect(page.get_by_text("s. 3 chosen")).to_be_visible()
    press(page, "Later")
    expect(cell(page, 3)).to_have_attribute("aria-pressed", "true")
    expect(cell(page, 5)).to_have_attribute("aria-pressed", "true")
    expect(cell(page, 2)).to_have_attribute("aria-pressed", "false")
    section(page, "Speed")
    expect(page.get_by_text("Times count for the 3 chosen frames.")).to_be_visible()
    page.get_by_role("spinbutton", name="Seconds for each frame").fill("0.5")
    expect(cell(page, 4)).to_have_accessible_name(re.compile("0.5 s"))
    press(page, "Backwards")
    press(page, "Twice")
    section(page, "Crop")
    press(page, "Turn right")
    section(page, "Export")
    page.get_by_role("button", name=re.compile("^WebP")).click()
    page.locator(".ed-panel").get_by_role("button", name="Export", exact=True).last.click()
    expect(page.get_by_text("Finished", exact=True)).to_be_visible(timeout=30_000)
    frames, times = pictures_in(media / "Edited" / "zz party.webp")
    assert {frame.size for frame in frames} == {(200, 300)}
    assert times == [100, 100, 100, 100, 500, 500, 500, 100, 100]
    assert (media / "zz party.gif").read_bytes() == before
    press(page, "Keep editing")
    ready(page, 9)
    page.reload()  # Nothing is lost.
    ready(page, 9)


def test_it_plays_and_stops(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/editor", **DESKTOP)
    choose(page, "zz party")
    press(page, "Edit moving picture")
    ready(page, 10)
    seen: set[str] = set()
    press(page, "Play")
    wait_for(lambda: seen.add(page.locator(".ed-time").first.inner_text()) or len(seen) > 5, 20)  # type: ignore[func-returns-value]  # fmt: skip
    expect(page.locator("canvas.ed-moving")).to_be_visible()
    press(page, "Pause")
    expect(page.locator("canvas.ed-moving")).to_have_count(0)
    place = page.locator(".ed-time").first.inner_text()
    page.wait_for_timeout(500)
    assert page.locator(".ed-time").first.inner_text() == place
    # A picture that plays once ends with its last frame.
    section(page, "Speed")
    press(page, "Once")
    press(page, "Play")
    expect(page.locator(".ed-time").first).to_have_text("10 of 10", timeout=20_000)
    expect(page.get_by_role("button", name="Play", exact=True)).to_be_visible()
    # Before shows the original, and leaving the page ends everything.
    section(page, "Adjust")
    press(page, "Before")
    expect(page.locator(".ed-stage > .ed-badge")).to_be_visible()


def test_photos_become_a_moving_picture(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/editor", **DESKTOP)
    choose(page, "photo one", "photo two")
    expect(page.get_by_role("button", name="Edit 2 pictures")).to_be_visible()
    press(page, "Make them move")
    ready(page, 2)
    press(page, "Add pictures")
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("button", name=re.compile("Gallery")).first.click()
    inner = page.get_by_role("dialog").last
    inner.get_by_role("searchbox").fill("zz")
    inner.get_by_role("button", name=re.compile("photo three")).click()
    inner.get_by_role("button", name=re.compile("^Choose|^Use")).click()
    press(page, "Add these pictures")
    ready(page, 3)
    section(page, "Export")
    page.locator(".ed-panel").get_by_role("button", name="Export", exact=True).last.click()
    expect(page.get_by_text("Finished", exact=True)).to_be_visible(timeout=30_000)
    (made,) = (media / "Edited").iterdir()
    frames, times = pictures_in(made)
    assert len(frames) == 3 and times == [500] * 3 and frames[0].size == (300, 200)


def test_a_moving_picture_of_another_tool_opens_here(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/gallery", **DESKTOP)
    page.get_by_role("searchbox").fill("party")
    expect(page.get_by_text("1 file", exact=True)).to_be_visible()
    page.get_by_role("button", name=re.compile("zz party.gif")).click()
    page.get_by_role("dialog").get_by_role("button", name=re.compile("another tool")).click()
    page.get_by_role("dialog").last.get_by_role("button", name=re.compile("^Edit")).click()
    ready(page, 10)
    assert page.url.endswith("#/editor/moving")


@needs_tools
def test_a_part_of_a_video_becomes_a_moving_picture(open_page: OpenPage, filled: Application, media: Path) -> None:  # fmt: skip
    use_tools(filled)
    film(media / "zz clip.mp4", seconds=2)
    page = open_page("#/editor", **DESKTOP)
    choose(page, "zz clip")
    press(page, "Edit video")
    expect(page.locator(".ed-time").first).to_have_text(re.compile("of 0:02"), timeout=20_000)
    section(page, "Export")
    page.get_by_text("Make a moving picture", exact=True).click()
    page.get_by_role("group", name="Frames each second").get_by_role("button", name="10", exact=True).click()
    look(page, "motion-reel")
    press(page, "Take the frames")
    page.wait_for_url("**/#/editor/moving", timeout=30_000)
    expect(page.locator(".ed-time").first).to_have_text(re.compile("of (19|20|21)$"), timeout=20_000)
    # Somebody who went somewhere else meanwhile stays there.
    page.get_by_role("button", name="Files", exact=True).click()
    press(page, "Edit video")
    expect(page.locator(".ed-time").first).to_have_text(re.compile("of 0:02"), timeout=20_000)
    page.get_by_role("button", name="Take the frames").evaluate(
        "button => { button.click(); location.hash = '#/'; }"
    )
    expect(page.get_by_text("The frames are ready in the Editor.")).to_be_visible(timeout=30_000)
    assert page.url.endswith("#/")


@needs_tools
def test_videos_do_not_ask_for_the_program_for_speech(open_page: OpenPage, filled: Application, media: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    use_tools(filled)
    film(media / "zz clip.mp4", seconds=1)
    public = Binaries.public
    monkeypatch.setattr(Binaries, "public", lambda self, needed_by: [{**item, "state": "missing"} if str(item["id"]).startswith("whisper") else item for item in public(self, needed_by)])  # fmt: skip
    page = open_page("#/editor", **DESKTOP)
    choose(page, "zz clip")
    press(page, "Edit video")
    expect(page.locator(".ed-time").first).to_have_text(re.compile("of 0:01"), timeout=20_000)
    expect(page.get_by_text("One step to set up")).to_have_count(0)


def test_only_films_need_a_program(open_page: OpenPage, media: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    public = Binaries.public
    monkeypatch.setattr(Binaries, "public", lambda self, needed_by: [{**item, "state": "missing"} for item in public(self, needed_by)])  # fmt: skip
    page = open_page("#/editor", **DESKTOP)
    choose(page, "zz party")
    press(page, "Edit moving picture")
    ready(page, 10)
    section(page, "Export")
    note = page.get_by_text("MP4 and WebM need FFmpeg")
    expect(note).to_have_count(0)
    page.get_by_role("button", name=re.compile("^MP4")).click()
    expect(note).to_be_visible()
    look(page, "motion-program")
    page.get_by_role("button", name=re.compile("^GIF")).click()
    expect(note).to_have_count(0)


def test_everything_with_a_gamepad(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/editor", **DESKTOP)
    page.context.add_init_script(FAKE_PAD)
    choose(page, "zz party")
    press(page, "Edit moving picture")
    ready(page, 10)
    page.reload()
    ready(page, 10)
    pad = Pad(page)
    pad.walk_to("Frame 1, 0.1 s")
    for _ in range(3):
        pad.press("RIGHT")
    expect(page.locator(".ed-time").first).to_have_text("4 of 10")
    pad.press("RB")
    expect(page.locator(".ed-time").first).to_have_text("5 of 10")
    pad.walk_to("Delete")
    pad.press("A")
    ready(page, 9)
    pad.press("RB")
    expect(page.locator('[data-section="speed"]')).to_have_attribute("aria-pressed", "true")
    pad.walk_to("Backwards")
    pad.press("A")
    pad.press("Y")
    pad.press("Y")
    ready(page, 10)


def test_a_thousand_frames_are_quick(open_page: OpenPage, media: Path) -> None:
    frames = [Image.new("RGBA", (40, 30), (at % 256, at // 256 * 60, 90, 255)) for at in range(1000)]
    (media / "zz long.webp").write_bytes(moving("WEBP", frames, [50] * 1000))
    page = open_page("#/editor", **DESKTOP)
    choose(page, "zz long")
    press(page, "Edit moving picture")
    ready(page, 1000)
    assert page.locator(".ed-cell-frame").count() < 40
    press(page, "One frame back")
    expect(page.locator(".ed-time").first).to_have_text("1,000 of 1,000")
    expect(cell(page, 1000)).to_be_in_viewport()
