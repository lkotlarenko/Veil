# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The photo tools in a browser: single colours, before and after side by side, and places to hide."""

# ruff: noqa: F811 - fixtures
from __future__ import annotations

import io
import os
import re
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad
from tests.helpers import wait_for
from tests.test_ui_editor import (  # noqa: F401
    DESKTOP,
    PIXEL,
    edits,
    expect,
    from_gallery,
    media,
    section,
    slide,
    unfold,
)

NARROW = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
SPLIT = "Line between before and after"
ONE_LINE = """() => [...document.querySelectorAll('.ed-tabs span')].every(name => name.getClientRects().length === 1
  && name.getBoundingClientRect().height < 1.8 * parseFloat(getComputedStyle(name).fontSize)
  && name.parentElement.scrollWidth <= name.parentElement.clientWidth)"""
INSIDE = """([x, y]) => { const seen = document.querySelector('.ed-hidden').getBoundingClientRect();
  return [seen.left + seen.width * x, seen.top + seen.height * y]; }"""


def shot(page: Any, name: str) -> None:
    if folder := os.environ.get("SHOTS"):
        page.screenshot(path=Path(folder) / f"{name}.png", full_page=False)


def own(page: Any) -> Any:
    return next(iter(edits(page)["own"].values()), {})


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [DESKTOP, NARROW], ids=["desktop", "narrow"])
def test_the_tools_for_photos_look_right_everywhere(
    open_page: OpenPage, media: Path, theme: str, size: dict[str, Any]
) -> None:
    page = open_page("#/gallery", color_scheme=theme, **size)
    name = f"{theme}-{size['viewport']['width']}"
    from_gallery(page, "trip one", "trip two")

    def check(place: str) -> None:
        page.wait_for_timeout(400)
        shot(page, f"{name}-{place}")
        assert page.evaluate(CHECK_DESIGN) == [], place

    assert page.evaluate(ONE_LINE)
    section(page, "Adjust")
    check("adjust")
    unfold(page, "Individual colours")
    page.get_by_role("button", name="Blue", exact=True).click()
    page.get_by_role("slider", name="Hue").fill("60")
    page.get_by_role("slider", name="Hue").scroll_into_view_if_needed()
    check("colours")
    assert edits(page)["shared"] == {"hues": {"blue": [60, 0, 0]}}
    expect(page.get_by_role("button", name="Blue, changed")).to_have_attribute("aria-pressed", "true")
    section(page, "Effects")
    unfold(page, "Vignette and film grain")
    slide(page, "Vignette", 80)
    slide(page, "Film grain", 40)
    page.get_by_role("slider", name="Film grain").scroll_into_view_if_needed()
    check("effects")
    page.get_by_role("button", name="Before and after side by side").click()
    check("split")
    section(page, "Hide")
    page.get_by_role("button", name="Hide a place").click()
    check("hide")
    for kind in ("Pixelate", "Blur"):
        page.get_by_role("button", name=kind, exact=True).click()
        check(kind.lower())
    assert own(page)["hide"][0]["kind"] == "blur"


def test_single_colours_are_reset_and_stay_in_presets(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/gallery")
    from_gallery(page, "trip one")
    section(page, "Adjust")
    unfold(page, "Individual colours")
    page.get_by_role("slider", name="Hue").fill("30")
    page.get_by_role("button", name="Magenta", exact=True).click()
    expect(page.get_by_role("slider", name="Hue")).to_have_value("0")
    page.get_by_role("slider", name="Hue").fill("-20")
    slide(page, "Tint", 15)
    look = {"hues": {"red": [30, 0, 0], "magenta": [-20, 0, 0]}, "tint": 15}
    assert edits(page)["shared"] == look
    section(page, "Effects")
    page.get_by_role("button", name="Save as preset").click()
    page.get_by_role("textbox", name="Name").fill("Mine")
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    looks = page.get_by_role("group", name="Presets")
    expect(looks.get_by_role("button", name="Mine")).to_have_attribute("aria-pressed", "true")
    looks.get_by_role("button", name="B&W").click()
    assert "hues" not in edits(page)["shared"] and "tint" not in edits(page)["shared"]
    looks.get_by_role("button", name="Mine").click()
    assert edits(page)["shared"] == look
    section(page, "Adjust")
    page.get_by_role("button", name="Reset this section").click()
    assert edits(page)["shared"] == {}


def test_before_and_after_side_by_side(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/gallery")
    from_gallery(page, "trip one")
    section(page, "Crop")
    page.get_by_role("button", name="1:1").click()
    page.get_by_role("button", name="Turn right").click()
    section(page, "Adjust")
    slide(page, "Saturation", -100)
    toggle = page.get_by_role("button", name="Before and after side by side")
    toggle.click()
    line = page.get_by_role("slider", name=SPLIT)
    expect(line).to_be_focused()
    expect(line).to_have_attribute("aria-valuetext", "50 % before, 50 % after")
    page.wait_for_function(
        "() => { const [a, b] = document.querySelectorAll('.ed-picture canvas'); return !b.hidden && !b.classList.contains('unseen') && a.width === b.width && a.height === b.height; }"
    )
    # Coloured on the left of the line, and grey on the right of it, at the same place of the picture.
    stage = page.locator(".ed-stage")

    def seen(x: float, y: float = 0.5) -> tuple[int, ...]:
        picture = Image.open(io.BytesIO(stage.screenshot())).convert("RGB")
        middle, side = picture.width / 2, picture.height - 24
        return picture.getpixel((int(middle + (x - 0.5) * side), int(12 + y * side)))  # type: ignore[return-value]

    def colour(x: float) -> int:
        point = seen(x, 0.2)
        return max(point) - min(point)

    wait_for(lambda: colour(0.7) < 12)  # The edit reaches the picture a little later.
    assert colour(0.3) > 100
    for key, value in (
        ("ArrowRight", "55"), ("End", "100"), ("ArrowRight", "100"), ("Home", "0"), ("PageUp", "10"),
    ):  # fmt: skip
        page.keyboard.press(key)
        expect(line).to_have_attribute("aria-valuenow", value)
    assert max(seen(0.3, 0.2)) - min(seen(0.3, 0.2)) < 12
    box = line.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2 + 5, box["y"] + 200)
    page.mouse.down()
    page.mouse.move(box["x"] + 5000, box["y"] + 200, steps=3)
    page.mouse.up()
    expect(line).to_have_attribute("aria-valuenow", "100")
    assert max(seen(0.7, 0.2)) - min(seen(0.7, 0.2)) > 100

    # When the picture is larger, the line still parts what can be seen.
    page.get_by_role("button", name="Larger").click()
    line.press("Home")
    for _ in range(10):
        line.press("ArrowRight")
    middle, area = line.bounding_box(), stage.bounding_box()
    assert middle["x"] + middle["width"] / 2 == pytest.approx(area["x"] + area["width"] / 2, abs=2)
    wait_for(lambda: colour(0.3) > 100 and colour(0.7) < 12)
    # Not while cropping, and gone when it is turned off.
    section(page, "Crop")
    expect(line).to_be_hidden()
    section(page, "Adjust")
    expect(line).to_be_visible()
    toggle.click()
    expect(line).to_be_hidden()
    assert edits(page)["shared"]["saturation"] == -100


def test_places_are_hidden_with_a_mouse_and_with_keys(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/gallery")
    from_gallery(page, "trip one", "trip two")
    section(page, "Crop")
    page.get_by_role("button", name="Turn right").click()
    page.get_by_role("button", name="Mirror").click()
    page.get_by_role("button", name="1:1").click()
    section(page, "Hide")
    page.get_by_role("button", name="Hide a place").click()
    place = page.get_by_role("button", name="Place 1, cover")
    expect(place).to_be_focused()
    page.wait_for_function(f"() => {{ const c = ({PIXEL})([0.5, 0.5]); return Math.max(...c) < 5; }}")
    # Move it over the top left corner of what is seen, and make it a quarter of the picture.
    box = place.bounding_box()
    x, y = page.evaluate(INSIDE, [0, 0])
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(x - 50, y - 50, steps=4)
    page.mouse.up()
    corner = page.get_by_role("group", name="Hidden places").get_by_role("button", name="Bottom right corner")
    box = corner.bounding_box()
    now = place.bounding_box()
    x, y = page.evaluate(INSIDE, [0.5, 0.5])
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    dx, dy = x - now["x"] - now["width"], y - now["y"] - now["height"]
    page.mouse.move(box["x"] + box["width"] / 2 + dx, box["y"] + box["height"] / 2 + dy, steps=4)
    page.mouse.up()
    page.wait_for_function(
        f"() => {{ const at = {PIXEL}; return Math.max(...at([0.05, 0.05]), ...at([0.45, 0.45])) < 5 && Math.max(...at([0.55, 0.45])) > 100 && Math.max(...at([0.45, 0.55])) > 100; }}"
    )
    corner.press("Enter")
    corner.press("ArrowLeft")
    corner.press("Enter")
    page.wait_for_function(f"() => {{ const at = {PIXEL}; return Math.max(...at([0.495, 0.3])) > 100; }}")

    # A second one belongs to this picture only, and it can be deleted with a key.
    page.get_by_role("button", name="Hide a place").click()
    assert len(own(page)["hide"]) == 2 and "hide" not in edits(page)["shared"]
    page.keyboard.press("Delete")
    expect(place).to_be_focused()
    assert len(own(page)["hide"]) == 1
    page.get_by_role("group", name="Pictures").get_by_role("button", name="trip two.jpg").click()
    expect(page.get_by_text("Nothing is hidden yet.")).to_be_visible()
    page.get_by_role("group", name="Pictures").get_by_role("button", name="trip one.jpg").click()

    # The export hides the same place, below the crop.
    section(page, "Export")
    page.get_by_role("button", name=re.compile("^PNG")).click()
    page.get_by_role("button", name="Export 2 pictures").click()
    expect(page.get_by_role("heading", name="Finished")).to_be_visible(timeout=20_000)
    result = Image.open(media / "Edited" / "trip one.png").convert("RGB")
    assert result.size == (400, 400)
    assert max(result.getpixel((20, 20))) == 0 and max(result.getpixel((380, 380))) > 100  # type: ignore[arg-type]


def test_split_and_hiding_work_with_nothing_but_a_gamepad(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/gallery")
    from_gallery(page, "trip one")
    page.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.locator(".ed-picture > canvas")).to_be_visible()
    pad = Pad(page)
    pad.press("DOWN")
    pad.walk_to("Before and after side by side")
    pad.press("A")
    line = page.get_by_role("slider", name=SPLIT)
    expect(line).to_be_focused()
    pad.press("RIGHT", "RIGHT", "LT")
    expect(line).to_have_attribute("aria-valuenow", "59")
    pad.stick(right=(-1, 0))
    page.wait_for_function(
        "() => Number(document.querySelector('.split-line').getAttribute('aria-valuenow')) < 30"
    )
    pad.stick()
    pad.press("UP")
    assert pad.focused() != SPLIT
    pad.walk_to("Hide")
    pad.press("A")
    pad.walk_to("Hide a place")
    pad.press("A")
    assert pad.focused() == "Place 1, cover"
    start = own(page)["hide"][0]["box"]
    pad.press("A", "LEFT", "LEFT", "UP", "B")
    moved = own(page)["hide"][0]["box"]
    assert moved == pytest.approx([start[0] - 0.02, start[1] - 0.01, *start[2:]], abs=1e-4)
    pad.press("DOWN", "RIGHT")
    assert pad.focused() == "Bottom right corner"
    pad.press("A", "RIGHT", "DOWN", "A", "UP")
    assert pad.focused() == "Place 1, cover"
    pad.press("UP", "RIGHT")
    assert pad.focused() == "Top right corner"
    larger = own(page)["hide"][0]["box"]
    assert larger == pytest.approx([*moved[:2], moved[2] + 0.01, moved[3] + 0.01], abs=1e-4)
    pad.walk_to("Pixelate")
    pad.press("A")
    assert own(page)["hide"][0]["kind"] == "pixels"
    pad.press("DOWN")  # Stays in the tools, although the picture is nearer.
    assert page.evaluate("() => !!document.activeElement.closest('.ed-panel')")
    pad.walk_to("Delete this place")
    pad.press("A")
    assert edits(page)["own"] == {} and pad.focused() == "Hide a place"
