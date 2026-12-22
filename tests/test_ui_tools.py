# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Compressor, Converter and handing files over, in a real browser."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from tests.browser import (  # type: ignore[attr-defined]
    CHECK_DESIGN,
    OpenPage,
    playwright,
)
from tests.test_media_tools import photo
from tests.tools import needs_tools, use_tools
from veil.app import Application

expect = playwright.expect
DESKTOP = {"viewport": {"width": 1280, "height": 800}}
PHONE = {"viewport": {"width": 360, "height": 740}, "has_touch": True, "is_mobile": True}


@pytest.fixture
def media(filled: Application, tmp_path: Path) -> Path:
    photo(tmp_path / "media" / "holiday photo.jpg")
    return tmp_path / "media"


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_the_homepage_groups_the_addons(open_page: OpenPage, size: dict[str, Any]) -> None:
    page = open_page("#/", **size)
    groups = page.locator(".home .group")
    expect(groups.nth(0).get_by_role("heading", name="Browse", exact=True)).to_be_visible()
    expect(groups.nth(1).get_by_role("heading", name="Media tools")).to_be_visible()
    expect(groups.nth(1).get_by_role("link", name="Compressor")).to_be_visible()
    for picture in page.locator(".addon-card svg").all():
        expect(picture).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []


@needs_tools
@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_a_picture_goes_from_the_gallery_through_the_compressor(
    open_page: OpenPage, filled: Application, media: Path, theme: str, size: dict[str, Any]
) -> None:
    use_tools(filled)
    page = open_page("#/gallery", color_scheme=theme, **size)

    def check(place: str) -> None:
        assert page.evaluate(CHECK_DESIGN) == [], place

    page.get_by_role("searchbox").fill("holiday photo")
    page.get_by_role("button", name="holiday photo.jpg").click()
    page.get_by_role("button", name="Use in another tool").click()
    check("choice of tools")
    page.get_by_role("dialog").get_by_role("button", name="Make smaller").click()
    expect(page.get_by_text("1 file, ")).to_be_visible()
    expect(page.get_by_text("Roughly")).to_be_visible()
    check("compressor")
    page.get_by_role("button", name="Make smaller", exact=True).click()
    expect(page.get_by_role("heading", name="Finished")).to_be_visible()
    expect(page.get_by_text("smaller", exact=False).last).to_be_visible()
    check("result")
    assert (media / "Compressed" / "holiday photo.jpg").is_file()
    page.get_by_role("button", name="Open the Gallery").click()
    expect(page.locator(".tile")).to_have_count(2)  # The new file is there at once.


def test_files_of_this_device_become_a_download(open_page: OpenPage, filled: Application) -> None:
    filled.addons.addons["gallery"].context.settings.set("folders", [])
    page = open_page("#/converter")
    data = io.BytesIO()
    Image.new("RGB", (60, 40), "red").save(data, "PNG")
    files = [
        {"name": "Zeichnung ü.png", "mimeType": "image/png", "buffer": data.getvalue()},
        {"name": "notes.txt", "mimeType": "text/plain", "buffer": b"text"},
    ]
    page.on("console", lambda message: None)
    page.locator("input[type=file]").set_input_files(files[:1])
    expect(page.get_by_text("Zeichnung ü.png")).to_be_visible()
    page.get_by_role("button", name="WebP").click()
    page.get_by_role("button", name="Convert", exact=True).click()
    expect(page.get_by_role("heading", name="Finished")).to_be_visible()
    with page.expect_download() as download:
        page.locator("main").get_by_role("button", name="Download").click()
    assert download.value.suggested_filename == "Zeichnung ü.webp"
    with Image.open(Path(download.value.path())) as image:
        assert image.format == "WEBP"


def test_missing_programs_are_explained_where_they_are_needed(
    open_page: OpenPage, filled: Application, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(filled.binaries, "_of_system", lambda package: {})
    page = open_page("#/compressor")
    expect(page.get_by_role("heading", name="One step to set up")).to_be_visible()
    expect(page.get_by_role("button", name="Set up")).to_be_visible()
    expect(page.get_by_text("Pictures work without it")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []


def test_files_are_picked_with_the_keyboard(open_page: OpenPage, media: Path, filled: Application) -> None:
    page = open_page("#/converter", **PHONE)
    page.get_by_role("button", name="From the Gallery").focus()
    page.keyboard.press("Enter")
    dialog = page.get_by_role("dialog")
    expect(dialog.locator(".pick").first).to_be_focused()
    page.keyboard.press("Enter")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Enter")
    expect(dialog.get_by_role("button", name="Use 2 files")).to_be_enabled()
    assert page.evaluate(CHECK_DESIGN) == []
    dialog.get_by_role("searchbox").fill("picture 03")
    expect(dialog.locator(".pick")).to_have_count(11)
    dialog.locator(".pick").first.click()
    dialog.get_by_role("button", name="Use 3 files").click()
    expect(page.get_by_text("3 files, ")).to_be_visible()
    page.locator(".files").get_by_role("button").first.click()
    expect(page.get_by_text("2 files, ")).to_be_visible()
