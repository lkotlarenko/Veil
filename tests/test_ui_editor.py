# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Editing pictures in a real browser: with a mouse, with keys, and with nothing but a gamepad."""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageStat

from tests.browser import (  # type: ignore[attr-defined]
    CHECK_DESIGN,
    FAKE_PAD,
    OpenPage,
    Pad,
    playwright,
)
from tests.helpers import wait_for
from tests.test_editor_engine import corners, save, with_details
from veil.app import Application

expect = playwright.expect
DESKTOP = {"viewport": {"width": 1280, "height": 800}}
PHONE = {"viewport": {"width": 360, "height": 740}, "has_touch": True, "is_mobile": True}
PIXEL = """([x, y]) => { const from = document.querySelector('.ed-picture > canvas');
  const to = new OffscreenCanvas(1, 1).getContext('2d');
  to.drawImage(from, Math.floor(from.width * x), Math.floor(from.height * y), 1, 1, 0, 0, 1, 1);
  return [...to.getImageData(0, 0, 1, 1).data].slice(0, 3); }"""
WORK = "() => JSON.parse(sessionStorage.getItem('veil.editor.work')).edits"


@pytest.fixture
def media(filled: Application, tmp_path: Path) -> Path:
    for name in ("trip one", "trip two", "trip three"):
        save(
            corners((800, 400)), tmp_path / "media" / f"{name}.jpg", quality=95, exif=with_details().tobytes()
        )
    return tmp_path / "media"


def from_gallery(page: Any, *names: str) -> None:
    """Select files in the Gallery and open them in the editor."""
    page.get_by_role("searchbox").fill("trip")
    expect(page.get_by_text("3 files", exact=True)).to_be_visible()
    page.get_by_role("button", name="Select", exact=True).click()
    for name in names:
        page.get_by_role("button", name=f"{name}.jpg", exact=True).click()
    expect(page.get_by_text(f"{len(names)} selected")).to_be_visible()
    page.get_by_role("button", name="Use in another tool").click()
    page.get_by_role("dialog").get_by_role("button", name="Edit").click()
    expect(page.locator(".ed-picture > canvas")).to_be_visible()


def unfold(page: Any, title: str) -> None:
    """Show what lies behind one line, if it is not shown yet."""
    page.evaluate(
        "title => { for (const item of document.querySelectorAll('.ed-fold')) if (item.checkVisibility() && item.firstChild.textContent === title) item.open = true; }",
        title,
    )


def section(page: Any, name: str) -> None:
    """Show a tool. On a phone, another tap on the same one would close it."""
    tab = page.get_by_role("group", name="Tools").get_by_role("button", name=name, exact=True)
    if tab.get_attribute("aria-pressed") != "true" or page.locator(".ed-shut:visible").count():
        tab.click()


def slide(page: Any, name: str, value: int) -> None:
    page.get_by_role("slider", name=name).fill(str(value))


def edits(page: Any) -> Any:
    return page.evaluate(WORK)


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_a_batch_goes_from_the_gallery_through_the_editor_and_back(
    open_page: OpenPage, media: Path, theme: str, size: dict[str, Any]
) -> None:
    before = {path.name: path.read_bytes() for path in media.glob("trip*.jpg")}
    page = open_page("#/gallery", color_scheme=theme, **size)

    def check(place: str) -> None:
        assert page.evaluate(CHECK_DESIGN) == [], place

    from_gallery(page, "trip one", "trip two", "trip three")
    strip = page.get_by_role("group", name="Pictures")
    expect(strip.get_by_role("button")).to_have_count(3)
    check("presets")
    page.get_by_role("group", name="Presets").get_by_role("button", name="B&W").click()
    expect(page.get_by_role("group", name="Presets").get_by_role("button", name="B&W")).to_have_attribute(
        "aria-pressed", "true"
    )
    section(page, "Adjust")
    slide(page, "Brightness", 20)
    check("light")

    # One picture gets its own colours and its own frame. The others keep the shared edits.
    strip.get_by_role("button", name="trip two.jpg").click()
    page.get_by_role("button", name="Only this one").click()
    section(page, "Adjust")
    slide(page, "Saturation", 0)
    check("colour")
    expect(strip.get_by_role("button", name="trip two.jpg, with own edits")).to_be_visible()
    section(page, "Crop")
    page.get_by_role("button", name="1:1").click()
    page.get_by_role("button", name="Turn right").click()
    check("crop")
    section(page, "Effects")
    unfold(page, "Watermark")
    page.get_by_role("button", name="All pictures").click()
    page.get_by_role("button", name="Text", exact=True).click()
    page.get_by_role("textbox", name="Text").fill("<img src=x onerror=alert(1)>")
    check("watermark")

    # A preset of one's own, which is there again after loading the page.
    section(page, "Effects")
    page.get_by_role("button", name="Save as preset").click()
    page.get_by_role("textbox", name="Name").fill("<b>Mine</b>")
    check("name of a preset")
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    mine = page.get_by_role("group", name="Presets").get_by_role("button", name="<b>Mine</b>")
    expect(mine).to_have_attribute("aria-pressed", "true")
    page.reload()
    expect(mine).to_be_visible()
    expect(strip.get_by_role("button", name="trip two.jpg, with own edits")).to_be_visible()

    section(page, "Export")
    page.get_by_role("button", name=re.compile("^PNG")).click()
    unfold(page, "Size")
    unfold(page, "Details inside the file")
    page.get_by_role("button", name="Custom size").click()
    page.get_by_label("Width up to").fill("300")
    expect(page.get_by_text("This picture gets 300 × 300 pixels.", exact=False)).to_be_visible()
    expect(page.get_by_role("switch", name="Remove all details")).to_be_checked()
    check("export")
    page.get_by_role("button", name="Export 3 pictures").click()
    expect(page.get_by_role("heading", name="Finished")).to_be_visible(timeout=20_000)
    check("finished")
    results = {path.name: Image.open(io.BytesIO(path.read_bytes())) for path in (media / "Edited").iterdir()}
    assert {name: picture.size for name, picture in results.items()} == {
        "trip one.png": (300, 150), "trip two.png": (300, 300), "trip three.png": (300, 150),
    }  # fmt: skip
    grey, coloured = (
        ImageStat.Stat(results[name].convert("HSV")).extrema[1][1]
        for name in ("trip one.png", "trip two.png")
    )
    assert grey < 10 and coloured > 150
    assert not any(picture.getexif() for picture in results.values())
    assert {path.name: path.read_bytes() for path in media.glob("trip*.jpg")} == before

    page.get_by_role("button", name="Open Gallery").click()
    page.get_by_role("searchbox").fill("trip one.png")
    expect(page.get_by_role("button", name="trip one.png")).to_be_visible()


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_exports_are_downloaded_saved_or_both(open_page: OpenPage, media: Path, size: dict[str, Any]) -> None:
    page = open_page("#/gallery", **size)
    from_gallery(page, "trip one", "trip two")
    section(page, "Export")
    ways = page.get_by_role("group", name="Save results to")
    expect(ways.get_by_role("button", name="Save to folder")).to_have_attribute("aria-pressed", "true")
    ways.get_by_role("button", name="Both").click()
    expect(ways.get_by_role("button", name="Both")).to_be_focused()
    expect(page.get_by_role("group", name="Several files").get_by_role("button", name="One ZIP file")).to_have_attribute("aria-pressed", "true")  # fmt: skip
    assert page.evaluate(CHECK_DESIGN) == []
    with page.expect_download() as given:
        page.get_by_role("button", name="Export 2 pictures").click()
    with zipfile.ZipFile(given.value.path()) as archive:
        assert archive.namelist() == ["trip one.jpg", "trip two.jpg"]
        assert archive.read("trip one.jpg") == (media / "Edited" / "trip one.jpg").read_bytes()
    assert page.evaluate(CHECK_DESIGN) == []
    with page.expect_download() as single:
        page.get_by_role("button", name="Download: trip two.jpg").click()
    assert single.value.suggested_filename == "trip two.jpg"
    page.get_by_role("button", name="Keep editing").click()

    # Only to this device, one by one. The choice is still there after loading the page again.
    section(page, "Export")
    ways.get_by_role("button", name="Download now").click()
    page.get_by_role("button", name="Separately").click()
    assert page.evaluate(CHECK_DESIGN) == []
    page.reload()
    section(page, "Export")
    expect(page.get_by_role("button", name="Separately")).to_have_attribute("aria-pressed", "true")
    names: list[str] = []
    page.on("download", lambda file: names.append(file.suggested_filename))
    page.get_by_role("button", name="Export 2 pictures").click()
    expect(page.get_by_role("heading", name="Finished")).to_be_visible(timeout=20_000)
    page.wait_for_timeout(1500)
    assert sorted(names) == ["trip one.jpg", "trip two.jpg"]
    assert len(list((media / "Edited").iterdir())) == 2


def test_every_step_can_be_taken_back(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/gallery")
    from_gallery(page, "trip one", "trip two")
    undo, redo = (page.get_by_role("button", name=name, exact=True) for name in ("Undo", "Redo"))
    expect(undo).to_be_disabled()
    section(page, "Adjust")
    slide(page, "Contrast", 40)
    unfold(page, "Fine adjustments")
    slide(page, "Shadows", 30)
    assert edits(page) == {"shared": {"contrast": 40, "shadows": 30}, "own": {}}
    page.get_by_role("button", name="Reset shadows").click()
    assert edits(page) == {"shared": {"contrast": 40}, "own": {}}
    page.keyboard.press("Control+z")
    assert edits(page)["shared"] == {"contrast": 40, "shadows": 30}
    undo.click()
    undo.click()
    assert edits(page)["shared"] == {}
    page.keyboard.press("Control+Shift+z")
    redo.click()
    assert edits(page)["shared"] == {"contrast": 40, "shadows": 30}
    page.get_by_role("button", name="Reset everything").click()
    assert edits(page)["shared"] == {}
    undo.click()

    # Copy the edits of one picture into the other one.
    page.get_by_role("button", name="Only this one").click()
    unfold(page, "Fine adjustments")
    slide(page, "Fade", 50)
    page.get_by_role("button", name="Copy edits").click()
    page.get_by_role("group", name="Pictures").get_by_role("button", name="trip two.jpg").click()
    expect(page.get_by_role("slider", name="Fade")).to_have_value("0")
    page.get_by_role("button", name="Paste edits").click()
    expect(page.get_by_role("slider", name="Fade")).to_have_value("50")
    assert sorted(recipe["fade"] for recipe in edits(page)["own"].values()) == [50, 50]
    page.get_by_role("button", name="Discard them").click()
    expect(page.get_by_role("slider", name="Fade")).to_have_value("0")
    page.get_by_role("group", name="Pictures").get_by_role(
        "button", name="trip one.jpg, with own edits"
    ).click()
    page.get_by_role("button", name="Use them for all").click()
    assert edits(page) == {"shared": {"contrast": 40, "shadows": 30, "fade": 50}, "own": {}}


def test_a_late_preview_does_not_undo_a_drag(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/gallery")
    from_gallery(page, "trip one")
    expect(page.get_by_role("group", name="Pictures")).to_be_hidden()
    held: list[Any] = []
    page.route("**/api/addons/editor/preview", held.append)
    section(page, "Adjust")
    slide(page, "Saturation", -100)
    section(page, "Crop")
    box = page.get_by_role("button", name="Bottom right corner").bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(box["x"] - 100, box["y"] - 60, steps=4)
    assert held
    for route in held:
        route.continue_()
    page.wait_for_function(
        f"() => {{ const [r, g, b] = ({PIXEL})([0.1, 0.1]); return Math.abs(r - b) < 8; }}"
    )
    page.mouse.up()
    frame = next(iter(edits(page)["own"].values()))["crop"]
    assert 0.4 < frame[2] < 0.95 and 0.4 < frame[3] < 0.95


def test_before_and_after_zoom_and_the_frame(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/gallery")
    from_gallery(page, "trip one")
    expect(page.get_by_role("group", name="Pictures")).to_be_hidden()  # Nothing to choose from.
    red = page.evaluate(PIXEL, [0.1, 0.1])
    assert red[0] > 190 and red[2] < 60
    section(page, "Adjust")
    slide(page, "Saturation", -100)
    page.wait_for_function(
        f"() => {{ const [r, g, b] = ({PIXEL})([0.1, 0.1]); return Math.abs(r - b) < 8; }}"
    )
    before = page.get_by_role("button", name="Before", exact=True)
    before.click()  # One press is enough, nothing has to be held.
    expect(before).to_have_attribute("aria-pressed", "true")
    page.wait_for_function(f"() => {{ const [r, g, b] = ({PIXEL})([0.1, 0.1]); return r - b > 150; }}")
    before.click()
    page.wait_for_function(
        f"() => {{ const [r, g, b] = ({PIXEL})([0.1, 0.1]); return Math.abs(r - b) < 8; }}"
    )

    picture = page.locator(".ed-picture")
    page.get_by_role("button", name="Larger").click()
    assert "scale(1.5)" in picture.get_attribute("style")
    page.get_by_role("group", name="Preview").focus()
    page.keyboard.press("ArrowRight")
    assert "translate(-40px" in picture.get_attribute("style")
    page.keyboard.press("Escape")  # Back to the whole picture, not to another page.
    assert not picture.get_attribute("style") and page.url.endswith("#/editor/edit")

    section(page, "Crop")
    corner = page.get_by_role("button", name="Bottom right corner")
    box = corner.bounding_box()
    page.mouse.move(box["x"] + box["width"] - 2, box["y"] + box["height"] - 2)
    page.mouse.down()
    page.mouse.move(box["x"] - 100, box["y"] - 60, steps=4)
    page.mouse.up()
    frame = next(iter(edits(page)["own"].values()))["crop"]
    assert (
        "crop" not in edits(page)["shared"]
        and frame[:2] == [0, 0]
        and 0.4 < frame[2] < 0.95
        and 0.4 < frame[3] < 0.95
    )
    corner.press("Enter")
    corner.press("ArrowLeft")
    assert next(iter(edits(page)["own"].values()))["crop"][2] == pytest.approx(frame[2] - 0.01, abs=1e-4)
    page.get_by_role("button", name="Reset this section").click()
    assert edits(page) == {"shared": {"saturation": -100}, "own": {}}


def test_a_picture_from_this_device_becomes_a_watermark(open_page: OpenPage, media: Path) -> None:
    data = io.BytesIO()
    Image.new("RGBA", (200, 100), (255, 0, 255, 255)).save(data, "PNG")
    page = open_page("#/gallery", expect="status of 400")
    from_gallery(page, "trip one")
    section(page, "Effects")
    unfold(page, "Watermark")
    page.get_by_role("button", name="Picture", exact=True).click()
    page.get_by_role("button", name="Choose picture").click()
    page.locator("dialog input[type=file]").set_input_files(
        {"name": "logo.png", "mimeType": "image/png", "buffer": data.getvalue()}
    )
    expect(page.locator(".ed-panel").get_by_text("logo.png")).to_be_visible()
    page.get_by_role("button", name="Middle centre").click()
    slide(page, "Opacity", 100)
    page.wait_for_function(
        f"() => {{ const [r, g, b] = ({PIXEL})([0.5, 0.5]); return r > 240 && g < 15 && b > 240; }}"
    )
    # The upload is gone tomorrow, so it cannot become part of a preset.
    section(page, "Effects")
    page.get_by_role("button", name="Save as preset").click()
    page.get_by_role("textbox", name="Name").fill("Logo")
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    expect(page.get_by_role("alert")).to_contain_text("Put it into your Gallery")


def test_other_pictures_never_replace_edits_without_asking(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/gallery")
    from_gallery(page, "trip one")
    section(page, "Adjust")
    slide(page, "Contrast", 40)
    page.get_by_role("link", name="Gallery").click()
    page.get_by_role("button", name="Stop selecting").click()
    page.get_by_role("button", name="Select", exact=True).click()
    page.get_by_role("button", name="trip two.jpg").click()
    page.get_by_role("button", name="Use in another tool").click()
    page.get_by_role("dialog").get_by_role("button", name="Edit").click()
    page.get_by_role("dialog").get_by_role("button", name="Cancel").click()
    expect(page.get_by_role("heading", name="trip one.jpg")).to_be_visible()
    assert edits(page)["shared"] == {"contrast": 40}


def test_the_rules_for_edits(open_page: OpenPage) -> None:
    """Turning and flipping move the frame along. Shared changes never remove what other pictures have."""
    page = open_page("#/editor")
    result = page.evaluate("""async () => {
      const { change, turn, flip, recipeOf, moveFrame, middleFrame } = await import('/addons/editor/edits.js');
      const start = { shared: { contrast: 5, angle: 3 }, own: { a: { crop: [0.1, 0.2, 0.3, 0.4], contrast: 9 }, b: { contrast: 7 } } };
      let round = start;
      for (let step = 0; step < 4; step += 1) round = turn(round, 'a', true, 1);
      return {
        shared: change(start, 'a', { contrast: 1 }, true),
        single: change(start, 'a', { contrast: 1 }, false).own.a.contrast,
        back: change(start, 'a', { contrast: 5 }, false).own.a,
        right: turn(start, 'a', true, 1),
        left: turn(turn(start, 'a', true, 1), 'a', true, -1),
        round, start,
        flipped: flip(start, 'a', true, false),
        twice: flip(flip(start, 'a', true, true), 'a', true, true),
        both: recipeOf(flip(flip(start, 'a', false, true), 'a', false, false), 'a'),
        corner: moveFrame([0.2, 0.2, 0.4, 0.4], 'top-left', -5, -5, 0),
        small: moveFrame([0.2, 0.2, 0.4, 0.4], 'bottom-right', -5, -5, 0),
        ratio: moveFrame([0, 0, 0.5, 0.25], 'bottom-right', 5, 0, 0.5),
        middle: middleFrame(2, [1, 1]),
      };
    }""")
    assert result["shared"]["shared"]["contrast"] == 1
    assert result["shared"]["own"] == {"a": {"crop": [0.1, 0.2, 0.3, 0.4]}, "b": {"contrast": 7}}
    assert result["single"] == 1 and "contrast" not in result["back"]
    assert result["right"]["shared"]["turn"] == 90 and result["right"]["own"]["a"]["crop"] == [
        0.4,
        0.1,
        0.4,
        0.3,
    ]
    assert result["left"] == result["round"] == result["twice"] == result["start"]
    assert result["flipped"]["shared"] == {"contrast": 5, "angle": -3, "mirror": True}
    assert result["flipped"]["own"]["a"]["crop"] == [0.6, 0.2, 0.3, 0.4]
    assert (result["both"]["turn"], result["both"]["mirror"], result["both"]["angle"]) == (180, False, 3)
    assert result["corner"] == [0, 0, 0.6, 0.6] and result["small"] == [0.2, 0.2, 0.05, 0.05]
    assert result["ratio"] == [0, 0, 1, 0.5] and result["middle"] == [0.25, 0, 0.5, 1]


def test_everything_works_with_nothing_but_a_gamepad(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/")
    page.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.locator(".addon-card").first).to_be_visible()
    pad = Pad(page)
    pad.go_to("Compressor", ("DOWN",))
    pad.go_to("Editor", ("RIGHT", "DOWN"))
    pad.press("A")
    expect(page.get_by_role("button", name="From Gallery")).to_be_focused()
    pad.press("A")
    expect(page.get_by_role("dialog")).to_be_visible()
    pad.go_to("Search by name", ("UP",))
    pad.press("A")
    pad.type("trip")
    pad.press("START")
    expect(page.get_by_text("3 files", exact=True)).to_be_visible()
    for name in ("trip one.jpg", "trip two.jpg"):
        pad.walk_to(name)
        pad.press("A")
    pad.go_to("Use 2 files", ("DOWN", "RIGHT"))
    pad.press("A")
    pad.go_to("Edit 2 pictures")
    pad.press("A")
    expect(page.locator(".ed-picture > canvas")).to_be_visible()
    expect(page.locator(".prompts")).to_contain_text("Before")

    # A preset, then the shoulder buttons to the other tools.
    pad.walk_to("Vivid")
    pad.press("A")
    assert edits(page)["shared"]["vibrance"] == 42
    pad.press("LB")
    expect(page.get_by_role("slider", name="Brightness")).to_be_focused()
    pad.press("RIGHT", "RIGHT", "RT", "LT", "LT")
    assert edits(page)["shared"]["exposure"] == 5 + 10 - 1
    pad.press("X")
    expect(page.get_by_role("button", name="Before", exact=True)).to_have_attribute("aria-pressed", "true")
    pad.press("X", "Y")
    assert edits(page)["shared"]["exposure"] == 5

    # The frame: take a corner, move it, let it go.
    pad.press("LB")
    pad.walk_to("Turn right")
    pad.press("A")
    assert edits(page)["shared"]["turn"] == 90
    page.wait_for_function(
        "() => { const seen = document.querySelector('.ed-picture > canvas'); return seen.height > seen.width; }"
    )
    page.get_by_role("button", name="Top left corner").focus()
    pad.press("A", "RIGHT", "RIGHT", "DOWN", "B")
    assert next(iter(edits(page)["own"].values()))["crop"] == [0.02, 0.01, 0.98, 0.99]
    assert page.url.endswith("#/editor/edit")
    pad.press("RIGHT")
    assert pad.focused() == "Top right corner"

    # The other picture, from the row of pictures.
    pad.walk_to("trip two.jpg")
    pad.press("RB")
    expect(page.get_by_text(re.compile("^2 of 2"))).to_be_visible()

    # A text on the pictures, typed on the screen.
    pad.walk_to("Effects")
    pad.press("A")
    pad.walk_to("Watermark")
    pad.press("A")
    pad.press("RT")  # Zoom in, and B goes back to the whole picture.
    assert "scale" in page.locator(".ed-picture").get_attribute("style")
    pad.press("B")
    assert not page.locator(".ed-picture").get_attribute("style") and page.url.endswith("#/editor/edit")
    pad.walk_to("Text")
    pad.press("A")
    expect(page.get_by_role("textbox", name="Text")).to_be_focused()
    pad.press("A")
    pad.type("Me 26")
    pad.press("START")
    assert edits(page)["shared"]["mark"]["text"] == "Me 26"

    # A preset with a name.
    pad.walk_to("Effects")
    pad.press("A")
    pad.walk_to("Save as preset")
    pad.press("A", "A")
    pad.type("Mine")
    pad.press("START")  # Done, which also saves.
    expect(page.get_by_role("group", name="Presets").get_by_role("button", name="Mine")).to_be_visible()
    expect(page.get_by_role("dialog")).to_have_count(0)

    pad.walk_to("Export")
    pad.press("A")
    pad.walk_to("Export 2 pictures")
    pad.press("A")
    expect(page.get_by_role("heading", name="Finished")).to_be_visible(timeout=20_000)
    assert sorted(path.name for path in (media / "Edited").iterdir()) == ["trip one.jpg", "trip two.jpg"]


def test_files_are_selected_in_the_gallery_with_a_gamepad(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/gallery")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    page.get_by_role("searchbox").fill("trip")
    expect(page.get_by_text("3 files", exact=True)).to_be_visible()
    pad = Pad(page)
    expect(page.get_by_role("button", name="trip one.jpg")).to_be_visible()
    pad.walk_to("Select")
    pad.press("A")
    wait_for(lambda: pad.focused().startswith("trip"))  # The list may just load again.
    pad.press("A", "RIGHT", "A", "RIGHT", "A", "A")  # The last one is taken back.
    expect(page.get_by_text("2 selected", exact=True)).to_be_visible()
    assert page.locator('.tile[aria-pressed="true"]').count() == 2
    assert page.evaluate(CHECK_DESIGN) == []
    pad.press("B")  # Leaves the selection, not the page.
    expect(page.get_by_text("2 selected", exact=True)).to_be_hidden()
    assert page.url.endswith("#/gallery") and page.locator(".tile[aria-pressed]").count() == 0
    pad.press("A")
    expect(page.locator("dialog[open]")).to_be_visible()  # Files open as usual again.


def test_a_file_can_be_selected_before_its_picture_is_there(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/gallery")
    page.get_by_role("searchbox").fill("trip")
    expect(page.get_by_text("3 files", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name="trip one.jpg")).to_be_visible()
    held: list[Any] = []
    page.route("**/gallery/items?*", held.append)
    with page.expect_request("**/gallery/items?*"):  # The new list is there, but not its files.
        page.get_by_role("searchbox").fill("trip t")
    page.get_by_role("button", name="Select", exact=True).click()
    page.locator(".tile").nth(0).click()
    page.locator(".tile").nth(1).dblclick()  # Taken back at once.
    assert held
    # This also lets the held request go on. Veil may still look through the folder, and then asks again.
    page.unroute("**/gallery/items?*")
    expect(page.get_by_text("1 selected", exact=True)).to_be_visible()
    expect(page.locator('.tile[aria-pressed="true"]')).to_have_count(1)


def test_the_editor_fits_a_phone_on_its_side(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/gallery", viewport={"width": 740, "height": 360}, has_touch=True, is_mobile=True)
    from_gallery(page, "trip one", "trip two")
    for name in ("Crop", "Adjust", "Effects", "Export"):
        section(page, name)
        assert page.evaluate(CHECK_DESIGN) == [], name
    # The picture and the tools are side by side, so changes can be seen.
    boxes = [page.locator(place).bounding_box() for place in (".ed-stage", ".ed-panel")]
    assert boxes[0]["x"] + boxes[0]["width"] <= boxes[1]["x"] and boxes[0]["height"] >= 140


def test_a_new_list_keeps_the_focus_in_the_gallery(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/gallery")
    page.get_by_role("searchbox").fill("trip")
    expect(page.get_by_text("3 files", exact=True)).to_be_visible()
    with page.expect_response(lambda reply: reply.url.endswith("/gallery/browse")):
        page.get_by_role("searchbox").fill("trip tw")
        page.locator(".tile").nth(1).focus()  # The answer comes when the focus is in the grid already.
    expect(page.get_by_text("1 file", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name="trip two.jpg")).to_be_focused()
