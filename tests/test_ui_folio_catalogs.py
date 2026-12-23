# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Catalogs, downloads and backups of Folio in a real browser."""

from __future__ import annotations

import json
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
from tests.catalogs import HOST, Catalog
from tests.comics import API, chapters, folio_of, works
from tests.files import picture
from tests.helpers import Answer, Browser, FakeWeb
from tests.test_folio_catalogs import add, series
from tests.test_ui_folio import DARK, PHONE
from veil.addons.folio.addon import FolioAddon
from veil.app import Application

expect = playwright.expect


@pytest.fixture
def folio(veil: Application) -> FolioAddon:
    return folio_of(veil)


@pytest.fixture
def site(filled: Application, web: FakeWeb, tmp_path: Path) -> Catalog:
    return Catalog(web, tmp_path / "site")


def test_from_an_address_to_reading(open_page: OpenPage, folio: FolioAddon, site: Catalog) -> None:
    site.locked = True
    page = open_page("#/folio", expect="502")
    page.get_by_role("button", name="Discover").click()
    expect(page.get_by_text("Folio comes without any catalog.")).to_be_visible()
    page.get_by_role("button", name="Add a catalog").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Address").fill("books.example/opds")
    dialog.get_by_role("button", name="Add", exact=True).click()
    expect(dialog.get_by_role("alert")).to_contain_text("name and a password")
    dialog.get_by_text("The catalog asks for a name and password").click()
    dialog.get_by_label("Your name there").fill("reader")
    dialog.get_by_label("Password").fill("pass")
    dialog.get_by_role("button", name="Add", exact=True).click()
    expect(page.get_by_role("heading", name="Test Library")).to_be_visible()
    page.get_by_role("button", name="All series").click()
    found = page.get_by_role("group", name="Books and series").get_by_role("button")
    expect(found).to_have_count(2)
    page.get_by_role("button", name="Show more").click()
    expect(found).to_have_count(3)
    # A single book, and back to the list as it was.
    page.get_by_role("button", name="Moon Garden 2").click()
    expect(page.get_by_role("heading", name="Moon Garden 2")).to_be_visible()
    page.get_by_role("button", name="Back", exact=True).click()
    expect(found).to_have_count(3)
    page.get_by_role("button", name="Add this list as one series").click()
    expect(page.locator(".fo-chapter")).to_have_count(3)
    page.get_by_role("button", name="Start reading").click()
    expect(page.locator(".fo-page img").first).to_be_visible()
    expect(page.locator(".fo-position")).to_have_text("1 / 3")
    page.keyboard.press("Escape")
    page.evaluate("location.hash = '#/folio'")
    expect(page.get_by_role("group", name="Works").get_by_role("button")).to_have_count(1)


def test_searching_a_catalog(open_page: OpenPage, browser: Browser, site: Catalog) -> None:
    page = open_page(f"#/folio/feed/{add(browser)}")
    page.get_by_role("searchbox").fill("garden 3")
    page.keyboard.press("Enter")
    expect(page.get_by_role("heading", name="Results for garden 3")).to_be_visible()
    expect(page.get_by_role("group", name="Books and series").get_by_role("button")).to_have_count(1)
    page.reload()  # The address is enough to come back.
    expect(page.get_by_role("searchbox")).to_have_value("garden 3")
    page.go_back()
    expect(page.get_by_role("button", name="All series")).to_be_visible()


def test_downloads_and_new_chapters(
    open_page: OpenPage, folio: FolioAddon, browser: Browser, site: Catalog
) -> None:
    work = series(browser)
    page = open_page(f"#/folio/work/{work}")
    page.get_by_role("main").get_by_role("button", name="More", exact=True).click()
    page.get_by_role("button", name="Download").click()
    page.get_by_role("button", name="Everything", exact=False).last.click()
    expect(page.locator(".fo-chapter", has_text="Downloaded")).to_have_count(3)
    page.get_by_role("button", name="More for Chapter 1").click()
    page.get_by_role("button", name="Delete the download").click()
    expect(page.locator(".fo-chapter", has_text="Downloaded")).to_have_count(2)
    page.get_by_role("button", name="More for Chapter 2").click()
    page.get_by_role("button", name="Save as a file").click()
    with page.expect_download() as saved:
        page.get_by_role("button", name="On this device").click()
    assert saved.value.suggested_filename == "Moon Garden - Chapter 2.cbz"
    page.get_by_role("button", name="Done").click()
    site.books = (1, 2, 3, 4)
    page.get_by_role("button", name="Library").click()
    page.get_by_role("button", name="Check for new chapters").click()
    page.get_by_role("link", name="Moon Garden (1)").click()
    expect(page.locator(".fo-chapter")).to_have_count(4)


def test_a_chapter_that_has_to_be_downloaded_first(
    open_page: OpenPage, folio: FolioAddon, browser: Browser, site: Catalog
) -> None:
    feed = add(browser)
    top = browser.get(f"{API}feed/{feed}").json
    (_, manual) = browser.get(f"{API}feed/{feed}?to={top['folders'][1]['to']}").json["works"]
    page = open_page(f"#/folio/work/{manual['id']}", expect="409")
    page.get_by_role("button", name="Start reading").click()
    expect(page.locator(".fo-note")).to_contain_text("only has whole files")
    page.locator(".fo-note").get_by_role("button", name="Download").click()
    expect(page.locator(".fo-page img").first).to_be_visible()


def test_long_pages_from_the_internet_turn_into_a_strip(
    open_page: OpenPage, folio: FolioAddon, browser: Browser, site: Catalog, web: FakeWeb
) -> None:
    for at in range(3):
        web.pages[f"{HOST}/stream/1/{at}?w=2200"] = Answer(body=picture(at + 1, 80, 400))
    series(browser)
    page = open_page(f"#/folio/read/{chapters(folio, 'Moon Garden')[0]['id']}")
    expect(page.locator(".fo-stage")).to_have_attribute("data-mode", "strip")
    # The pages got their real shape once their pictures were there.
    page.wait_for_function(
        "() => { const box = document.querySelector('.fo-strip .fo-page').getBoundingClientRect(); return Math.abs(box.height / box.width - 5) < 0.1; }"
    )


def test_a_backup_and_back(
    open_page: OpenPage, folio: FolioAddon, browser: Browser, site: Catalog, tmp_path: Path
) -> None:
    work = series(browser)
    folio.desk.library.change(work, {"status": "paused"})
    page = open_page("#/folio")
    page.get_by_role("button", name="Backup").click()
    with page.expect_download() as saved:
        page.get_by_role("button", name="Save a backup").click()
    saved.value.save_as(tmp_path / "b.json")
    assert json.loads((tmp_path / "b.json").read_text("utf-8"))["format"] == "veil-folio"
    page.get_by_role("button", name="Done").click()
    folio.context.database.write("DELETE FROM folio_works")
    page.reload()
    page.get_by_role("button", name="Restore a backup").click()
    page.locator("dialog input[type=file]").set_input_files(tmp_path / "b.json")
    page.get_by_role("button", name="Restore", exact=True).click()
    expect(page.get_by_role("dialog")).to_contain_text("1 work restored")
    page.get_by_role("button", name="Done").click()
    expect(page.get_by_role("group", name="Works").get_by_role("button")).to_have_count(1)
    assert works(folio)["Moon Garden"]["status"] == "paused"


@pytest.mark.parametrize(
    "options", [{}, DARK, PHONE, {**PHONE, **DARK}], ids=["light", "dark", "phone", "dark phone"]
)
def test_catalogs_can_be_seen_and_touched(
    open_page: OpenPage, folio: FolioAddon, browser: Browser, site: Catalog, options: dict[str, Any]
) -> None:
    problems: dict[str, Any] = {}
    page = open_page("#/folio/discover", **options)

    def check(name: str) -> None:
        page.wait_for_timeout(300)
        if found := page.evaluate(CHECK_DESIGN):
            problems[name] = found

    expect(page.get_by_role("button", name="Add a catalog")).to_be_visible()
    check("nothing")
    page.get_by_role("button", name="Add a catalog").click()
    page.get_by_text("The catalog asks for a name and password").click()
    check("add")
    page.keyboard.press("Escape")
    work = series(browser)
    expect(page.get_by_role("button", name="Test Library", exact=False).first).to_be_visible()
    check("catalogs")
    page.get_by_role("button", name="Test Library", exact=False).first.click()
    expect(page.get_by_role("button", name="All series")).to_be_visible()
    check("catalog")
    page.get_by_role("button", name="All series").click()
    expect(page.locator(".tile img.ready")).to_have_count(2)
    check("list")
    page.evaluate(f"location.hash = '#/folio/work/{work}'")
    page.get_by_role("main").get_by_role("button", name="More", exact=True).click()
    check("menu")
    page.keyboard.press("Escape")
    page.evaluate("location.hash = '#/folio'")
    expect(page.locator(".tile img.ready")).to_have_count(1)
    check("library")
    page.get_by_role("button", name="Backup").click()
    page.get_by_role("button", name="Restore a backup").click()
    check("restore")
    assert not problems


def test_a_catalog_with_a_gamepad(open_page: OpenPage, folio: FolioAddon, site: Catalog) -> None:
    """Add a catalog with the on-screen keyboard, find a book, download it and read it."""
    page = open_page("")
    page.context.add_init_script(FAKE_PAD)
    page.goto(page.url + "#/folio/discover")
    page.reload()
    pad = Pad(page)
    expect(page.get_by_role("button", name="Add a catalog")).to_be_focused()
    pad.press("A", "A")
    pad.type(f"{HOST}/opds")
    pad.press("START")
    expect(page.get_by_role("heading", name="Test Library")).to_be_visible()
    pad.go_to("All series")
    pad.press("A")
    expect(page.locator(".tile")).to_have_count(2)
    pad.go_to("Moon Garden 2", ("RIGHT",))
    pad.press("A")
    expect(page.get_by_role("heading", name="Moon Garden 2")).to_be_visible()
    pad.go_to("Add to library", ("RIGHT", "DOWN"))
    pad.press("A")
    expect(page.get_by_role("button", name="Add to library")).to_have_count(0)
    pad.walk_to("All pages")
    pad.press("RIGHT", "A")
    pad.go_to("Download", ("DOWN",))
    pad.press("A")
    expect(page.locator(".fo-chapter", has_text="Downloaded")).to_have_count(1)
    pad.walk_to("All pages")
    pad.press("A")
    expect(page.locator(".fo-position")).to_have_text("1 / 4")
    pad.press("B", "B")
    expect(page.locator(".tile")).to_have_count(2)  # Back in the list of the catalog.
    pad.press("B")
    expect(page.get_by_role("heading", name="Catalogs")).to_be_visible()
