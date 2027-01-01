# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Arrows, boxes and texts on a picture, and the tools of the Editor at the bottom of a phone."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad
from tests.test_editor_engine import near
from tests.test_ui_editor import DESKTOP, PHONE, PIXEL, edits, expect, from_gallery, media, section
from veil.addons.editor.notes import INKS

__all__ = ["media"]
SMALL = {"viewport": {"width": 320, "height": 568}, "has_touch": True, "is_mobile": True}
BOXES = """() => Object.fromEntries(['.ed-stage', '.ed-sheet', '.ed-tabs', '.ed-head'].map(name => {
  const box = [...document.querySelectorAll(name)].find(item => item.checkVisibility())?.getBoundingClientRect(); return [name, box && [box.top, box.bottom, box.height]]; }))"""


def look(page: Any, name: str) -> None:
    if folder := os.environ.get("VEIL_SCREENS"):
        page.wait_for_timeout(400)
        page.screenshot(path=Path(folder) / f"{name}.png")
    assert page.evaluate(CHECK_DESIGN) == [], name


def notes(page: Any) -> list[dict[str, Any]]:
    (own,) = edits(page)["own"].values()
    return list(own["notes"])


def seen(page: Any, across: float, down: float, ink: str) -> None:
    for _ in range(50):
        if near(page.evaluate(PIXEL, [across, down]), INKS[ink]):
            return
        page.wait_for_timeout(100)
    raise AssertionError((ink, page.evaluate(PIXEL, [across, down])))


def drag(page: Any, item: Any, right: float, down: float) -> None:
    box = item.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + right / 2, y + down / 2)
    page.mouse.move(x + right, y + down)
    page.mouse.up()


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_a_picture_gets_an_arrow_a_box_and_a_text(open_page: OpenPage, media: Path, size: Any) -> None:
    name = "phone" if size is PHONE else "desktop"
    page = open_page("#/gallery", **size)
    from_gallery(page, "trip one", "trip two")
    section(page, "Notes")
    look(page, f"notes-empty-{name}")
    add = page.get_by_role("group", name="Add")
    add.get_by_role("button", name="Arrow").click()
    (arrow,) = notes(page)
    assert arrow["colour"] == "red" and arrow["kind"] == "arrow"
    x, y, to_x, to_y = arrow["line"]
    seen(page, (x + to_x) / 2, (y + to_y) / 2, "red")
    drag(page, page.get_by_role("button", name="Tip of the arrow"), 40, 30)
    (moved,) = notes(page)
    assert moved["line"][:2] == arrow["line"][:2] and moved["line"][2] > to_x and moved["line"][3] > to_y
    page.get_by_role("button", name="Blue", exact=True).click()
    page.get_by_role("slider", name="Thickness").fill("8")
    assert notes(page)[0]["colour"] == "blue" and notes(page)[0]["thick"] == 8
    add.get_by_role("button", name="Box").click()
    add.get_by_role("button", name="Text").click()
    expect(page.get_by_role("textbox", name="Text")).to_be_focused()
    page.keyboard.type("Look at <this>")
    look(page, f"notes-{name}")
    assert [note["kind"] for note in notes(page)] == ["arrow", "box", "text"]
    assert notes(page)[2]["text"] == "Look at <this>"
    left, top, width, _ = notes(page)[2]["box"]
    seen(page, left + width / 2, top + 0.02, "blue")  # The plate behind the text.
    # Only this picture has them, and undo takes them back one by one.
    assert len(edits(page)["own"]) == 1 and edits(page)["shared"] == {}
    page.get_by_role("group", name="Add").get_by_role("button", name="Delete").click()
    assert len(notes(page)) == 2
    page.get_by_role("button", name="Undo").click()
    assert len(notes(page)) == 3


def test_notes_with_nothing_but_keys(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/gallery", **DESKTOP)
    from_gallery(page, "trip one")
    section(page, "Notes")
    page.get_by_role("group", name="Add").get_by_role("button", name="Box").focus()
    page.keyboard.press("Enter")
    expect(page.get_by_role("button", name="Note 1, Box")).to_be_focused()
    before = notes(page)[0]["box"]
    page.keyboard.press("Enter")
    for _ in range(3):
        page.keyboard.press("ArrowRight")
    assert notes(page)[0]["box"][0] == pytest.approx(before[0] + 0.03)
    page.keyboard.press("Enter")
    page.keyboard.press("Delete")
    assert edits(page) == {"shared": {}, "own": {}}
    expect(page.get_by_role("group", name="Add").get_by_role("button", name="Arrow")).to_be_focused()


def test_an_arrow_with_a_gamepad(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/gallery", **DESKTOP)
    from_gallery(page, "trip one")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    section(page, "Notes")
    pad = Pad(page)
    page.get_by_role("group", name="Add").get_by_role("button", name="Arrow").focus()
    pad.press("A")
    expect(page.get_by_role("button", name="Note 1, Arrow")).to_be_focused()
    before = notes(page)[0]["line"]
    pad.press("RIGHT")
    expect(page.get_by_role("button", name="Tip of the arrow")).to_be_focused()
    pad.press("A")
    pad.press("RIGHT")
    assert notes(page)[0]["line"][2] > before[2] and notes(page)[0]["line"][:2] == before[:2]


@pytest.mark.parametrize("size", [PHONE, SMALL], ids=["phone", "small"])
def test_the_tools_are_at_the_bottom_of_a_phone(open_page: OpenPage, media: Path, size: Any) -> None:
    page = open_page("#/gallery", **size)
    from_gallery(page, "trip one")
    high = size["viewport"]["height"]
    section(page, "Adjust")
    found = page.evaluate(BOXES)
    assert found[".ed-stage"][1] <= found[".ed-sheet"][0] and found[".ed-sheet"][1] <= found[".ed-tabs"][0]
    assert found[".ed-tabs"][0] > high * 0.7 and found[".ed-stage"][2] >= high * 0.2
    assert page.evaluate("() => document.documentElement.scrollHeight <= innerHeight + 1"), "nothing scrolls"
    look(page, f"dock-{high}")
    # The picture stays in view while the last slider is used.
    page.locator(".ed-sheet").evaluate("sheet => { sheet.scrollTop = sheet.scrollHeight; }")
    assert page.evaluate(BOXES)[".ed-stage"] == found[".ed-stage"]
    page.get_by_role("group", name="Tools").get_by_role("button", name="Adjust").click()
    shut = page.evaluate(BOXES)
    assert not shut[".ed-sheet"] and shut[".ed-stage"][2] > found[".ed-stage"][2] * 1.5
    look(page, f"dock-shut-{high}")
    page.get_by_role("group", name="Tools").get_by_role("button", name="Crop").click()
    expect(page.get_by_role("button", name="9:16")).to_be_visible()
    page.get_by_role("button", name="9:16").click()
    expect(page.get_by_role("button", name="9:16")).to_have_attribute("aria-pressed", "true")
    look(page, f"dock-crop-{high}")


def test_news_do_not_cover_the_tools(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/gallery", **PHONE)
    from_gallery(page, "trip one")
    section(page, "Adjust")
    page.get_by_role("slider", name="Contrast").fill("40")
    page.locator(".ed-sheet").get_by_role("button", name="Reset everything").click()
    news = page.get_by_text(re.compile("All edits are gone"))
    expect(news).to_be_visible()
    assert news.bounding_box()["y"] < page.evaluate(BOXES)[".ed-stage"][1]
