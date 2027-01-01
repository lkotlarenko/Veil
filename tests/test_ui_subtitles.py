# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Subtitles in the viewer, in a real browser: found, added, moved in time, styled and harmless."""

from __future__ import annotations

import subprocess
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
from tests.helpers import Browser
from tests.tools import needs_tools, program
from veil.app import Application

expect = playwright.expect
PHONE = {"viewport": {"width": 360, "height": 740}, "has_touch": True, "is_mobile": True}
FIRST = "1\n00:00:00,000 --> 00:00:02,000\n{0}\n\n2\n00:00:02,000 --> 01:00:00,000\n{0} later\n"


@pytest.fixture
def film(tmp_path: Path, filled: Application) -> Path:
    folder = tmp_path / "media" / "holiday"
    (folder / "beach.srt").write_text(FIRST.format("Sea"))
    (folder / "beach.de.srt").write_text(FIRST.format("Meer"))
    return folder / "beach.webm"


def play(page: Any) -> None:
    page.get_by_label("Search names, folders and tags").fill("beach")
    page.get_by_role("button", name="beach.webm").click()
    expect(page.locator(".stage-media video")).to_be_visible()


def says(page: Any, text: str) -> None:
    expect(page.locator(".subtitles")).to_have_text(text)


@pytest.mark.parametrize("size", [{}, PHONE], ids=["desktop", "phone"])
def test_subtitles_next_to_a_video_are_shown(open_page: OpenPage, film: Path, size: dict[str, Any]) -> None:
    page = open_page("#/gallery", locale="en-GB", **size)
    play(page)
    says(page, "Sea")
    page.keyboard.press("c")
    expect(page.locator(".subtitles")).to_be_hidden()
    page.keyboard.press("c")
    says(page, "Sea")
    page.get_by_role("button", name="Subtitles", exact=True).click()
    panel = page.get_by_role("complementary", name="Subtitles")
    panel.get_by_role("button", name="German").click()
    says(page, "Meer")
    for _ in range(4):
        panel.get_by_role("button", name="0.5 seconds earlier").click()
    says(page, "Meer later")
    expect(panel.get_by_text("2.0 s earlier")).to_be_visible()
    for name in ("0.1 seconds later", "0.5 seconds later", "Reset timing"):
        panel.get_by_role("button", name=name).click()
    says(page, "Meer")
    panel.get_by_role("button", name="Yellow").click()
    panel.get_by_label("Size", exact=True).fill("200")
    panel.get_by_label("Position from the bottom", exact=True).fill("30")
    look = "getComputedStyle(document.querySelector('.subtitles p'))"
    assert page.evaluate(f"{look}.color") == "rgb(255, 228, 92)"
    assert page.evaluate(CHECK_DESIGN) == []
    # On a phone, the panel leaves room for the video, so that everybody sees what changes.
    video, side = page.locator(".stage-media video").bounding_box(), panel.bounding_box()
    assert video["y"] + video["height"] <= side["y"] + 1 or video["x"] + video["width"] <= side["x"] + 1
    large = page.evaluate(f"parseFloat({look}.fontSize)")
    panel.get_by_role("button", name="0.1 seconds later").click()
    panel.get_by_role("button", name="Close subtitles").click()
    page.keyboard.press("Escape")
    # The next time everything is as it was left.
    page.reload()
    play(page)
    page.get_by_role("button", name="Subtitles", exact=True).click()
    expect(panel.get_by_role("button", name="German")).to_have_attribute("aria-pressed", "true")
    expect(panel.get_by_text("0.1 s later")).to_be_visible()
    assert page.evaluate("JSON.parse(localStorage.getItem('veil.prefs')).subtitleSize") == 200
    if not size:
        assert large == pytest.approx(
            page.evaluate("Math.min(48, Math.max(16, innerHeight * 0.045)) * 2"), rel=0.4
        )


def test_the_language_of_the_browser_comes_first(open_page: OpenPage, film: Path) -> None:
    page = open_page("#/gallery", locale="de-AT")
    play(page)
    says(page, "Meer")


def test_a_hostile_file_is_only_text(open_page: OpenPage, film: Path) -> None:
    lines = ["<script>window.hacked = 1</script>x", "&lt;img src=x onerror=window.hacked=2&gt;", "<img src=x onerror=window.hacked=3>y",
             "&lt;/p&gt;&lt;style&gt;*{display:none}&lt;/style&gt;", "\u202eabc"]  # fmt: skip
    page = open_page("#/gallery")
    for sub in (film.with_suffix(".srt"), film.with_name("beach.de.srt")):
        sub.unlink()
    play(page)
    page.get_by_role("button", name="Subtitles", exact=True).click()
    expect(page.get_by_text("There are none next to this video.")).to_be_visible()
    page.get_by_role("button", name="Add a file").click()
    with page.expect_file_chooser() as chooser:
        page.get_by_role("button", name="From this device").click()
    text = "\n".join(lines)
    chooser.value.set_files(
        {
            "name": "<b>evil.srt",
            "mimeType": "",
            "buffer": f"1\n00:00:00,000 --> 01:00:00,000\n{text}\n".encode(),
        }
    )
    expect(page.locator(".subtitles")).to_contain_text("<img src=x onerror=window.hacked=2>")
    inside = "[...document.querySelectorAll('.subtitle-lines *')].map(item => item.tagName)"
    assert page.evaluate(inside) == ["P"]
    assert page.evaluate("window.hacked") is None
    assert "onerror=window.hacked=3" not in page.locator(".subtitles").inner_text()


def test_wrong_files_are_explained(open_page: OpenPage, film: Path, filled: Application) -> None:
    page = open_page("#/gallery", expect="400")
    play(page)
    says(page, "Sea")
    page.get_by_role("button", name="Subtitles", exact=True).click()
    page.get_by_role("button", name="Add a file").click()
    with page.expect_file_chooser() as chooser:
        page.get_by_role("button", name="From this device").click()
    chooser.value.set_files({"name": "empty.srt", "mimeType": "", "buffer": b"nothing"})
    expect(page.get_by_text("Veil found no subtitles in this file.")).to_be_visible()
    says(page, "Sea")
    assert not list(filled.addons.inputs.folder.iterdir()), "nothing of the file is kept"


def test_a_video_and_its_subtitles_in_drop(open_page: OpenPage, video: bytes, filled: Application) -> None:
    page = open_page("#/drop")
    page.locator("input[type=file]").set_input_files([
        {"name": "talk.webm", "mimeType": "", "buffer": video},
        {"name": "talk notes.vtt", "mimeType": "", "buffer": b"WEBVTT\n\n00:00.000 --> 01:00:00.000\nFrom Drop\n"},
    ])  # fmt: skip
    page.get_by_role("button", name="Open talk.webm").click()
    expect(page.locator(".stage-media video")).to_be_visible()
    expect(page.get_by_role("dialog").get_by_role("button", name="Save")).to_have_count(0)
    page.get_by_role("button", name="Subtitles", exact=True).click()
    page.get_by_role("button", name="Add a file").click()
    page.get_by_role("button", name="From Drop").click()
    page.get_by_role("dialog").get_by_role("button", name="talk notes.vtt").click()
    page.get_by_role("button", name="Use 1 file").click()
    says(page, "From Drop")
    # Drop still has the file, so it is there again the next time.
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    expect(page.locator("dialog[open]")).to_have_count(0)
    page.get_by_role("button", name="Open talk.webm").click()
    says(page, "From Drop")


def test_everything_works_with_a_gamepad(chromium: Any, film: Path, browser: Browser) -> None:
    context = chromium.new_context(
        viewport={"width": 1280, "height": 900}, reduced_motion="reduce", locale="en-GB"
    )
    context.add_init_script(FAKE_PAD)
    name, _, value = browser.cookie.partition("=")
    context.add_cookies([{"name": name, "value": value, "url": f"http://127.0.0.1:{browser.port}"}])
    page = context.new_page()
    try:
        page.goto(f"http://127.0.0.1:{browser.port}/#/gallery")
        play(page)
        says(page, "Sea")
        pad = Pad(page)
        pad.press("DOWN")
        pad.go_to("Subtitles", ("RIGHT",))
        pad.press("A")
        expect(page.get_by_role("button", name="Close subtitles")).to_be_focused()
        pad.press("DOWN")
        pad.go_to("Off", ("LEFT",))
        pad.press("A")
        expect(page.locator(".subtitles")).to_be_hidden()
        pad.go_to("German", ("RIGHT",))
        pad.press("A")
        says(page, "Meer")
        assert "German" in pad.focused()
        pad.go_to("seconds earlier", ("DOWN",))
        pad.go_to("0.5 seconds earlier", ("LEFT",))
        pad.press("A", "A", "A", "A")
        says(page, "Meer later")
        pad.go_to("Size", ("DOWN",))
        pad.press("RIGHT")
        expect(page.get_by_label("Size", exact=True)).to_have_value("150")
        pad.press("B")
        expect(page.get_by_role("complementary", name="Subtitles")).to_have_count(0)
        pad.press("B")
        expect(page.locator("dialog[open]")).to_have_count(0)
    finally:
        context.close()


@needs_tools
@pytest.mark.parametrize("ending", ["webm", "mp4"])
def test_a_video_that_does_not_begin_at_zero(
    open_page: OpenPage, filled: Application, tmp_path: Path, ending: str
) -> None:
    """Some browsers count from where the times of the file begin, and subtitles always count from the first picture."""
    folder = tmp_path / "media" / "holiday"
    # White from 2 to 4 seconds after the first picture, and the times of the file begin at 5.
    picture = "color=black:s=160x90:r=25:d=8,drawbox=c=white:t=fill:enable='between(t,2,4)'"
    first, whole = tmp_path / "first.webm", folder / f"later.{ending}"
    run = [program("ffmpeg"), "-v", "error"]
    subprocess.run([*run, "-f", "lavfi", "-i", picture, "-c:v", "libvpx-vp9", "-g", "25", str(first)], check=True, timeout=60)  # fmt: skip
    subprocess.run([*run, "-i", str(first), "-c", "copy", "-output_ts_offset", "5", str(whole)], check=True, timeout=60)  # fmt: skip
    (folder / "later.srt").write_text(
        "1\n00:00:00,000 --> 00:00:02,000\ndark\n\n2\n00:00:02,000 --> 00:00:04,000\nlight\n\n3\n00:00:04,000 --> 00:00:09,000\ndark again\n"
    )
    filled.addons.addons["gallery"].index.scan(lambda: None, lambda seen: None)  # type: ignore[attr-defined]
    page = open_page("#/gallery")
    page.get_by_label("Search names, folders and tags").fill("later")
    page.get_by_role("button", name=f"later.{ending}").click()
    video = page.locator(".stage-media video")
    expect(video).to_be_visible()
    video.evaluate("video => { video.muted = true; void video.play(); }")
    seen = video.evaluate("""video => new Promise(done => {
        const small = new OffscreenCanvas(8, 8).getContext('2d', { willReadFrequently: true }); const seen = [];
        const look = () => { small.drawImage(video, 0, 0, 8, 8);
            seen.push([small.getImageData(4, 4, 1, 1).data[0] > 128, document.querySelector('.subtitles').textContent]);
            if (seen.length < 130 && !video.ended) video.requestVideoFrameCallback(look); else done(seen); };
        video.requestVideoFrameCallback(look); })""")
    assert {text for _, text in seen} >= {"dark", "light"}
    wrong = [entry for entry in seen if entry[0] != (entry[1] == "light")]
    assert len(wrong) <= 8, wrong  # A few pictures around each change.


def test_a_slow_computer_does_not_lose_the_first_words(open_page: OpenPage, film: Path) -> None:
    """The video already plays when Veil hears that it is there, and begins again after its end."""
    page = open_page("#/gallery", locale="en-GB")
    page.evaluate("""() => {
      const add = HTMLMediaElement.prototype.addEventListener;
      HTMLMediaElement.prototype.addEventListener = function (kind, handler, options) {
        const late = event => setTimeout(() => handler.call(this, event), 500);
        return add.call(this, kind, kind === 'loadeddata' ? late : handler, options);
      };
    }""")
    play(page)
    page.wait_for_timeout(800)
    video = page.locator(".stage-media video")
    video.evaluate("video => { video.pause(); video.currentTime = 0; }")
    page.wait_for_timeout(300)
    says(page, "Sea")
    expect(page.locator(".subtitles p")).to_be_visible()
