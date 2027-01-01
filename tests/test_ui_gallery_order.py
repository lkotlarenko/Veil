# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Blurring everything at once, the quick filters and the size of the previews, in a real browser."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.files import picture
from tests.helpers import Browser
from veil.app import Application

expect = playwright.expect
PHONE: dict[str, Any] = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
SIZES = pytest.mark.parametrize("size", [{}, PHONE], ids=["desktop", "phone"])
BLURRED = (
    "() => [...document.querySelectorAll('.grid .tile img')].map(image => getComputedStyle(image).filter)"
)


@pytest.fixture
def media(filled: Application, tmp_path: Path) -> Path:
    for path in (tmp_path / "media").glob("picture *.png"):
        path.unlink()
    for name, (width, height) in {"tall": (40, 90), "wide": (90, 40), "square": (50, 50)}.items():
        (tmp_path / "media" / f"{name}.png").write_bytes(picture(width, width, height))
    (tmp_path / "media" / "holiday" / "beach.en.srt").write_text("1\n")
    return tmp_path / "media"


def blurs(page: Any) -> set[bool]:
    page.locator(".tile img.ready").first.wait_for()
    return {value.startswith("blur(") for value in page.evaluate(BLURRED)}


@SIZES
def test_one_press_blurs_every_preview(open_page: OpenPage, media: Path, size: dict[str, Any]) -> None:
    page = open_page("#/gallery", **size)
    button = page.get_by_role("button", name="Blur", exact=True)
    expect(button).to_have_attribute("aria-pressed", "false")
    assert blurs(page) == {False}
    button.click()
    expect(button).to_have_attribute("aria-pressed", "true")
    assert blurs(page) == {True}
    assert page.evaluate(CHECK_DESIGN) == []
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.get_by_role("button", name="Albums").click()
    page.get_by_role("button", name="All files").click()
    page.reload()
    expect(button).to_have_attribute("aria-pressed", "true")
    assert blurs(page) == {True}, "it stays until somebody ends it"


def test_the_key_b_does_the_same_unless_somebody_writes(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/gallery")
    button = page.get_by_role("button", name="Blur", exact=True)
    page.locator(".tile").first.focus()
    page.keyboard.press("b")
    expect(button).to_have_attribute("aria-pressed", "true")
    page.get_by_role("searchbox").focus()
    page.keyboard.type("b")
    expect(button).to_have_attribute("aria-pressed", "true")
    page.get_by_role("searchbox").fill("")
    # In the viewer, too. Its own button and the one behind it always say the same.
    page.locator(".tile").first.click()
    inside = page.get_by_role("dialog").get_by_role("button", name="Blur", exact=True)
    expect(inside).to_have_attribute("aria-pressed", "true")
    page.keyboard.press("b")
    expect(inside).to_have_attribute("aria-pressed", "false")
    page.keyboard.press("Escape")
    expect(button).to_have_attribute("aria-pressed", "false")


def test_a_gamepad_blurs_with_its_right_stick(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/gallery")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    button = page.get_by_role("button", name="Blur", exact=True)
    expect(button).to_have_attribute("aria-pressed", "false")
    pad = Pad(page)
    pad.press("R3")
    expect(page.get_by_text("Pictures and videos are blurred.")).to_be_visible()
    expect(button).to_have_attribute("aria-pressed", "true")
    # The right stick moves the pointer. Pressing it by accident then never shows what is hidden.
    pad.press("SELECT", "R3")
    expect(button).to_have_attribute("aria-pressed", "true")
    pad.press("SELECT", "R3")
    expect(button).to_have_attribute("aria-pressed", "false")


def test_the_button_can_be_hidden_and_the_key_stays(
    open_page: OpenPage, browser: Browser, media: Path
) -> None:
    reply = browser.post("/api/settings", {"addon": "gallery", "values": {"blur_button": False}})
    assert reply.status == 200
    page = open_page("#/gallery")
    page.locator(".tile").first.focus()
    expect(page.get_by_role("button", name="Blur", exact=True)).to_have_count(0)
    page.keyboard.press("b")
    assert blurs(page) == {True}


@SIZES
def test_quick_filters_are_one_press_away(
    open_page: OpenPage, media: Path, filled: Application, size: dict[str, Any]
) -> None:
    films = 1 if filled.binaries.find("ffprobe") else 0  # Only FFmpeg knows the shape of a film.
    page = open_page("#/gallery", **size)
    quick = page.get_by_role("group", name="Quick filters")
    tiles = page.get_by_role("group", name="Files", exact=True).locator(".tile")
    for name, count in (
        ("Portrait", 1),
        ("Landscape", 1 + films),
        ("With subtitles", 1),
        ("With a description", 0),
    ):
        chip = quick.get_by_role("button", name=name, exact=True)
        chip.click()
        expect(chip).to_have_attribute("aria-pressed", "true")
        expect(tiles).to_have_count(count)
        assert page.evaluate(CHECK_DESIGN) == []
        chip.click()
        expect(chip).to_have_attribute("aria-pressed", "false")
    quick.get_by_role("button", name="Pictures", exact=True).click()
    expect(
        page.get_by_text("4 files", exact=True)
    ).to_be_visible()  # A phone only draws the cards near the screen.
    quick.get_by_role("button", name="Videos", exact=True).click()
    expect(tiles).to_have_count(1)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


@SIZES
def test_previews_have_three_sizes(open_page: OpenPage, media: Path, size: dict[str, Any]) -> None:
    page = open_page("#/gallery", **size)
    tile = page.get_by_role("group", name="Files", exact=True).locator(".tile").first
    tile.wait_for()
    seen = {}
    for name in ("Small", "Large", "Medium"):
        page.get_by_role("button", name="Sort and filter").click()
        dialog = page.get_by_role("dialog")
        dialog.get_by_role("group", name="Size of the previews").get_by_role("button", name=name).click()
        assert page.evaluate(CHECK_DESIGN) == []
        page.keyboard.press("Escape")
        page.wait_for_function("() => !document.querySelector('dialog[open]')")
        page.wait_for_timeout(100)
        seen[name] = tile.bounding_box()["width"]
    # On a phone, one card already takes the whole width.
    assert 44 <= seen["Small"] < seen["Medium"] and (seen["Medium"] < seen["Large"] or size["viewport"]["width"] < 500)  # fmt: skip
    page.keyboard.press("+")
    page.wait_for_timeout(100)
    assert tile.bounding_box()["width"] == seen["Large"]
    page.reload()
    tile.wait_for()
    assert tile.bounding_box()["width"] == pytest.approx(seen["Large"], abs=10), "it stays for the next visit"
