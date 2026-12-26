# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The search over everything, as people use it."""

from __future__ import annotations

import re
from typing import Any

import pytest

from tests.browser import (  # type: ignore[attr-defined]
    CHECK_DESIGN,
    FAKE_PAD,
    OpenPage,
    Pad,
    playwright,
)
from tests.helpers import Browser, wait_for
from tests.test_ui_screens import CHECK_STRUCTURE
from veil.app import ADDONS, Application

expect = playwright.expect
DARK = {"color_scheme": "dark"}
PHONE = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
ZOOMED = {"viewport": {"width": 640, "height": 400}}


def address(page: Any) -> str:
    return str(page.evaluate("location.hash"))


def ready(page: Any) -> Any:
    """Wait until the homepage is there."""
    expect(page.locator(".addon-card").first).to_be_visible()
    return page


def field(page: Any) -> Any:
    return page.get_by_role("searchbox", name="Search in Veil")


@pytest.mark.parametrize("options", [{}, DARK, PHONE, {**PHONE, **DARK}, ZOOMED, {"contrast": "more"}])
def test_the_search_is_readable_everywhere(
    open_page: OpenPage, browser: Browser, options: dict[str, Any]
) -> None:
    browser.post("/api/addons/notes/save", {"title": "Percent " + "W" * 100, "body": "x" * 400})
    page = ready(open_page("#/", **options))
    page.get_by_role("button", name="Search in Veil").click()
    expect(field(page)).to_be_focused()
    expect(page.locator(".find-hit").first).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    field(page).fill("percent")
    expect(page.get_by_role("region", name="Notes").get_by_role("link")).to_have_count(1)
    assert page.evaluate(CHECK_DESIGN) == []
    assert page.evaluate(CHECK_STRUCTURE) == []
    field(page).fill("qqqq")
    expect(page.get_by_role("status").filter(has_text="Nothing was found for “qqqq”")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []


def test_it_opens_from_everywhere_and_goes_to_the_place(open_page: OpenPage, browser: Browser) -> None:
    note = browser.post("/api/addons/notes/save", {"title": "Zebra crossing", "body": "Look left"}).json[
        "note"
    ]["id"]
    page = open_page("#/math/percent")
    expect(page.get_by_role("heading", name="Percentages")).to_be_visible()
    page.locator("main input").first.click()
    page.keyboard.press("Control+k")
    expect(field(page)).to_be_focused()
    page.keyboard.type("zebra")
    expect(page.get_by_role("link", name="Zebra crossing")).to_be_visible()
    page.keyboard.press("Enter")
    wait_for(lambda: address(page) == f"#/notes/note/{note}")
    expect(page.locator("dialog")).to_have_count(0)
    page.keyboard.press("Control+k")
    page.keyboard.type("rule of")
    page.keyboard.press("Enter")
    wait_for(lambda: address(page) == "#/math/three")
    expect(page.get_by_role("heading", name="Rule of three")).to_be_visible()
    page.keyboard.press("Control+k")
    page.keyboard.type("corners")
    page.get_by_role("region", name="Settings").get_by_role("link").first.click()
    wait_for(lambda: address(page).startswith("#/settings/general/"))


def test_the_arrows_go_through_the_results_and_letters_go_back(open_page: OpenPage) -> None:
    page = ready(open_page("#/"))
    page.locator("h1").first.focus()
    page.keyboard.press("/")
    expect(field(page)).to_be_focused()
    page.keyboard.type("text")
    page.keyboard.press("ArrowDown")
    expect(page.locator(".find-hit").first).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(page.locator(".find-hit").nth(1)).to_be_focused()
    page.keyboard.press("ArrowUp")
    page.keyboard.press("ArrowUp")
    expect(field(page)).to_be_focused()
    page.keyboard.press("ArrowDown")
    page.keyboard.type("s")
    expect(field(page)).to_have_value("texts")
    page.keyboard.press("Escape")
    expect(page.locator("dialog")).to_have_count(0)
    assert address(page) in {"", "#/"}


def test_results_that_come_later_do_not_take_the_focus_away(open_page: OpenPage, browser: Browser) -> None:
    browser.post("/api/addons/notes/save", {"title": "Text about text", "body": ""})
    page = ready(open_page("#/"))
    waiting: list[Any] = []
    page.route("**/api/search?*", lambda route: waiting.append(route))
    page.keyboard.press("Control+k")
    expect(field(page)).to_be_focused()
    page.keyboard.type("text")
    page.keyboard.press("ArrowDown")
    expect(page.locator(".find-hit").first).to_be_focused()
    before = page.evaluate("document.activeElement.getAttribute('href')")
    wait_for(lambda: page.evaluate("1") and waiting)
    waiting[0].continue_()
    expect(page.get_by_role("region", name="Notes")).to_be_visible()
    assert page.evaluate("document.activeElement.getAttribute('href')") == before


def test_somebody_who_types_fast_gets_the_answer_for_the_last_word(
    open_page: OpenPage, browser: Browser
) -> None:
    for title in ("Zebra", "Zebu"):
        browser.post("/api/addons/notes/save", {"title": title, "body": ""})
    page = ready(open_page("#/"))
    waiting: list[Any] = []
    page.route("**/api/search?*", lambda route: waiting.append(route))
    page.keyboard.press("Control+k")
    page.keyboard.type("zebr")
    wait_for(lambda: page.evaluate("1") and waiting)
    field(page).fill("zebu")
    page.wait_for_timeout(300)
    assert len(waiting) == 1, "one question at a time"
    waiting.pop().continue_()
    wait_for(lambda: page.evaluate("1") and waiting)
    waiting.pop().continue_()
    expect(page.get_by_role("region", name="Notes").get_by_role("link")).to_have_text(["Zebu"])


def test_the_page_that_is_open_can_be_searched_as_well(open_page: OpenPage) -> None:
    page = open_page("#/notes")
    expect(page.get_by_role("heading", name="Your notes")).to_be_visible()
    page.keyboard.press("Control+k")
    page.keyboard.type("milk")
    page.get_by_role("button", name="Search in all notes").click()
    own = page.get_by_role("searchbox", name="Search in all notes")
    expect(own).to_be_focused()
    expect(own).to_have_value("milk")


def test_a_gamepad_searches_everything(open_page: OpenPage, browser: Browser) -> None:
    note = browser.post("/api/addons/notes/save", {"title": "aaa", "body": ""}).json["note"]["id"]
    page = open_page("#/math")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.locator("main h1")).to_be_visible()
    pad = Pad(page)
    pad.press("Y")
    expect(field(page)).to_be_visible()
    expect(page.locator(".keys")).to_be_visible()
    pad.type("aaa")
    expect(field(page)).to_have_value("aaa")
    pad.press("START")
    expect(page.get_by_role("link", name="aaa")).to_be_focused()
    pad.press("A")
    wait_for(lambda: address(page) == f"#/notes/note/{note}")


def test_an_addon_that_is_off_is_not_in_the_search(open_page: OpenPage, filled: Application) -> None:
    filled.addons.switch("math", False)
    page = ready(open_page("#/"))
    page.keyboard.press("Control+k")
    page.keyboard.type("rule of three")
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("link")).to_have_text(["MathAddons"])  # Where it can be switched on.


@pytest.mark.parametrize("addon", [addon for addon in ADDONS if addon.shortcuts], ids=lambda addon: addon.id)
def test_every_shortcut_opens_what_it_says(open_page: OpenPage, addon: Any) -> None:
    """A wrong address would show the first page of the addon."""
    page = open_page(f"#/{addon.id}")
    page.wait_for_load_state("networkidle")
    first = page.locator("main").inner_text()
    for shortcut in addon.shortcuts:
        page.evaluate("path => { location.hash = path; }", f"#/{addon.id}/{shortcut.path}")
        page.wait_for_url(f"**#/{addon.id}/{shortcut.path}")
        page.wait_for_load_state("networkidle")
        same = "[aria-current=page], [aria-pressed=true]"
        dialog = page.get_by_role("dialog")
        seen = page.locator("main").inner_text() != first or page.locator(f"main :is({same})").count()
        assert seen or dialog.count(), shortcut
        if dialog.count():
            page.keyboard.press("Escape")
            expect(dialog).to_have_count(0)
        page.evaluate("path => { location.hash = path; }", f"#/{addon.id}")
        page.wait_for_load_state("networkidle")


def test_an_entry_of_a_list_is_shown_and_selected(open_page: OpenPage, browser: Browser) -> None:
    for number in range(12):
        browser.post("/api/addons/notes/share", {"text": f"Shared text {number}"})
    page = ready(open_page("#/"))
    page.keyboard.press("Control+k")
    page.keyboard.type("shared text 1")
    link = page.get_by_role("link", name=re.compile("^Shared text 1( |On)"))
    expect(link).to_be_visible()
    target = str(link.get_attribute("href"))
    link.click()
    wait_for(lambda: address(page) == target)
    entry = page.locator(f'[data-item="{target.removeprefix("#/notes/")}"]')
    expect(entry).to_be_in_viewport()
    wait_for(lambda: entry.evaluate("element => element.contains(document.activeElement)"))


def test_files_folders_and_tags_of_the_gallery_open(open_page: OpenPage, browser: Browser) -> None:
    def look() -> list[dict[str, Any]]:
        listed = browser.post("/api/addons/gallery/browse", {"search": "beach.webm"}).json["list"]
        found = browser.get(f"/api/addons/gallery/items?list={listed}&from=0&limit=9").json["items"]
        return [item for item in found if item["name"] == "beach.webm"]

    wait_for(look)
    beach = look()[0]
    browser.post("/api/addons/gallery/mark", {"ids": [beach["id"]], "add": ["by the sea/lake"], "remove": []})
    page = open_page("#/notes")
    expect(page.get_by_role("heading", name="Your notes")).to_be_visible()

    def go(text: str, name: str) -> None:
        page.keyboard.press("Control+k")
        page.keyboard.type(text)
        page.get_by_role("region", name="Gallery").get_by_role("link", name=name).first.click()

    go("beach", "beach.webm")
    expect(page.get_by_role("dialog", name="Viewer")).to_contain_text("beach.webm")
    page.keyboard.press("Escape")
    expect(page.get_by_role("button", name="beach.webm")).to_be_focused()
    assert "folder/" in address(page)
    go("lake", "by the sea/lake")
    expect(page.locator(".gallery-content .tile[data-index]:visible")).to_have_count(1)
    expect(page.get_by_role("button", name="Remove: Tag “by the sea/lake”")).to_be_visible()
    go(beach["place"].split("/")[-1], beach["place"].split("/")[-1])
    wait_for(lambda: "#/gallery/folder/" in address(page))
    expect(page.locator("[aria-current=page]").filter(has_text=beach["place"].split("/")[-1])).to_be_visible()


def test_a_window_that_just_closed_is_not_in_the_way(open_page: OpenPage) -> None:
    page = open_page("#/notes")
    expect(page.get_by_role("heading", name="Your notes")).to_be_visible()
    page.keyboard.press("Control+k")
    expect(page.get_by_role("dialog", name="Search")).to_be_visible()
    # The browser tells only later that a window was closed. Nobody has to wait for that.
    page.evaluate("""() => { document.querySelector('dialog.find').close();
      document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'k', ctrlKey: true, bubbles: true, cancelable: true })); }""")
    expect(page.get_by_role("dialog", name="Search")).to_be_visible()
    page.keyboard.type("lake")
    expect(page.get_by_role("searchbox", name="Search in Veil")).to_have_value("lake")


@pytest.mark.parametrize(("old", "new"), [("booru", "Boards"), ("video down", "Media Downloader")])
def test_a_tool_is_found_under_its_earlier_name(open_page: OpenPage, old: str, new: str) -> None:
    page = ready(open_page())
    page.keyboard.press("Control+k")
    field(page).fill(old)
    page.get_by_role("dialog").get_by_role("link", name=new).first.click()
    expect(page.get_by_role("heading", name=new, level=1)).to_be_visible()
