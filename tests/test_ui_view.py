# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How pictures and videos sit on the screen, how fast a video plays, and where a browser looks for files first."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from tests.browser import CHECK_DESIGN, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.test_ui_player import play
from veil.app import Application

expect = playwright.expect
PLACE = """() => { const media = document.querySelector('.stage-media > :is(img, video, canvas)'), area = document.querySelector('.stage-media');
  const box = media.getBoundingClientRect(), whole = area.getBoundingClientRect();
  return { fit: getComputedStyle(media).objectFit, box: [box.x, box.y, box.width, box.height], area: [whole.x, whole.y, whole.width, whole.height], real: [media.naturalWidth || media.videoWidth, media.naturalHeight || media.videoHeight] }; }"""
SIZES = {"tall": (3000, 4500), "wide": (5200, 1300), "small": (80, 60)}


def show(open_page: OpenPage, folder: Path, name: str, **options: Any) -> Any:
    Image.effect_noise(SIZES[name], 50).convert("RGB").save(folder / f"aaa {name}.jpg")
    page = open_page("#/gallery", **options)
    page.get_by_role("searchbox").fill("aaa")
    page.locator(".tile").first.click()
    page.wait_for_function("() => document.querySelector('.stage-media > img')?.naturalWidth && !document.querySelector('.stage-media > .empty')")  # fmt: skip
    return page


def choose(page: Any, name: str) -> None:
    page.get_by_role("group", name="Size on the screen").get_by_role("button", name=name, exact=True).click()


@pytest.mark.parametrize("name", list(SIZES))
@pytest.mark.parametrize("window", [(1280, 800), (390, 844), (844, 390)])
def test_a_picture_is_whole_and_keeps_its_shape(open_page: OpenPage, filled: Application, tmp_path: Path, name: str, window: tuple[int, int]) -> None:  # fmt: skip
    page = show(open_page, tmp_path / "media", name, viewport={"width": window[0], "height": window[1]})
    found = page.evaluate(PLACE)
    assert found["fit"] == "contain" and found["box"] == found["area"]


@pytest.mark.parametrize("size", [{"viewport": {"width": 1280, "height": 800}}, {"viewport": {"width": 360, "height": 740}, "has_touch": True, "is_mobile": True, "device_scale_factor": 2}], ids=["desktop", "phone"])  # fmt: skip
def test_other_ways_to_show_it_are_a_choice(open_page: OpenPage, filled: Application, tmp_path: Path, size: dict[str, Any]) -> None:  # fmt: skip
    page = show(open_page, tmp_path / "media", "tall", **size)
    button = page.get_by_role("button", name="Size on the screen")
    button.click()
    assert page.evaluate(CHECK_DESIGN) == []
    for name, fit in (("Fill the screen", "cover"), ("Stretch", "fill"), ("Whole picture", "contain")):
        choose(page, name)
        found = page.evaluate(PLACE)
        assert found["fit"] == fit and found["box"] == found["area"]
    choose(page, "Original size")
    dots = size.get("device_scale_factor", 1)
    assert page.evaluate(PLACE)["box"][2:] == [3000 / dots, 4500 / dots]
    expect(button).to_have_attribute("aria-pressed", "true")
    page.get_by_role("button", name="Close", exact=True).last.click()
    # It is larger than the screen, so a finger or the mouse moves it, and does not go on to the next one.
    before = page.evaluate(PLACE)["box"]
    page.mouse.move(180, 400)
    page.mouse.down()
    page.mouse.move(100, 340, steps=4)
    page.mouse.up()
    after = page.evaluate(PLACE)["box"]
    assert (after[0] - before[0], after[1] - before[1]) == (-80, -60)
    page.keyboard.press("0")
    assert page.evaluate(PLACE)["box"] == before
    # The next one is shown in the same way. A new viewer begins with the whole picture.
    page.keyboard.press("Escape")
    page.locator(".tile").first.click()
    page.wait_for_function("() => document.querySelector('.stage-media > img')?.naturalWidth")
    assert page.evaluate(PLACE)["fit"] == "contain"
    expect(button).to_have_attribute("aria-pressed", "false")


def test_a_video_has_the_same_choice_and_plays_at_any_speed(open_page: OpenPage) -> None:
    page = play(open_page, {"viewport": {"width": 1280, "height": 800}}, pad=True)
    found = page.evaluate(PLACE)
    assert found["fit"] == "contain" and found["box"] == found["area"]
    rate = "() => document.querySelector('.stage video').playbackRate"
    page.get_by_role("button", name="Speed 1×").click()
    group = page.get_by_role("group", name="Speed", exact=True)
    assert group.get_by_role("button").all_inner_texts() == ["0.25×", "0.5×", "0.75×", "1×", "1.25×", "1.5×", "1.75×", "2×"]  # fmt: skip
    assert page.evaluate(CHECK_DESIGN) == []
    group.get_by_role("button", name="1.75×").click()
    assert page.evaluate(rate) == 1.75
    page.get_by_role("button", name="Close", exact=True).last.click()
    page.keyboard.press("Shift+>")
    assert page.evaluate(rate) == 2
    page.keyboard.press("Shift+>")
    assert page.evaluate(rate) == 2, "there is nothing faster"
    page.keyboard.press("z")
    assert page.evaluate(PLACE)["fit"] == "cover"
    # The next video plays at the same speed, and a new viewer at the usual one.
    page.evaluate("() => { const v = document.querySelector('.stage video'); v.load(); return v.play(); }")
    assert page.evaluate(rate) == 2
    pad = Pad(page)
    pad.press("DOWN")
    expect(page.get_by_role("button", name="Play or pause")).to_be_focused()
    page.get_by_role("button", name="Speed 2×").focus()
    pad.press("A")
    expect(page.get_by_role("group", name="Speed", exact=True)).to_be_visible()
    pad.press("B")
    pad.press("B")
    page.locator(".tile").first.click()
    page.wait_for_function("() => document.querySelector('.stage video')")
    assert page.evaluate(rate) == 1


# --- Choosing files ---

WINDOW = """answer => { window.asked = []; window.showOpenFilePicker = async options => { window.asked.push(options);
  if (answer) throw new DOMException('no', answer);
  return [{ getFile: async () => new File(['Front,Back\\nsun,sol'], 'words.txt', { type: 'text/plain' }) }]; }; }"""


def test_the_window_for_files_begins_with_the_downloads(open_page: OpenPage) -> None:
    page = open_page("#/cards", own_picker=True)
    page.get_by_role("button", name="Import cards").click()
    page.evaluate(WINDOW, "")
    page.get_by_role("button", name="From this device").click()
    expect(page.get_by_role("dialog").get_by_text("words.txt", exact=True)).to_be_visible()  # It arrived.
    (asked,) = page.evaluate("asked")
    assert asked["startIn"] == "downloads" and asked["id"] == "veil"
    assert ".apkg" in str(asked["types"])


@pytest.mark.parametrize(("answer", "older"), [("AbortError", False), ("SecurityError", True)])
def test_nobody_is_asked_twice_unless_the_browser_refuses(
    open_page: OpenPage, answer: str, older: bool
) -> None:
    page = open_page("#/cards", own_picker=True)
    page.get_by_role("button", name="Import cards").click()
    page.evaluate(WINDOW, answer)
    opened: list[Any] = []
    page.on("filechooser", opened.append)
    page.get_by_role("button", name="From this device").click()
    page.wait_for_timeout(500)
    assert bool(opened) == older
