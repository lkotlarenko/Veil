# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Folio in a real browser: the library, reading in every direction, and every kind of input."""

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
    SlowAnswer,
    playwright,
)
from tests.comics import UPRIGHT, WIDE, cbz, chapters, choose, folio_of, info, pdf, works
from tests.helpers import wait_for
from veil.addons.folio.addon import FolioAddon
from veil.app import Application

expect = playwright.expect
PHONE = {"viewport": {"width": 360, "height": 740}, "has_touch": True, "is_mobile": True}
DARK = {"color_scheme": "dark"}
TALL = (80, 400)


@pytest.fixture
def folio(veil: Application, tmp_path: Path) -> FolioAddon:
    """A library with a manga, a comic for scrolling, and a PDF."""
    shelf = tmp_path / "comics"
    details = info(
        Series="Moon Garden", Writer="A. Writer", Summary="A quiet story.", Manga="YesAndRightToLeft"
    )
    pages = [UPRIGHT, UPRIGHT, UPRIGHT, WIDE, UPRIGHT, UPRIGHT]
    for number in (1, 2, 3):
        cbz(shelf / "Moon Garden" / f"Moon Garden {number}.cbz", pages, details)
        cbz(shelf / "Long Road" / f"Chapter {number}.cbz", [TALL] * 4)
    pdf(shelf / "Manual.pdf")
    addon = folio_of(veil)
    choose(addon, shelf)
    return addon


def shown(page: Any) -> list[str]:
    """The pages that can be seen, from left to right."""
    found: list[str] = page.evaluate(
        "() => [...document.querySelectorAll('.fo-sheet .fo-page')].sort((a, b) => a.getBoundingClientRect().x - b.getBoundingClientRect().x)"
        ".map(item => `${Number(item.dataset.page) + 1}`)"
    )
    return found


def read(page: Any, chapter: dict[str, Any], at: int = 0) -> None:
    page.evaluate(f"location.hash = '#/folio/read/{chapter['id']}{f'/{at}' if at else ''}'")
    expect(page.locator(".fo-page img").first).to_be_visible()


def test_the_library(open_page: OpenPage, folio: FolioAddon) -> None:
    page = open_page("#/folio")
    grid = page.get_by_role("group", name="Works")
    expect(grid.get_by_role("button")).to_have_count(3)
    expect(grid.get_by_role("button", name="Moon Garden, 3 unread chapters")).to_be_visible()
    page.get_by_role("searchbox", name="Search your library").fill("writer moon")
    expect(grid.get_by_role("button")).to_have_count(1)
    page.get_by_role("searchbox").fill("nothing like this")
    expect(page.get_by_text("Nothing matches.")).to_be_visible()
    page.get_by_role("searchbox").fill("")
    grid.get_by_role("button", name="Moon Garden").click()
    expect(page.get_by_role("heading", name="Moon Garden")).to_be_visible()
    expect(page.get_by_text("A quiet story.")).to_be_visible()

    page.get_by_role("button", name="No status").click()
    page.get_by_role("button", name="Plan to read").click()
    page.get_by_role("button", name="Shelves").click()
    page.get_by_role("button", name="New shelf").click()
    page.get_by_role("textbox", name="Name").fill("For the train")
    page.get_by_role("button", name="Create").click()
    page.get_by_role("switch", name="For the train").check()
    page.get_by_role("button", name="Done").click()
    expect(page.get_by_role("button", name="1 shelf")).to_be_visible()
    page.get_by_role("button", name="Notes").click()
    page.get_by_role("textbox", name="Only you see this").fill("Read it\nagain <b>soon</b>")
    page.get_by_role("button", name="Save").click()
    expect(page.locator(".fo-notes")).to_have_text("Read it\nagain <b>soon</b>")
    page.get_by_role("button", name="More for Chapter 2").click()
    page.get_by_role("button", name="Mark everything up to here as read").click()
    expect(page.get_by_text("1 unread", exact=False).first).to_be_visible()

    page.get_by_role("button", name="Library").click()
    page.get_by_role("button", name="Everything").click()
    page.get_by_role("button", name="For the train").click()
    expect(grid.get_by_role("button")).to_have_count(1)
    page.get_by_role("button", name="For the train").click()
    page.get_by_role("button", name="Change shelves").click()
    page.get_by_role("button", name="Delete For the train").click()
    page.get_by_role("button", name="Delete", exact=True).click()
    page.get_by_role("dialog").get_by_role("button", name="Close").click()
    expect(grid.get_by_role("button")).to_have_count(3)


def test_reading_from_right_to_left(open_page: OpenPage, folio: FolioAddon) -> None:
    first, second, _ = chapters(folio, "Moon Garden")
    page = open_page("#/folio")
    page.get_by_role("group", name="Works").get_by_role("button", name="Moon Garden").click()
    page.get_by_role("button", name="Start reading").click()
    expect(page.locator(".fo-page img")).to_have_count(1)
    assert shown(page) == ["1"]  # The cover stands alone.
    page.keyboard.press("ArrowLeft")
    expect(page.locator(".fo-page img")).to_have_count(2)
    assert shown(page) == ["3", "2"]
    page.keyboard.press("ArrowLeft")
    expect(page.locator(".fo-position")).to_have_text("4 / 6")  # A wide page is a whole spread.
    page.keyboard.press("ArrowRight")
    expect(page.locator(".fo-position")).to_have_text("2–3 / 6")
    page.keyboard.press("End")
    expect(page.locator(".fo-position")).to_have_text("5–6 / 6")
    wait_for(lambda: chapters(folio, "Moon Garden")[0]["read"])
    page.keyboard.press(" ")
    expect(page.locator(".fo-note")).to_contain_text("Chapter 2")
    page.keyboard.press(" ")
    expect(page.locator(".fo-position")).to_have_text("1 / 6")
    expect(page).to_have_url(re.compile(f"/read/{second['id']}$"))
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")  # Back to the end of the chapter before.
    expect(page.locator(".fo-position")).to_have_text("5–6 / 6")
    page.keyboard.press("Escape")
    expect(page.get_by_role("button", name="Continue")).to_be_focused()
    assert first["id"] == chapters(folio, "Moon Garden")[0]["id"]


def test_the_reader_goes_on_where_somebody_stopped(open_page: OpenPage, folio: FolioAddon) -> None:
    chapter = chapters(folio, "Manual")[0]
    folio.desk.library.progress(chapter["id"], 1)
    page = open_page("#/folio", **PHONE)
    page.get_by_role("button", name="Manual").first.click()
    expect(page.locator(".fo-position")).to_have_text("2 / 3")
    page.go_back()
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(page.get_by_role("group", name="Works")).to_be_visible()


def test_reading_downwards_never_stops_between_chapters(open_page: OpenPage, folio: FolioAddon) -> None:
    first, _, third = chapters(folio, "Long Road")
    page = open_page("", viewport={"width": 700, "height": 500})
    read(page, first)
    expect(page.locator(".fo-stage")).to_have_attribute("data-mode", "strip")
    for _ in range(140):
        page.keyboard.press(" ")
        page.wait_for_timeout(40)
        if page.get_by_text("You have reached the end").count():
            break
    for _ in range(10):
        page.keyboard.press(" ")
    expect(page).to_have_url(re.compile(f"/read/{third['id']}$"))
    expect(page.get_by_text("You have reached the end")).to_be_visible()
    wait_for(lambda: all(chapter["read"] for chapter in chapters(folio, "Long Road")))
    assert page.locator(".fo-page img").count() < 12  # Pictures far away are not kept.


def test_the_look_of_the_pages(open_page: OpenPage, folio: FolioAddon) -> None:
    page = open_page("")
    read(page, chapters(folio, "Moon Garden")[0], 2)
    assert shown(page) == ["3", "2"]
    page.keyboard.press("d")
    page.get_by_role("group", name="Pages side by side").get_by_role("button", name="One").click()
    expect(page.locator(".fo-page")).to_have_count(1)
    page.get_by_role("group", name="Pages side by side").get_by_role("button", name="Two").click()
    page.get_by_role("switch", name="The first page stands alone").uncheck()
    expect(page.locator(".fo-position")).to_have_text("1–2 / 6")
    width = "() => document.querySelector('.fo-sheet').getBoundingClientRect().width"
    page.get_by_role("button", name="Full width").click()
    page.wait_for_function("() => document.querySelector('.fo-area').scrollHeight > innerHeight + 50")
    page.get_by_role("group", name="Size").get_by_role("button", name="Own").click()
    page.get_by_role("slider", name="Width of the pages").fill("150")
    page.wait_for_function(f"() => ({width})() > innerWidth * 1.4")
    page.get_by_role("button", name="Sepia").click()
    assert (
        page.evaluate("() => getComputedStyle(document.querySelector('.fo-area')).backgroundColor")
        == "rgb(239, 228, 205)"
    )
    page.get_by_role("group", name="Reading direction").get_by_role("button", name="Left to right").click()
    expect(page.locator(".fo-stage")).to_have_attribute("data-mode", "ltr")
    assert folio.desk.library.show(works(folio)["Moon Garden"]["id"])["mode"] == "ltr"
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    page.reload()  # This device remembers the look.
    read(page, chapters(folio, "Moon Garden")[0], 1)
    expect(page.locator(".fo-stage")).to_have_attribute("data-paper", "sepia")
    expect(page.locator(".fo-page")).to_have_count(2)


def test_reading_with_fingers(open_page: OpenPage, folio: FolioAddon) -> None:
    page = open_page("", **PHONE)
    read(page, chapters(folio, "Moon Garden")[0])
    page.touchscreen.tap(30, 300)
    expect(page.locator(".fo-position")).to_have_text("2 / 6")
    page.touchscreen.tap(330, 300)
    expect(page.locator(".fo-position")).to_have_text("1 / 6")
    expect(page.locator(".stage")).to_have_class(re.compile("quiet"))
    page.touchscreen.tap(180, 300)
    expect(page.locator(".stage")).not_to_have_class(re.compile("quiet"))
    # Two taps in the middle zoom, and two more go back.
    for zoomed in ("true", "false"):
        page.touchscreen.tap(180, 300)
        page.touchscreen.tap(180, 300)
        page.wait_for_function(
            f"() => (document.querySelector('.fo-area').scrollWidth > innerWidth + 50) === {zoomed}"
        )
        page.wait_for_timeout(300)
    swipe = """([from, to]) => { const area = document.querySelector('.fo-area'); const at = (type, x) => area.dispatchEvent(new PointerEvent(type, { bubbles: true, isPrimary: true, pointerId: 5, pointerType: 'touch', clientX: x, clientY: 300 }));
      at('pointerdown', from); at('pointermove', to); at('pointerup', to); }"""
    page.evaluate(swipe, [100, 250])  # Pulled to the right: the next one of a manga.
    expect(page.locator(".fo-position")).to_have_text("2 / 6")


def test_bookmarks_and_history(open_page: OpenPage, folio: FolioAddon) -> None:
    page = open_page("")
    read(page, chapters(folio, "Manual")[0], 2)
    page.get_by_role("button", name="Bookmark", exact=True).click()
    page.get_by_role("button", name="Add a note").click()
    page.get_by_role("textbox").fill("The important part")
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_role("button", name="Bookmark", exact=True)).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_role("dialog", name="Note")).to_have_count(0)
    page.get_by_role("button", name="Close", exact=True).click()
    page.goto(page.url.split("#")[0] + "#/folio/marks")
    page.get_by_role("button", name="The important part").click()
    expect(page.locator(".fo-position")).to_contain_text("2")
    page.keyboard.press("Escape")
    page.get_by_role("button", name=re.compile("^Remove Manual")).click()
    expect(page.get_by_text("No bookmarks yet")).to_be_visible()
    page.get_by_role("group", name="Parts of Folio").get_by_role("button", name="History").click()
    expect(page.get_by_role("button", name=re.compile("^Manual"))).to_be_visible()
    page.get_by_role("button", name="Clear the history").click()
    page.get_by_role("button", name="Clear", exact=True).click()
    expect(page.get_by_text("Nothing read yet")).to_be_visible()


def test_an_old_answer_never_brings_a_bookmark_back(open_page: OpenPage, folio: FolioAddon) -> None:
    """Two devices, or a reader that closes, make the list load again while the first answer is on its way."""
    chapter = chapters(folio, "Manual")[0]
    folio.desk.library.mark(chapter["id"], 1, "Old")
    page = open_page("")
    slow = SlowAnswer(page, "**/api/addons/folio/marks?*")
    page.evaluate("location.hash = '#/folio/marks'")
    slow.wait()
    folio.desk.library.mark(chapter["id"], 1, None)
    folio.context.tell_pages()
    expect(page.get_by_text("No bookmarks yet")).to_be_visible()
    slow.arrive()
    expect(page.get_by_text("No bookmarks yet")).to_be_visible()


def test_the_next_book_stays_open_if_the_reader_just_closed(open_page: OpenPage, folio: FolioAddon, tmp_path: Path) -> None:  # fmt: skip
    shelf = tmp_path / "comics"
    for name in ("One", "Two"):
        cbz(shelf / name / "1.cbz", [UPRIGHT])
    choose(folio, shelf)
    one, two = (chapters(folio, name)[0]["id"] for name in ("One", "Two"))
    page = open_page(f"#/folio/read/{one}")
    expect(page.get_by_role("dialog")).to_be_visible()
    page.evaluate(
        "id => { document.querySelector('dialog[open]').close(); location.hash = `#/folio/read/${id}`; }", two
    )
    expect(page.get_by_role("dialog")).to_be_visible()
    page.wait_for_timeout(300)
    assert page.url.endswith(f"/read/{two}")
    expect(page.get_by_role("dialog")).to_have_count(1)


def test_a_damaged_page_and_a_missing_file_are_explained(
    open_page: OpenPage, folio: FolioAddon, tmp_path: Path
) -> None:
    shelf = tmp_path / "comics"
    cbz(shelf / "Torn" / "1.cbz", [UPRIGHT], more={"pages/2.png": b"no picture"})
    choose(folio, shelf)
    page = open_page("", expect="Failed to load resource")
    page.evaluate(f"location.hash = '#/folio/read/{chapters(folio, 'Torn')[0]['id']}/2'")
    expect(page.locator(".fo-note")).to_contain_text("damaged")
    page.keyboard.press("Escape")
    expect(page.locator(".fo-note")).to_have_count(0)
    gone = chapters(folio, "Manual")[0]
    (shelf / "Manual.pdf").unlink()
    page.evaluate(f"location.hash = '#/folio/read/{gone['id']}'")
    expect(page.locator(".fo-note")).to_contain_text("no longer there")
    page.locator(".fo-note").get_by_role("button", name="Close").click()
    expect(page.get_by_role("dialog")).to_have_count(0)


def test_adding_files_and_choosing_a_folder(open_page: OpenPage, veil: Application, tmp_path: Path) -> None:
    page = open_page("#/folio")
    expect(page.get_by_text("Read your comics and books")).to_be_visible()
    page.get_by_role("button", name="Add single files").click()
    page.locator("dialog input[type=file]").set_input_files(cbz(tmp_path / "Sun 1.cbz"))
    page.get_by_role("button", name="Add to Folio").click()
    page.get_by_role("group", name="Works").get_by_role("button", name="Sun").click()
    page.get_by_role("main").get_by_role("button", name="More", exact=True).click()
    page.get_by_role("button", name="Delete from Folio").click()
    page.get_by_role("button", name="Delete", exact=True).click()
    expect(page.get_by_text("Read your comics and books")).to_be_visible()
    assert list(folio_of(veil).context.storage.iterdir()) == []


@pytest.mark.parametrize(
    "options", [{}, DARK, PHONE, {**PHONE, **DARK}], ids=["light", "dark", "phone", "dark phone"]
)
def test_everything_can_be_seen_and_touched(
    open_page: OpenPage, folio: FolioAddon, options: dict[str, Any]
) -> None:
    moon = chapters(folio, "Moon Garden")
    folio.desk.library.progress(moon[0]["id"], 2)
    folio.desk.library.mark(moon[0]["id"], 2, "A note")
    page = open_page("#/folio", **options)
    problems: dict[str, Any] = {}

    def check(name: str) -> None:
        page.wait_for_timeout(300)
        if found := page.evaluate(CHECK_DESIGN):
            problems[name] = found

    expect(page.locator(".tile img.ready")).to_have_count(3)
    check("library")
    page.get_by_role("button", name="Everything").click()
    check("filter")
    page.keyboard.press("Escape")
    for name in ("history", "marks", f"work/{works(folio)['Moon Garden']['id']}"):
        page.evaluate(f"location.hash = '#/folio/{name}'")
        expect(page.locator(".fo-open").first).to_be_visible()
        check(name)
    read(page, moon[1], 2)
    check("reader")
    page.get_by_role("button", name="Chapters").click()
    check("chapters")
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Display").click()
    check("display")
    page.keyboard.press("Escape")
    page.keyboard.press("End")
    page.keyboard.press(" ")
    check("end")
    assert not problems


def test_everything_with_a_gamepad(open_page: OpenPage, folio: FolioAddon) -> None:
    """Find a manga with the on-screen keyboard, read it, change the look, and put it on a shelf."""
    page = open_page("")
    page.context.add_init_script(FAKE_PAD)
    page.goto(page.url + "#/folio")
    page.reload()
    expect(page.locator(".tile img.ready")).to_have_count(3)
    pad = Pad(page)
    pad.press("Y", "Y")  # The search of everything, and then the one of the page.
    pad.type("moon")
    pad.press("START")
    expect(page.locator(".tile")).to_have_count(1)
    pad.go_to("Moon Garden, 3 unread", ("DOWN",))
    pad.press("A")
    expect(page.get_by_role("button", name="Start reading")).to_be_visible()
    pad.go_to("Start reading")
    pad.press("A")
    position = page.locator(".fo-position")
    expect(position).to_have_text("1 / 6")
    pad.press("LEFT")
    expect(position).to_have_text("2–3 / 6")
    pad.press("RB")
    expect(position).to_have_text("4 / 6")
    pad.press("LB")
    expect(position).to_have_text("2–3 / 6")
    pad.press("X")
    expect(page.get_by_role("button", name="Bookmark", exact=True)).to_have_attribute("aria-pressed", "true")
    pad.press("RT", "RT", "RT")
    page.wait_for_function("() => document.querySelector('.fo-area').scrollWidth > innerWidth + 50")
    before = page.evaluate("() => document.querySelector('.fo-area').scrollTop")
    page.evaluate("() => { testPad.axes = [0, 0, 0, 1]; }")
    page.wait_for_function(f"() => document.querySelector('.fo-area').scrollTop > {before} + 20")
    page.evaluate("() => { testPad.axes = [0, 0, 0, 0]; }")
    pad.press("LT", "LT", "LT", "LT")
    pad.press("START")  # The display panel.
    pad.walk_to("Sepia")
    pad.press("A")
    expect(page.locator(".fo-stage")).to_have_attribute("data-paper", "sepia")
    pad.press("B")
    pad.press("Y")  # The chapters.
    pad.go_to("Chapter 3", ("DOWN",))
    pad.press("A")
    expect(page.locator(".top .soft")).to_have_text("Chapter 3")
    pad.press("A")  # The bars, with the scrubber.
    pad.go_to("Page", ("UP",))
    pad.press("LEFT")
    expect(position).to_have_text("2–3 / 6")
    pad.press("B", "B")
    expect(page.get_by_role("dialog")).to_have_count(0)
    pad.walk_to("Shelves")
    pad.press("A")
    pad.go_to("New shelf")
    pad.press("A", "A")
    pad.type("best")
    pad.press("START")  # Done, and with it the shelf.
    expect(page.get_by_role("button", name="New shelf")).to_be_focused()
    pad.go_to("best", ("UP", "DOWN"))
    pad.press("A")
    pad.go_to("Done")
    pad.press("A")
    expect(page.get_by_role("button", name="1 shelf")).to_be_focused()
    pad.press("B")
    expect(page.get_by_role("group", name="Works")).to_be_visible()
