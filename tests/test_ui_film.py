# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Editing videos in a real browser: with a mouse, with fingers, with keys, and with nothing but a gamepad."""

from __future__ import annotations

import re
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
from tests.test_films import VP9, bands
from tests.test_ui_editor import unfold
from tests.tools import film, needs_tools, use_tools
from veil.app import Application

pytestmark = needs_tools
expect = playwright.expect
DESKTOP = {"viewport": {"width": 1280, "height": 800}}
PHONE = {"viewport": {"width": 360, "height": 740}, "has_touch": True, "is_mobile": True}
PARTS = "() => JSON.parse(sessionStorage.getItem('veil.editor.film')).parts"


@pytest.fixture
def clips(filled: Application, tmp_path: Path) -> Path:
    use_tools(filled)
    media = tmp_path / "media"
    bands(media / "clip one.webm", *VP9, seconds=6, size="640x360")
    film(media / "clip two.webm", *VP9, seconds=3, size="360x640", sound=False)
    return media


def from_gallery(page: Any, *names: str) -> None:
    page.get_by_role("searchbox").fill("clip")
    page.get_by_role("button", name="Select", exact=True).click()
    for name in names:
        page.get_by_role("button", name=re.compile(f"^{name}")).click()
    page.get_by_role("button", name="Use in another tool").click()
    page.get_by_role("dialog").get_by_role("button", name="Edit").click()
    expect(page.get_by_role("group", name="Preview")).to_be_visible(timeout=20_000)


def section(page: Any, name: str) -> None:
    page.get_by_role("group", name="Tools").get_by_role("button", name=name, exact=True).click()


def parts(page: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = page.evaluate(PARTS)
    return found


def cuts(page: Any) -> list[tuple[float, float]]:
    return [(round(part["from"], 2), round(part["to"], 2)) for part in parts(page)]


def go_to(page: Any, seconds: float, length: float) -> None:
    box = page.locator(".ed-track").bounding_box()
    page.mouse.click(box["x"] + box["width"] * seconds / length, box["y"] + 8)


def ready(page: Any) -> None:
    page.wait_for_function(
        "() => { const v = document.querySelector('video'); return v && v.readyState > 1 && !v.seeking; }"
    )


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_a_film_goes_from_the_gallery_through_the_editor_and_back(
    open_page: OpenPage, clips: Path, theme: str, size: dict[str, Any]
) -> None:
    before = {path.name: path.read_bytes() for path in clips.glob("clip*")}
    page = open_page("#/gallery", color_scheme=theme, **size)

    def check(place: str) -> None:
        assert page.evaluate(CHECK_DESIGN) == [], place

    from_gallery(page, "clip one", "clip two")
    row = page.get_by_role("group", name="Parts")
    expect(row.get_by_role("button")).to_have_count(2)
    ready(page)
    check("cut")
    first, second = (0, 1) if parts(page)[0]["to"] > 5 else (1, 0)
    row.get_by_role("button").nth(first).click()

    # Cut out the middle: split twice and delete what is between.
    for seconds in (2, 4):
        go_to(page, seconds, 6)
        page.get_by_role("button", name="Split here").click()
    expect(row.get_by_role("button")).to_have_count(4)
    row.get_by_role("button").nth(first + 1).click()
    page.get_by_role("button", name="Delete this part").click()
    expect(row.get_by_role("button")).to_have_count(3)
    ends = cuts(page)[first] + cuts(page)[first + 1]
    assert ends[0] == 0 and ends[1] == pytest.approx(2, abs=0.05)
    assert ends[2] == pytest.approx(4, abs=0.05) and ends[3] == pytest.approx(6, abs=0.05)

    section(page, "Crop")
    page.get_by_role("button", name="16:9").click()
    check("shape")
    section(page, "Sound")
    page.get_by_role("button", name="2×", exact=True).click()
    check("sound")
    assert all(part["speed"] == 2 and part["ratio"] == [16, 9] for part in parts(page))
    page.reload()  # Nothing is lost.
    expect(row.get_by_role("button")).to_have_count(3)

    section(page, "Export")
    expect(page.get_by_text(re.compile(r"^About 0:0[34] · .* pixels$"))).to_be_visible()
    check("export")
    page.get_by_role("button", name="Export video").click()
    expect(page.get_by_role("heading", name="Finished")).to_be_visible(timeout=40_000)
    check("finished")
    (result,) = (clips / "Edited").iterdir()
    assert result.suffix == ".mp4" and result.stat().st_size > 1000
    assert {path.name: path.read_bytes() for path in clips.glob("clip*")} == before
    page.get_by_role("button", name="Keep editing").click()
    expect(row.get_by_role("button")).to_have_count(3)
    assert second in (0, 1)


def test_playing_jumps_over_what_was_cut_out(open_page: OpenPage, clips: Path) -> None:
    page = open_page("#/gallery")
    from_gallery(page, "clip one")
    ready(page)
    unfold(page, "Exact times and order")
    page.get_by_label("To", exact=True).fill("0:00.6")
    page.keyboard.press("Enter")
    assert cuts(page) == [(0, 0.6)]
    page.get_by_role("button", name="Undo", exact=True).click()
    for at in ("1", "5"):
        go_to(page, float(at), 6)
        page.get_by_role("button", name="Split here").click()
    page.get_by_role("group", name="Parts").get_by_role("button").nth(1).click()
    page.get_by_role("button", name="Delete this part").click()
    page.get_by_role("group", name="Parts").get_by_role("button").first.click()
    page.evaluate("""() => { const video = document.querySelector('video'); window.seen = [];
      const look = () => { if (!video.paused) seen.push(video.currentTime); requestAnimationFrame(look); }; look(); }""")
    page.get_by_role("button", name="Play", exact=True).click()
    expect(page.get_by_role("button", name="Pause", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name="Play", exact=True)).to_be_visible(timeout=15_000)
    seen = page.evaluate("() => seen")
    fault = page.evaluate(
        "() => { const video = document.querySelector('video'); return [video.error?.message, video.hidden]; }"
    )
    assert not [at for at in seen if 1.2 < at < 4.8] and max(seen) > 5.5 and min(seen) < 0.5, (
        seen[-5:],
        fault,
    )
    expect(page.locator(".ed-time")).to_have_text(re.compile(r"^0:0(1\.9|2\.0|2\.1) of 0:02\.\d$"))


def test_a_short_fault_does_not_end_the_video(open_page: OpenPage, clips: Path) -> None:
    """A phone may lose its Wi-Fi for a moment. A video that already played can be loaded again."""
    page = open_page("#/gallery")
    from_gallery(page, "clip one")
    ready(page)
    go_to(page, 2, 6)
    video = page.locator(".ed-plane video")
    fail = "() => document.querySelector('.ed-plane video').dispatchEvent(new Event('error'))"
    page.evaluate(fail)
    expect(video).to_be_visible()
    page.wait_for_function(
        "() => { const video = document.querySelector('.ed-plane video'); return video.readyState > 1 && Math.abs(video.currentTime - 2) < 0.1; }"
    )
    page.get_by_role("button", name="Play", exact=True).click()
    page.wait_for_function("() => document.querySelector('.ed-plane video').currentTime > 2.3")
    page.evaluate(fail)  # It goes on by itself.
    page.wait_for_function(
        "() => { const video = document.querySelector('.ed-plane video'); return !video.paused && video.currentTime > 2.6; }"
    )
    page.evaluate("() => { const video = document.querySelector('.ed-plane video'); video.load = () => {}; }")
    for _ in range(4):  # But it does not try for ever.
        page.evaluate(fail)
    expect(video).to_be_hidden()
    expect(page.get_by_text("This browser cannot play this video", exact=False)).to_be_visible()


def test_handles_undo_and_before(open_page: OpenPage, clips: Path) -> None:
    page = open_page("#/gallery")
    from_gallery(page, "clip one")
    ready(page)
    box = page.locator(".ed-track").bounding_box()
    start = page.get_by_role("slider", name="Beginning of this part")
    handle = start.bounding_box()
    page.mouse.move(handle["x"] + 5, handle["y"] + 20)
    page.mouse.down()
    page.mouse.move(handle["x"] + 5 + box["width"] / 3, handle["y"] + 20, steps=5)
    page.mouse.up()
    assert cuts(page)[0][0] == pytest.approx(2, abs=0.05)
    page.keyboard.press("ArrowRight")  # The handle has the focus, and moves by one picture.
    assert cuts(page)[0][0] == pytest.approx(2.04, abs=0.05)
    end = page.get_by_role("slider", name="End of this part")
    end.focus()
    page.keyboard.press("ArrowLeft")
    assert cuts(page)[0][1] == pytest.approx(5.96, abs=0.03)
    undo = page.get_by_role("button", name="Undo", exact=True)
    while undo.is_enabled():
        undo.click()
    assert cuts(page)[0][0] == 0
    section(page, "Crop")
    page.get_by_role("button", name="Turn right").click()
    page.get_by_role("button", name="Mirror").click()
    page.get_by_role("button", name="1:1").click()
    look = "() => document.querySelector('video').style.transform"
    assert "rotate(270deg) scaleX(-1)" in page.evaluate(look)
    page.get_by_role("button", name="Before", exact=True).click()
    assert "rotate(0deg) scaleX(1)" in page.evaluate(look)
    corner = page.get_by_role("button", name="Bottom right corner")
    page.get_by_role("button", name="Before", exact=True).click()
    corner.press("Enter")
    corner.press("ArrowLeft")
    frame = parts(page)[0]["crop"]
    assert frame[2] * 360 == pytest.approx(frame[3] * 640, rel=0.02)  # Still a square.


def test_a_video_that_the_browser_cannot_play(open_page: OpenPage, clips: Path) -> None:
    """No browser knows old AVI files, so Veil shows single pictures of them."""
    film(clips / "clip three.avi", "-c:v", "mpeg4", "-c:a", "libmp3lame", seconds=3)
    page = open_page("#/gallery", expect="")
    from_gallery(page, "clip three")
    canvas = page.locator(".ed-plane > canvas")
    expect(canvas).to_be_visible()
    expect(page.get_by_text("so you see single pictures", exact=False)).to_be_visible()
    page.wait_for_function("() => document.querySelector('.ed-plane > canvas').width === 320")
    assert page.evaluate(CHECK_DESIGN) == []
    go_to(page, 1, 3)
    page.get_by_role("button", name="Split here").click()
    assert len(parts(page)) == 2


def test_a_single_picture_and_only_the_sound(open_page: OpenPage, clips: Path) -> None:
    page = open_page("#/gallery")
    from_gallery(page, "clip one")
    ready(page)
    go_to(page, 3, 6)
    section(page, "Export")
    unfold(page, "Save a single picture")
    page.get_by_role("button", name="Save the picture that is shown").click()
    expect(page.get_by_text("Picture saved in", exact=False)).to_be_visible(timeout=20_000)
    assert [path.name for path in (clips / "Edited").iterdir()] == ["clip one 0m03.0s.jpg"]
    page.get_by_role("button", name="Only the sound, MP3").click()
    expect(page.get_by_role("button", name="720")).to_be_hidden()
    page.get_by_role("button", name="Export the sound").click()
    expect(page.get_by_role("heading", name="Finished")).to_be_visible(timeout=30_000)
    assert (clips / "Edited" / "clip one.mp3").is_file()


def test_pictures_and_videos_are_chosen_together(open_page: OpenPage, clips: Path) -> None:
    page = open_page("#/gallery")
    page.get_by_role("button", name="Select", exact=True).click()
    page.get_by_role("button", name="picture 000.png").click()
    page.get_by_role("searchbox").fill("clip")
    page.get_by_role("button", name=re.compile("^clip one")).click()
    page.get_by_role("button", name="Use in another tool").click()
    page.get_by_role("dialog").get_by_role("button", name="Edit").click()
    page.get_by_role("button", name="Edit picture").click()
    expect(page.locator(".ed-picture > canvas")).to_be_visible()
    page.get_by_role("button", name="Files", exact=True).click()
    page.get_by_role("button", name="Edit video").click()
    expect(page.locator("video")).to_be_visible()
    page.get_by_role("button", name="Add videos").click()
    dialog = page.get_by_role("dialog", name="Add videos")
    dialog.get_by_role("button", name="From the Gallery").click()
    page.get_by_role("button", name=re.compile("^clip two")).click()
    page.get_by_role("button", name="Use 1 file").click()
    dialog.get_by_role("button", name="Add these videos").click()
    expect(page.get_by_role("group", name="Parts").get_by_role("button")).to_have_count(2)


def handle(pad: Pad, name: str) -> None:
    """Left and right move a handle, so a press goes on to the next one."""
    for _ in range(3):
        if pad.focused() == name:
            return
        pad.press("A")
    raise AssertionError(f"{name!r} cannot be reached. The focus is on {pad.focused()!r}.")


def test_nothing_but_a_gamepad(open_page: OpenPage, clips: Path) -> None:
    page = open_page("#/gallery")
    from_gallery(page, "clip one")
    ready(page)
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    ready(page)
    pad = Pad(page)
    where = page.locator(".ed-time")
    pad.go_to("Split here", ("DOWN",))
    pad.press(*["RT"] * 5)  # Five pictures forward.
    expect(where).to_have_text(re.compile(r"^0:00\.2 "))
    pad.press("LT")
    pad.press(*["RT"] * 6)
    pad.press("A")
    assert len(parts(page)) == 2 and cuts(page)[0][1] == pytest.approx(0.4, abs=0.05)
    pad.press("Y")  # Undo.
    assert len(parts(page)) == 1
    pad.press("Y")
    pad.go_to("Preview", ("LEFT",))
    pad.press("DOWN", "DOWN")
    handle(pad, "Beginning of this part")
    pad.press("RIGHT", "RIGHT", "RIGHT")
    assert cuts(page)[0][0] == pytest.approx(0.12, abs=0.03)
    handle(pad, "End of this part")
    pad.press("LEFT")
    assert cuts(page)[0][1] == pytest.approx(5.97, abs=0.03)
    pad.go_to("Preview", ("UP",))
    pad.press("RB")
    expect(where).to_have_text(re.compile(r"^0:05\.\d of 0:05\.\d$"))
    pad.press("LB")
    expect(where).to_have_text(re.compile(r"^0:00\.0 "))
    pad.press("X")
    expect(page.get_by_role("button", name="Before", exact=True)).to_have_attribute("aria-pressed", "true")
    pad.press("X", "A")
    expect(page.get_by_role("button", name="Pause", exact=True)).to_be_visible()
    pad.press("A")
    pad.press("RIGHT")
    pad.press("LB")
    expect(page.get_by_role("group", name="Tools").get_by_role("button", name="Export")).to_have_attribute(
        "aria-pressed", "true"
    )
    pad.go_to("Export video", ("DOWN",))
    pad.press("A")
    expect(page.get_by_role("heading", name="Finished")).to_be_visible(timeout=40_000)


def test_subtitles_help_to_find_the_place(open_page: OpenPage, clips: Path) -> None:
    (clips / "clip one.srt").write_text("1\n00:00:01,000 --> 00:00:02,000\nHere <b>it</b> is\n")
    page = open_page("#/gallery")
    from_gallery(page, "clip one")
    ready(page)
    shown = page.locator(".ed-screen .subtitles")
    expect(shown).to_be_hidden()
    go_to(page, 1.5, 6)
    expect(shown).to_have_text("Here it is")
    go_to(page, 3, 6)
    expect(shown).to_be_hidden()
    go_to(page, 1.5, 6)
    page.get_by_role("button", name="Subtitles", exact=True).click()
    dialog = page.get_by_role("dialog", name="Subtitles")
    expect(dialog.get_by_text("The finished video does not contain them.")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    dialog.get_by_role("button", name="Off").click()
    expect(shown).to_be_hidden()
    page.keyboard.press("Escape")
    expect(page.get_by_role("button", name="Subtitles", exact=True)).to_have_attribute(
        "aria-pressed", "false"
    )


def test_the_rules_for_parts(open_page: OpenPage) -> None:
    page = open_page("#/editor")
    result = page.evaluate("""async () => {
      const c = await import('/addons/editor/cuts.js');
      const one = c.append(c.append([], 'a', 10), 'b', 4);
      const cut = c.split(c.split(one, { index: 0, at: 3 }), { index: 1, at: 6 });
      const fast = c.restyle(cut, 0, false, () => ({ speed: 2 }));
      const framed = c.restyle(cut, 0, true, () => ({ crop: [0, 0, 0.5, 0.5], volume: 50 }));
      return {
        ids: cut.map(part => part.id), cuts: cut.map(part => [part.from, part.to]),
        same: c.split(one, { index: 0, at: 0.05 }) === one,
        total: c.totalOf(fast), at: c.spotAt(fast, 2), back: c.timeOf(fast, { index: 1, at: 4 }), end: c.spotAt(fast, 99),
        marks: [c.nextMark(fast, 0, 1), c.nextMark(fast, 1.5, 1), c.nextMark(fast, 1.5, -1), c.nextMark(fast, 99, 1)],
        trimmed: [c.trim(one, 0, 'from', 99, 10)[0].from, c.trim(one, 0, 'to', 99, 10)[0].to, c.trim(one, 0, 'from', -5, 10)[0].from],
        framed: framed.map(part => [!!part.crop, part.volume]),
        moved: c.move(cut, 3, -1).map(part => part.id), last: c.remove([one[0]], 0).length,
        sent: c.toSend(fast[0]),
        texts: [0, 5.25, 59.96, 60, 3725.5].map(value => c.timeText(value)),
        read: ['1:05', '12,5', '1:00:02.25', '1:2:3:4', '-5', 'abc', '', '1e9', '٣'].map(c.readTime),
      };
    }""")
    assert result["cuts"] == [[0, 3], [3, 6], [6, 10], [0, 4]] and len(set(result["ids"])) == 4
    assert result["same"] and result["total"] == 12.5 and result["last"] == 1
    assert result["at"] == {"index": 1, "at": 3.5} and result["back"] == 2.5
    assert result["end"] == {"index": 3, "at": 4} and result["marks"] == [1.5, 4.5, 0, 12.5]
    assert result["trimmed"] == [9.9, 10, 0]
    assert result["framed"] == [[True, 50], [True, 50], [True, 50], [False, 50]]
    assert result["moved"] == [result["ids"][i] for i in (0, 1, 3, 2)]
    assert result["sent"] == {"ref": "a", "from": 0, "to": 3, "speed": 2}
    assert result["texts"] == ["0:00.0", "0:05.3", "1:00.0", "1:00.0", "1:02:05.5"]
    assert result["read"] == [65, 12.5, 3602.25, None, None, None, None, None, None]
