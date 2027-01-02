# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sorting, changing and collecting files of the Gallery in a real browser."""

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
from tests.files import picture
from tests.helpers import Answer, FakeWeb, wait_for
from tests.tools import film, needs_tools, use_tools
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application

expect = playwright.expect
DESKTOP = {"viewport": {"width": 1280, "height": 800}, "color_scheme": "light"}
PHONE = {
    "viewport": {"width": 360, "height": 740},
    "has_touch": True,
    "is_mobile": True,
    "color_scheme": "dark",
}
SIZES = pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])


@pytest.fixture
def media(filled: Application, tmp_path: Path) -> Path:
    for number, name in enumerate(("trip one", "trip two", "trip three")):
        (tmp_path / "media" / f"{name}.png").write_bytes(picture(number + 90, 80, 40))
    (tmp_path / "other").mkdir()
    folders = [str(tmp_path / "media"), str(tmp_path / "other")]
    filled.addons.addons["gallery"].context.settings.set("folders", folders)
    return tmp_path / "media"


def press(page: Any, name: str) -> None:
    page.get_by_role("button", name=name, exact=True).click()


def dialog(page: Any) -> Any:
    return page.get_by_role("dialog").last


def select(page: Any, *names: str) -> None:
    page.get_by_role("searchbox").fill("trip")
    expect(page.get_by_text("3 files", exact=True)).to_be_visible()
    press(page, "Select")
    for name in names:
        press(page, f"{name}.png")
    expect(page.get_by_text(f"{len(names)} selected", exact=True)).to_be_visible()


def more(page: Any, name: str) -> None:
    page.get_by_role("group", name="Selected files").get_by_role("button", name="More", exact=True).click()
    dialog(page).get_by_role("button", name=name, exact=True).click()


@SIZES
def test_tags_stars_and_albums(open_page: OpenPage, media: Path, size: dict[str, Any]) -> None:
    page = open_page("#/gallery", **size)
    select(page, "trip one", "trip two")
    assert page.evaluate(CHECK_DESIGN) == []
    more(page, "Tags")
    dialog(page).get_by_role("textbox", name="Tags").fill("sea side, summer")
    assert page.evaluate(CHECK_DESIGN) == []
    press(page, "Done")
    expect(page.get_by_role("group", name="Selected files")).to_be_hidden()
    press(page, "Select")
    press(page, "trip one.png")
    more(page, "Rate")
    press(page, "4 stars")
    expect(page.get_by_role("button", name="trip one.png, 4 stars")).to_be_visible()
    press(page, "Select")
    page.get_by_role("button", name="trip one.png").click()
    press(page, "trip three.png")
    more(page, "Add to an album")
    dialog(page).get_by_label("Name").fill("Best of")
    press(page, "Create album")
    expect(page.get_by_text("Added to “Best of”.")).to_be_visible()

    # Find them again.
    page.get_by_role("searchbox").fill("")
    press(page, "Sort and filter")
    press(page, "sea side")
    expect(page.get_by_text("2 files", exact=True)).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    press(page, "3 or more")
    press(page, "Close")
    expect(page.locator(".tile")).to_have_count(1)
    press(page, "Remove: Stars: 3 or more")
    expect(page.locator(".tile")).to_have_count(2)
    press(page, "Albums")
    expect(page.get_by_text("1 album", exact=True)).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="Best of, 2 files").click()
    expect(page.get_by_role("heading", name="Best of")).to_be_visible()
    expect(page.locator(".tile:visible")).to_have_count(2)
    assert page.evaluate(CHECK_DESIGN) == []
    press(page, "Rename album")
    dialog(page).get_by_label("Name").fill("Holidays")
    press(page, "Rename")
    expect(page.get_by_role("heading", name="Holidays")).to_be_visible()
    press(page, "Delete album")
    dialog(page).get_by_role("button", name="Delete album").click()
    expect(page.get_by_text("No albums yet")).to_be_visible()
    assert (media / "trip one.png").exists()
    press(page, "All files")
    expect(page.get_by_role("button", name="Remove: Tag “sea side”")).to_be_visible()


@SIZES
@pytest.mark.parametrize("source", ["https://videos.example/watch?v=" + "x" * 80, "javascript:alert(1)"])
def test_the_page_that_a_file_came_from(open_page: OpenPage, media: Path, size: dict[str, Any], source: str) -> None:  # fmt: skip
    page = open_page("#/gallery", **size)

    def with_source(route: Any) -> None:
        reply = route.fetch()
        data = reply.json()
        data["facts"]["source"] = source
        route.fulfill(response=reply, json=data)

    page.route("**/api/addons/gallery/about/*", with_source)
    page.get_by_role("searchbox").fill("trip one")
    press(page, "trip one.png")
    press(page, "Details")
    panel = page.get_by_role("complementary", name="Details")
    expect(panel.get_by_text("80 × 40")).to_be_visible()
    if source.startswith("https"):
        link = panel.get_by_role("link", name=source)
        expect(link).to_have_attribute("href", source)
        expect(link).to_have_attribute("rel", "noopener noreferrer")
        expect(panel.get_by_text("Downloaded from")).to_be_visible()
    else:
        expect(panel.get_by_text("Downloaded from")).to_have_count(0)
    assert page.evaluate(CHECK_DESIGN) == []


@SIZES
def test_the_details_of_a_file(open_page: OpenPage, media: Path, size: dict[str, Any]) -> None:
    page = open_page("#/gallery", expect="status of 400", **size)
    page.get_by_role("searchbox").fill("trip one")
    expect(page.get_by_text("1 file", exact=True)).to_be_visible()
    press(page, "trip one.png")
    press(page, "Details")
    panel = page.get_by_role("complementary", name="Details")
    expect(panel.get_by_text("80 × 40")).to_be_visible()
    panel.get_by_role("button", name="3 stars").click()
    expect(panel.get_by_role("button", name="3 stars")).to_have_attribute("aria-pressed", "true")
    panel.get_by_role("textbox", name="Add a tag").fill("two words")
    page.keyboard.press("Enter")
    expect(panel.get_by_role("button", name="Remove two words")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    panel.get_by_role("button", name="Rename").click()
    expect(dialog(page).get_by_label("New name")).to_have_value("trip one")
    dialog(page).get_by_label("New name").fill("trip two")
    dialog(page).get_by_role("button", name="Rename").click()
    expect(dialog(page).get_by_role("alert")).to_contain_text("a file with this name already")
    dialog(page).get_by_label("New name").fill("first trip one")
    dialog(page).get_by_role("button", name="Rename").click()
    expect(page.locator(".stage-bar.top p")).to_have_text("first trip one.png")
    assert (media / "first trip one.png").exists() and not (media / "trip one.png").exists()
    expect(panel.get_by_role("button", name="Remove two words")).to_be_visible()
    panel.get_by_role("button", name="Delete").click()
    assert page.evaluate(CHECK_DESIGN) == []
    dialog(page).get_by_role("button", name="Delete").click()
    expect(page.get_by_text("No file matches")).to_be_visible()
    assert not (media / "first trip one.png").exists()
    press(page, "Undo")
    expect(page.get_by_role("button", name="first trip one.png, 3 stars")).to_be_visible()
    assert (media / "first trip one.png").exists()


def test_files_are_moved_copied_and_deleted(open_page: OpenPage, media: Path, tmp_path: Path) -> None:
    page = open_page("#/gallery", **DESKTOP)
    select(page, "trip one", "trip two")
    more(page, "Move to a folder")
    dialog(page).get_by_role("treeitem", name="other").click()
    dialog(page).get_by_label("Folder inside").fill("Trips")
    assert page.evaluate(CHECK_DESIGN) == []
    press(page, "Move 2 files")
    expect(page.get_by_text("The files are moved.")).to_be_visible()
    other = tmp_path / "other" / "Trips"
    assert sorted(path.name for path in other.iterdir()) == ["trip one.png", "trip two.png"]
    press(page, "Select")
    press(page, "trip three.png")
    more(page, "Copy to a folder")
    press(page, "Copy 1 file")
    expect(page.get_by_text("The files are copied.")).to_be_visible()
    assert (media / "trip three (2).png").exists() and (media / "trip three.png").exists()
    press(page, "Select")
    more(page, "Select everything")
    expect(page.get_by_text("4 selected", exact=True)).to_be_visible()
    more(page, "Delete")
    dialog(page).get_by_role("button", name="Cancel").click()
    expect(page.get_by_text("4 selected", exact=True)).to_be_visible()
    more(page, "Delete")
    dialog(page).get_by_role("button", name="Delete").click()
    expect(page.get_by_text("No file matches")).to_be_visible()
    press(page, "Sort and filter")
    press(page, "Recently deleted")
    expect(dialog(page).get_by_role("listitem")).to_have_count(4)
    assert page.evaluate(CHECK_DESIGN) == []
    press(page, "Restore trip one.png")
    expect(dialog(page).get_by_role("listitem")).to_have_count(3)
    assert (other / "trip one.png").exists()
    press(page, "Delete trip two.png permanently")
    dialog(page).get_by_role("button", name="Delete permanently").click()
    expect(dialog(page).get_by_role("listitem")).to_have_count(2)
    assert not list((tmp_path / "other").rglob("trip two.png"))


@SIZES
def test_files_from_the_web(open_page: OpenPage, media: Path, web: FakeWeb, size: dict[str, Any]) -> None:
    web.pages["pictures.example/cat.png"] = Answer(headers={"Content-Type": "image/png"}, body=picture(5))
    web.pages["pictures.example/page"] = Answer(headers={"Content-Type": "text/html"}, body=b"<html>")
    page = open_page("#/gallery", expect="status of 400", **size)
    press(page, "Add")
    page.get_by_role("button", name="From the web").click()
    assert page.evaluate(CHECK_DESIGN) == []
    dialog(page).get_by_role("button", name="Add", exact=True).click()
    expect(dialog(page).get_by_role("alert")).to_have_text("Paste an address first.")
    field = dialog(page).get_by_label("Addresses")
    field.fill("https://pictures.example/cat.png")
    dialog(page).get_by_role("button", name="Add", exact=True).click()
    expect(page.get_by_text("Saved to your folder.")).to_be_visible()
    assert (media / "cat.png").read_bytes() == picture(5)

    press(page, "Add")
    page.get_by_role("button", name="From the web").click()
    press(page, "Only the link")
    field.fill("https://pictures.example/page\nhttps://pictures.example/cat.png")
    dialog(page).get_by_role("button", name="Add", exact=True).click()
    expect(dialog(page).get_by_role("alert")).to_contain_text("does not lead to a picture")
    expect(field).to_have_value("https://pictures.example/page")
    press(page, "Close")
    press(page, "Sort and filter")
    press(page, "From the web")
    press(page, "Close")
    expect(page.locator(".tile")).to_have_count(1)
    press(page, "cat.png")
    page.wait_for_function("() => document.querySelector('.stage img')?.naturalWidth > 0")
    press(page, "Details")
    panel = page.get_by_role("complementary", name="Details")
    expect(panel.get_by_text("Address: https://pictures.example/cat.png")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    panel.get_by_role("button", name="Forget this link").click()
    dialog(page).get_by_role("button", name="Forget", exact=True).click()
    expect(page.get_by_text("No file matches")).to_be_visible()


def test_size_and_date_filters(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/gallery", **DESKTOP)
    expect(page.get_by_text("65 files", exact=True)).to_be_visible()
    press(page, "Sort and filter")
    press(page, "Last 7 days")
    expect(page.get_by_text("3 files", exact=True)).to_be_visible()  # The others are from 2023 and 2020.
    dialog(page).get_by_role("group", name="Date").get_by_role("button", name="Other").click()
    dialog(page).get_by_label("From").fill("yesterday")
    dialog(page).get_by_label("Until").focus()
    expect(dialog(page).get_by_role("alert")).to_contain_text("Type a year")
    dialog(page).get_by_label("From").fill("2020")
    dialog(page).get_by_label("Until").fill("2020-12")
    page.keyboard.press("Tab")
    expect(page.get_by_text("2 files", exact=True)).to_be_visible()
    press(page, "Any time")
    dialog(page).get_by_role("button", name="Landscape", exact=True).click()
    press(page, "Close")
    # The sizes are read now, and the list follows by itself.
    expect(page.get_by_text(re.compile(r"^\d+ files$"))).to_be_visible(timeout=20_000)
    press(page, "Landscape")
    expect(page.get_by_text("65 files", exact=True)).to_be_visible()


@needs_tools
def test_videos_get_a_picture(open_page: OpenPage, media: Path, filled: Application) -> None:
    use_tools(filled)
    film(media / "trip film.mp4", seconds=2)
    page = open_page("#/gallery", **DESKTOP)
    page.get_by_role("searchbox").fill("trip film")
    expect(page.get_by_role("button", name="trip film.mp4").locator("img.ready")).to_be_visible()


def test_a_late_answer_does_not_change_the_list_behind_an_open_picture(
    open_page: OpenPage, media: Path
) -> None:
    page = open_page("#/gallery")
    page.get_by_role("searchbox").fill("trip one")
    expect(page.get_by_text("1 file", exact=True)).to_be_visible()
    expect(page.locator(".tile.loaded")).to_have_count(1)
    held: list[Any] = []
    page.route("**/api/addons/gallery/browse*", held.append)
    page.get_by_role("searchbox").press("Enter")
    wait_for(lambda: page.evaluate("1") and held)
    press(page, "trip one.png")
    expect(page.locator(".stage img")).to_be_visible()
    press(page, "Details")
    panel = page.get_by_role("complementary", name="Details")
    expect(panel.get_by_text("80 × 40")).to_be_visible()
    with page.expect_response("**/api/addons/gallery/browse*"):
        held[0].continue_()
    page.unroute("**/api/addons/gallery/browse*")
    page.wait_for_timeout(300)
    panel.get_by_role("button", name="Rename").click()
    dialog(page).get_by_label("New name").fill("trip five")
    dialog(page).get_by_role("button", name="Rename").click()
    expect(page.locator(".stage-bar.top p")).to_have_text("trip five.png")
    # What has arrived meanwhile is shown as soon as the picture is closed.
    with page.expect_response("**/api/addons/gallery/browse*"):
        page.keyboard.press("Escape")
        page.keyboard.press("Escape")


def test_an_album_is_made_with_a_gamepad(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/gallery")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    page.get_by_role("searchbox").fill("trip")
    expect(page.get_by_text("3 files", exact=True)).to_be_visible()
    pad = Pad(page)
    pad.walk_to("Select")
    pad.press("A")
    page.wait_for_function("() => document.activeElement.classList.contains('tile')")
    pad.press("A", "RIGHT", "A")
    pad.walk_to("More")
    pad.press("A")
    pad.walk_to("Add to an album")
    pad.press("A")
    expect(page.get_by_role("dialog", name="New album")).to_be_visible()
    pad.press("A")
    pad.type("sea")
    pad.press("START")
    expect(page.get_by_text("Added to “sea”.", exact=False)).to_be_visible()
    # Give stars in the details, and go back.
    page.locator(".tile").first.focus()
    pad.press("A")
    expect(page.locator(".stage img")).to_be_visible()
    pad.press("Y")
    pad.walk_to("5 stars")
    pad.press("A")
    expect(page.get_by_role("button", name="5 stars", exact=True)).to_have_attribute("aria-pressed", "true")
    pad.press("B", "B")
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(page.get_by_role("button", name=re.compile(r"trip .*, 5 stars"))).to_be_visible()


def test_a_picture_can_be_saved_before_its_details_are_there(
    filled: Application, open_page: OpenPage
) -> None:
    page = open_page("#/")
    held: list[Any] = []
    page.route("**/api/addons/gallery/items?*", held.append)
    page.evaluate("location.hash = '#/gallery'")
    page.locator(".tile").first.click()
    expect(page.locator("dialog.viewer")).to_be_visible()
    page.keyboard.press("s")
    page.unroute("**/api/addons/gallery/items?*")  # This also lets the held request go on.
    expect(page.get_by_role("button", name="Remove from saved")).to_be_visible()
    expect(page.get_by_text("Saved.", exact=True)).to_be_visible()


def gallery_of(veil: Application) -> GalleryAddon:
    found = veil.addons.addons["gallery"]
    assert isinstance(found, GalleryAddon)
    return found


@SIZES
def test_the_tags_of_many_files(
    open_page: OpenPage, filled: Application, media: Path, size: dict[str, Any]
) -> None:
    """Every tag says how many files have it. Nothing is saved before somebody says so."""
    gallery = gallery_of(filled)
    page = open_page("#/gallery", **size)
    expect(page.get_by_role("button", name="trip one.png")).to_be_visible()
    ids = {
        row["relative"]: row["id"]
        for row in gallery.context.database.read("SELECT id, relative FROM gallery_media")
    }
    gallery.marks.tag([ids["trip one.png"]], ["sea", "old"], [])
    select(page, "trip one", "trip two")
    more(page, "Tags")
    expect(dialog(page).get_by_role("listitem").filter(has_text="old")).to_contain_text("1 of 2 have it")
    press(page, "Add to all: sea")
    expect(page.get_by_role("button", name="Add to all: sea")).to_be_focused()
    press(page, "Remove from all: old")
    dialog(page).get_by_role("textbox", name="Tags").fill("summer")
    page.keyboard.press("Enter")
    expect(dialog(page).get_by_role("listitem").first).to_contain_text("All of them get it")
    assert page.evaluate(CHECK_DESIGN) == []
    assert gallery.marks.tags_of(ids["trip two.png"]) == []
    press(page, "Done")
    expect(page.get_by_text("3 tags changed.")).to_be_visible()
    assert (
        gallery.marks.tags_of(ids["trip one.png"])
        == gallery.marks.tags_of(ids["trip two.png"])
        == ["sea", "summer"]
    )


@SIZES
def test_keys_for_tags_and_turning(
    open_page: OpenPage, filled: Application, media: Path, size: dict[str, Any]
) -> None:
    gallery = gallery_of(filled)
    page = open_page("#/gallery", **size)
    page.get_by_role("searchbox").fill("trip one")
    expect(page.get_by_text("1 file", exact=True)).to_be_visible()
    press(page, "trip one.png")
    picture = page.locator(".stage-media img")
    expect(picture).to_be_visible()
    wide = picture.bounding_box()
    page.keyboard.press("r")
    expect(picture).to_have_attribute("style", re.compile(r"rotate\(90deg\)"))
    high = picture.bounding_box()
    area = page.locator(".stage-media").bounding_box()
    assert (
        wide
        and high
        and area
        and abs(high["width"] - area["width"]) < 2
        and abs(high["height"] - area["height"]) < 2
    )
    for _ in range(3):
        page.keyboard.press("r")
    expect(picture).not_to_have_attribute("style", re.compile("rotate"))
    page.keyboard.press("t")
    field = dialog(page).get_by_role("textbox", name="Add a tag")
    expect(field).to_be_focused()
    field.fill("rain")
    page.keyboard.press("Enter")
    expect(dialog(page).get_by_role("button", name="Remove rain")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    press(page, "Done")
    item = gallery.context.database.read("SELECT id FROM gallery_media WHERE relative = 'trip one.png'")[0][
        "id"
    ]
    wait_for(lambda: gallery.marks.tags_of(item) == ["rain"])
    expect(page.locator(".stage-media")).to_be_visible()


@SIZES
def test_two_pictures_side_by_side(
    open_page: OpenPage, filled: Application, media: Path, size: dict[str, Any]
) -> None:
    page = open_page("#/gallery", **size)
    select(page, "trip one", "trip two")
    press(page, "Compare")
    pictures = dialog(page).locator("img")
    expect(pictures).to_have_count(2)
    expect(dialog(page).get_by_text("80 × 40").first).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    press(page, "Zoom in")
    styles = [picture.get_attribute("style") for picture in pictures.all()]
    assert styles[0] == styles[1] and "scale(1.4)" in str(styles[0])
    dialog(page).get_by_role("switch", name="Move both together").click()
    press(page, "Zoom in")
    styles = [picture.get_attribute("style") for picture in pictures.all()]
    assert styles[0] != styles[1]
    press(page, "Show everything")
    expect(pictures.first).to_have_attribute("style", "")
    press(page, "Swap")
    expect(pictures.first).to_have_attribute("alt", "trip two.png")
    press(page, "Close")
    expect(page.get_by_text("2 selected")).to_be_visible()
