# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Compressor, Converter and handing files over, in a real browser."""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from tests.browser import (  # type: ignore[attr-defined]
    CHECK_DESIGN,
    FAKE_PAD,
    OpenPage,
    Pad,
    playwright,
)
from tests.helpers import Answer, FakeWeb
from tests.test_media_tools import photo
from tests.tools import film, needs_tools, use_tools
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
    expect(groups.nth(1).get_by_role("heading", name="Between your devices")).to_be_visible()
    expect(groups.nth(1).get_by_role("link", name="Drop")).to_be_visible()
    expect(groups.nth(2).get_by_role("heading", name="Everyday life")).to_be_visible()
    expect(groups.nth(2).get_by_role("link", name="Calendar")).to_be_visible()
    expect(groups.nth(3).get_by_role("heading", name="Words, numbers and learning")).to_be_visible()
    expect(groups.nth(3).get_by_role("link", name=re.compile("^Text "))).to_be_visible()
    expect(groups.nth(4).get_by_role("heading", name="Media tools")).to_be_visible()
    expect(groups.nth(4).get_by_role("link", name="Compressor")).to_be_visible()
    expect(groups.nth(5).get_by_role("link", name="Guide")).to_be_visible()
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
    page.get_by_role("button", name="Open Gallery").click()
    expect(page.locator(".tile")).to_have_count(2)  # The new file is there at once.


@needs_tools
@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_a_picture_gets_another_format(
    open_page: OpenPage, filled: Application, media: Path, theme: str, size: dict[str, Any]
) -> None:
    use_tools(filled)
    page = open_page("#/gallery", color_scheme=theme, **size)
    page.get_by_role("searchbox").fill("holiday photo")
    page.get_by_role("button", name="holiday photo.jpg").click()
    page.get_by_role("button", name="Use in another tool").click()
    page.get_by_role("dialog").get_by_role("button", name="Change the format").click()
    expect(page.get_by_text("1 file, ")).to_be_visible()
    page.get_by_role("button", name="WebP").click()
    assert page.evaluate(CHECK_DESIGN) == [], "choices"
    page.get_by_role("button", name="Convert", exact=True).click()
    expect(page.get_by_role("heading", name="Finished")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == [], "result"
    with Image.open(media / "Converted" / "holiday photo.webp") as made:
        assert made.format == "WEBP"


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


def test_a_file_can_be_chosen_before_the_page_is_ready(open_page: OpenPage) -> None:
    page = open_page()
    held: list[Any] = []
    page.route("**/api/addons/converter/formats", held.append)
    page.evaluate("location.hash = '#/converter'")
    data = io.BytesIO()
    Image.new("RGB", (60, 40), "red").save(data, "PNG")
    file = {"name": "early.png", "mimeType": "image/png", "buffer": data.getvalue()}
    page.locator("input[type=file]").set_input_files([file])
    expect(page.get_by_role("button", name="Remove early.png")).to_be_visible()
    held[0].continue_()
    page.get_by_role("button", name="WebP").click()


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
    page.get_by_role("button", name="From Gallery").focus()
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


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_names_fit_with_a_wide_font(open_page: OpenPage, size: dict[str, Any]) -> None:
    """Every system has its own font. This one is among the widest."""
    page = open_page("#/settings/gamepad", **size)
    page.get_by_role("group", name="On-screen keyboard").get_by_role("button", name="Always").click()
    page.evaluate("document.documentElement.style.setProperty('--font', '\"DejaVu Sans\", Verdana')")
    page.evaluate("location.hash = '#/gallery'")
    page.get_by_role("searchbox").click()
    expect(page.locator(".keys")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []


@pytest.fixture
def film_site(web: FakeWeb, tmp_path: Path) -> str:
    """A website with one video."""
    data = film(tmp_path / "source" / "clip.mp4", "-c:v", "libx264", "-c:a", "aac").read_bytes()
    text = b'<html><head><title>Summer film</title></head><video src="/film.mp4"></video></html>'
    web.pages["videos.example/watch"] = Answer(200, {"Content-Type": "text/html"}, text)
    web.pages["videos.example/film.mp4"] = Answer(200, {"Content-Type": "video/mp4"}, data)
    return "http://videos.example/watch"


@needs_tools
@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_a_video_is_saved_from_a_page(
    open_page: OpenPage, filled: Application, media: Path, film_site: str, theme: str, size: dict[str, Any]
) -> None:
    use_tools(filled)
    page = open_page("#/downloader", expect="400", color_scheme=theme, **size)
    expect(page.get_by_text("does not get around copy protection")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == [], "switched off"
    page.get_by_role("button", name="Switch it on").click()
    address = page.get_by_label("Address of the page")
    expect(address).to_be_focused()
    page.keyboard.type(film_site)
    assert page.evaluate(CHECK_DESIGN) == [], "form"
    page.keyboard.press("Enter")
    expect(page.get_by_role("heading", name="Summer film")).to_be_visible(timeout=20_000)
    assert page.evaluate(CHECK_DESIGN) == [], "choices"
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_role("heading", name="Saved")).to_be_visible(timeout=20_000)
    assert page.evaluate(CHECK_DESIGN) == [], "saved"
    assert (media / "Downloads" / "Summer film.mp4").is_file()
    page.get_by_role("button", name="Another video").click()
    address.fill("file:///etc/passwd")
    page.get_by_role("button", name="Look for videos").click()
    expect(page.get_by_text("Only addresses that begin with https")).to_be_visible()


@needs_tools
def test_the_tools_can_be_used_with_a_gamepad_alone(
    open_page: OpenPage, filled: Application, media: Path, film_site: str
) -> None:
    """Load a video, find it in the Gallery, hand it over and convert it, without a click or key."""
    use_tools(filled)
    page = open_page("#/")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.locator(".addon-card").first).to_be_visible()
    pad = Pad(page)
    pad.go_to("Media Downloader", ("DOWN", "RIGHT", "LEFT"))
    pad.press("A")
    expect(page.get_by_role("button", name="Switch it on")).to_be_focused()
    pad.press("A")
    expect(page.get_by_label("Address of the page")).to_be_focused()
    pad.press("A")
    pad.type(film_site)
    pad.press("START")
    expect(page.get_by_role("heading", name="Summer film")).to_be_visible(timeout=20_000)
    pad.walk_to("Save")
    pad.press("A")
    expect(page.get_by_role("button", name="Open Gallery")).to_be_focused(timeout=20_000)
    pad.press("A")
    expect(page.locator(".tile").first).to_be_visible()
    pad.press("Y", "Y")  # The search of everything, and then the one of the page.
    pad.type("summer")
    pad.press("START")
    expect(page.locator(".tile")).to_have_count(1)
    pad.go_to("Summer film", ("DOWN",))
    pad.press("A")
    pad.go_to("Use in another tool", ("DOWN", "RIGHT"))
    pad.press("A")
    pad.go_to("Change the format", ("DOWN",))
    pad.press("A")
    expect(page.get_by_role("heading", name="Converter")).to_be_visible()
    expect(page.get_by_text("1 file, ")).to_be_visible()
    pad.walk_to("MKV")
    pad.press("A")
    pad.walk_to("Convert")
    pad.press("A")
    expect(page.get_by_role("heading", name="Finished")).to_be_visible(timeout=20_000)
    assert (media / "Converted" / "Summer film.mkv").is_file()


def test_a_press_without_a_focus_does_not_close_a_dialog(open_page: OpenPage, media: Path) -> None:
    """The focused file can disappear, for example because a search has found others."""
    page = open_page("#/converter")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    page.get_by_role("button", name="From Gallery").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("button", name="holiday photo.jpg")).to_be_visible()
    pad = Pad(page)
    page.evaluate("() => document.activeElement.blur()")
    pad.press("A")
    expect(dialog).to_be_visible()
    pad.press("DOWN")
    assert page.evaluate("() => !!document.activeElement.closest('dialog')")


def test_a_new_search_keeps_the_focus_on_the_same_file(open_page: OpenPage, media: Path) -> None:
    for name in ("harbour a.jpg", "harbour b.jpg", "harbour c.jpg"):
        photo(media / name)
    page = open_page("#/converter")
    page.get_by_role("button", name="From Gallery").click()
    file = page.get_by_role("button", name="harbour b.jpg")
    page.get_by_role("searchbox").fill("harbour")
    expect(page.get_by_text("3 files", exact=True)).to_be_visible()
    file.focus()
    # The search field only announces its text after a pause. By then, the focus is already elsewhere.
    page.get_by_role("searchbox").evaluate(
        "field => { field.value = 'harb'; field.dispatchEvent(new Event('input', { bubbles: true })); }"
    )
    with page.expect_response(lambda reply: "search=harb&" in reply.url):
        pass
    page.evaluate("() => new Promise(done => setTimeout(done, 100))")
    expect(file).to_be_focused()
