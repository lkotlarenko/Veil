# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What files say about themselves, in the browser: seen, changed and removed, for every kind of file."""

# ruff: noqa: F811 - fixtures
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest
from PIL import ExifTags, Image

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad
from tests.test_editor_engine import corners, save, with_details
from tests.test_ui_editor import DESKTOP, expect, from_gallery, media, section, unfold  # noqa: F401
from tests.test_ui_sound import from_gallery as sounds_from_gallery
from tests.test_ui_sound import talks  # noqa: F401
from tests.tools import needs_tools

NARROW = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
EVIL = "<img src=x onerror=alert(1)> = ; # -map"


def shot(page: Any, name: str) -> None:
    if folder := os.environ.get("SHOTS"):
        page.wait_for_timeout(300)
        page.screenshot(path=Path(folder) / f"details-{name}.png")


def placed(path: Path) -> None:
    """A photo that tells where it was taken, and what somebody wrote into it."""
    exif = with_details()
    exif.get_ifd(ExifTags.IFD.GPSInfo).update({3: "E", 4: (2.0, 21.0, 0.0)})
    exif[ExifTags.Base.ImageDescription] = EVIL
    save(corners((800, 400)), path, quality=95, exif=exif.tobytes())


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [DESKTOP, NARROW], ids=["desktop", "narrow"])
def test_a_photo_is_looked_at_and_its_details_are_replaced(
    open_page: OpenPage, media: Path, theme: str, size: dict[str, Any]
) -> None:
    placed(media / "trip one.jpg")
    name = f"{theme}-{size['viewport']['width']}"
    before = (media / "trip one.jpg").read_bytes()
    page = open_page("#/gallery", color_scheme=theme, **size)
    from_gallery(page, "trip one")
    section(page, "Export")
    unfold(page, "Details inside the file")
    expect(page.get_by_role("switch", name="Remove all details")).to_be_checked()
    page.get_by_role("button", name="Show everything in the file").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_text("Latitude 48.858333, longitude 2.35")).to_be_visible()
    expect(dialog.get_by_text("SecretCamera")).to_be_visible()
    expect(dialog.get_by_text("North or south")).to_be_visible()
    expect(dialog.get_by_text(EVIL).first).to_be_visible()
    shot(page, f"{name}-dialog")
    assert page.evaluate(CHECK_DESIGN) == []
    page.keyboard.press("Escape")

    # What will be removed is not shown as if it stayed.
    description = page.get_by_role("textbox", name="Description")
    expect(description).to_have_value("")
    expect(page.get_by_text("This file tells where it was made.")).to_be_hidden()
    page.get_by_role("switch", name="Remove all details").uncheck()
    expect(description).to_have_value(EVIL)
    expect(page.get_by_text("This file tells where it was made.")).to_be_visible()
    expect(page.get_by_role("textbox", name="Album")).to_be_hidden()
    page.get_by_role("switch", name="Remove all details").check()
    page.get_by_role("textbox", name="Title").fill("Holiday")
    page.get_by_role("textbox", name="Date").fill("yesterday")
    shot(page, f"{name}-fields")
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("textbox", name="Date").fill("2026-05-24")
    page.get_by_role("button", name="Save with these details only").click()
    expect(page.get_by_role("heading", name="Finished")).to_be_visible(timeout=20_000)
    (made,) = (media / "Edited").iterdir()
    data = made.read_bytes()
    assert b"SecretCamera" not in data and b"Holiday" in data and b"onerror" not in data
    assert Image.open(made).tobytes() == Image.open(media / "trip one.jpg").tobytes()
    assert (media / "trip one.jpg").read_bytes() == before
    page.get_by_role("button", name="Keep editing").click()
    expect(page.locator(".ed-picture > canvas")).to_be_visible()


def test_a_wrong_date_is_explained(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/gallery", expect="status of 400")
    from_gallery(page, "trip one")
    section(page, "Export")
    unfold(page, "Details inside the file")
    page.get_by_role("textbox", name="Date").fill("yesterday")
    page.get_by_role("button", name="Save with these details only").click()
    expect(page.get_by_role("alert").filter(has_text="2026-")).to_be_visible()


@needs_tools
def test_a_sound_keeps_its_details_until_somebody_removes_them(open_page: OpenPage, talks: Path) -> None:
    page = open_page("#/gallery")
    sounds_from_gallery(page, "talk one")
    section(page, "Export")
    unfold(page, "Details inside the file")
    title = page.get_by_role("textbox", name="Title")
    expect(title).to_have_value("First talk")
    expect(page.get_by_role("textbox", name="Author")).to_be_visible()
    page.get_by_role("button", name="WAV", exact=False).click()
    expect(page.get_by_role("textbox", name="Author")).to_be_hidden()  # Such files have no place for it.
    page.get_by_role("textbox", name="Artist").fill(EVIL)
    page.reload()  # Nothing is lost.
    section(page, "Export")
    unfold(page, "Details inside the file")
    expect(page.get_by_role("textbox", name="Artist")).to_have_value(EVIL)
    page.get_by_role("switch", name="Remove all details").check()
    expect(title).to_have_value("")
    page.get_by_role("button", name="Save with these details only").click()
    expect(page.get_by_role("heading", name="Finished")).to_be_visible(timeout=40_000)
    (made,) = (talks / "Edited").iterdir()
    assert b"First talk" not in made.read_bytes() and EVIL.encode() in made.read_bytes()


def test_details_with_nothing_but_a_gamepad(open_page: OpenPage, media: Path) -> None:
    placed(media / "trip one.jpg")
    page = open_page("#/gallery")
    from_gallery(page, "trip one")
    section(page, "Export")
    page.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.locator(".ed-picture > canvas")).to_be_visible()
    pad = Pad(page)
    pad.press("DOWN")
    pad.walk_to("Export")
    pad.press("A")
    pad.walk_to("Details inside the file")
    pad.press("A")
    pad.walk_to("Show everything in the file")
    pad.press("A")
    expect(page.get_by_role("dialog")).to_be_visible()
    pad.press("B")
    expect(page.get_by_role("dialog")).to_be_hidden()
    assert pad.focused() == "Show everything in the file"
    pad.walk_to("Title")
    pad.press("A")
    pad.type("hi")
    pad.press("START")
    expect(page.get_by_role("textbox", name="Title")).to_have_value("hi")
    pad.walk_to("Save with these details only")
    pad.press("A")
    expect(page.get_by_role("heading", name="Finished")).to_be_visible(timeout=20_000)


def test_a_moving_picture_still_moves_without_its_details(open_page: OpenPage, media: Path) -> None:
    frames = [Image.new("RGB", (120, 80), colour) for colour in ((200, 0, 0), (0, 200, 0), (0, 0, 200))]
    frames[0].save(
        media / "trip gif.gif", save_all=True, append_images=frames[1:], duration=100, comment=b"SecretNote"
    )
    page = open_page("#/gallery", expect="status of 400")
    page.get_by_role("searchbox").fill("trip gif")
    page.get_by_role("button", name="Select", exact=True).click()
    page.get_by_role("button", name="trip gif.gif, moving picture", exact=True).click()
    page.get_by_role("button", name="Use in another tool").click()
    page.get_by_role("dialog").get_by_role("button", name="Edit").click()
    section(page, "Export")
    unfold(page, "Details inside the file")
    expect(page.get_by_text("A moving picture that you export never has details.")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="Show everything in the file").click()
    expect(page.get_by_role("dialog").get_by_text("SecretNote")).to_be_visible()
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Save with these details only").click()
    expect(page.get_by_role("heading", name="Finished")).to_be_visible(timeout=20_000)
    (made,) = (media / "Edited").iterdir()
    assert b"SecretNote" not in made.read_bytes()
    with Image.open(made) as result:
        assert getattr(result, "n_frames", 1) == 3
