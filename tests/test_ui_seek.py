# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The page of Seek: the first engine, searching with every device, pictures, reading, and what is kept."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, OpenPage
from tests.helpers import Answer, Browser, FakeWeb
from tests.looks import CHECK_STRUCTURE, LOOKS
from tests.searching import ENGINE, add, add_wiki, results, serve, site
from tests.test_ui_gallery import DESKTOP, PHONE, dialog, expect

WORD = "Donaudampfschifffahrtsgesellschaft"
LONG_RESULT = ("https://long.example/" + "a" * 300, f"{WORD}{WORD}{WORD}", f"{WORD * 5} and a text")


def look(page: Any, name: str) -> None:
    if folder := os.environ.get("VEIL_SCREENS"):
        page.wait_for_timeout(300)
        page.screenshot(path=Path(folder) / f"{name}.png")
    assert page.evaluate(CHECK_DESIGN) == [], name
    assert page.evaluate(CHECK_STRUCTURE) == [], name


@pytest.fixture
def engines(browser: Browser, web: FakeWeb) -> None:
    serve(web, ENGINE, site(1), LONG_RESULT, *(site(number) for number in range(2, 9)))
    web.pages["one1.example"] = Answer(body=f"<title>Harbour</title><article><h1>Harbour</h1><p>{'Ships come and go. ' * 60}</p></article>".encode(), headers={"Content-Type": "text/html"})  # fmt: skip
    add(browser)
    add_wiki(browser, web)


def test_the_first_engine(open_page: OpenPage, web: FakeWeb) -> None:
    serve(web)
    web.pages["empty.example"] = Answer(body=b"<div id=app></div>")
    page = open_page("#/seek", expect="status of 400", **PHONE)
    expect(page.get_by_text("Whom should Veil ask?")).to_be_visible()
    look(page, "seek-empty")
    page.locator("main").get_by_role("button", name="Add a search engine").click()
    dialog(page).get_by_label("Address").fill("https://empty.example/?q={query}")
    look(page, "seek-add")
    dialog(page).get_by_role("button", name="Try and add").click()
    expect(dialog(page).get_by_role("alert")).to_contain_text("found no results")
    dialog(page).get_by_label("Address").fill(f"https://{ENGINE}/search?q=%s")
    dialog(page).get_by_role("button", name="Try and add").click()
    expect(page.get_by_text("Whom should Veil ask?")).to_have_count(0)
    page.get_by_role("searchbox", name="Search the web").fill("ships")
    page.keyboard.press("Enter")
    expect(page.locator(".seek-result")).to_have_count(8)
    assert page.url.endswith("#/seek/find/ships")


@pytest.mark.usefixtures("engines")
def test_searching_keeping_and_reading(open_page: OpenPage, browser: Browser) -> None:
    page = open_page("#/seek/find/big+ships", **DESKTOP)
    expect(page.locator(".seek-result")).to_have_count(11)
    expect(page.get_by_role("searchbox", name="Search the web")).to_have_value("big ships")
    look(page, "seek-results")
    first = page.locator(".seek-result").filter(has_text="Result 1 of one")
    link = first.get_by_role("link")
    assert link.get_attribute("rel") == "noopener noreferrer" and link.get_attribute("target") == "_blank"
    first.get_by_role("button", name="Read here").click()
    expect(dialog(page).get_by_text("Ships come and go.").first).to_be_visible()
    look(page, "seek-reader")
    page.keyboard.press("Escape")
    first.get_by_role("button", name="Keep").click()
    dialog(page).get_by_label("Name").fill("Harbour")
    page.keyboard.press("Enter")
    expect(page.get_by_text("Kept in Harbour.")).to_be_visible()
    first.get_by_role("button", name="Show one1.example first").click()
    expect(first.get_by_role("button", name="Show one1.example first")).to_have_attribute("aria-pressed", "true")  # fmt: skip
    page.locator(".seek-result").filter(has_text="Result 2 of one").get_by_role("button", name="Never show one2.example again").click()  # fmt: skip
    expect(page.locator(".seek-result")).to_have_count(10)
    page.get_by_role("button", name="Undo").click()
    expect(page.locator(".seek-result")).to_have_count(11)
    page.get_by_role("button", name="Save this search").click()
    page.keyboard.press("Enter")
    expect(page.get_by_text("The search is saved.")).to_be_visible()
    page.get_by_role("link", name="Kept", exact=True).click()
    page.locator(".pill", has_text="Harbour").click()
    expect(page.get_by_role("link", name="Result 1 of one")).to_be_visible()
    look(page, "seek-kept")
    page.get_by_role("link", name="big ships").first.click()
    expect(page.locator(".seek-result")).to_have_count(11)


@pytest.mark.usefixtures("engines")
def test_pictures_and_the_keyboard(open_page: OpenPage) -> None:
    page = open_page("#/seek", **DESKTOP)
    expect(page.get_by_role("searchbox", name="Search the web")).to_be_focused()
    page.keyboard.type("!img ships")
    page.keyboard.press("Enter")
    expect(page.locator(".tile").first).to_be_visible()
    look(page, "seek-pictures")
    page.get_by_role("group", name="Shape").get_by_role("button", name="Tall").click()
    expect(page.locator(".tile")).to_have_count(0)
    page.get_by_role("group", name="Shape").get_by_role("button", name="Wide").click()
    page.locator(".tile").first.click()
    expect(page.locator(".viewer img")).to_be_visible()
    page.keyboard.press("k")
    expect(page.get_by_role("heading", name="New collection")).to_be_visible()


@pytest.mark.usefixtures("engines")
def test_a_private_search_is_not_in_the_address(open_page: OpenPage) -> None:
    page = open_page("#/seek", **DESKTOP)
    page.get_by_role("button", name="Private").click()
    page.get_by_role("searchbox", name="Search the web").fill("secret thing")
    page.keyboard.press("Enter")
    expect(page.locator(".seek-result").first).to_be_visible()
    assert page.url.endswith("#/seek/private") and "secret" not in page.evaluate("JSON.stringify(localStorage)")  # fmt: skip


@pytest.mark.usefixtures("engines")
def test_answers_of_veil(open_page: OpenPage) -> None:
    page = open_page("#/seek/find/%23ff8800", **PHONE)
    expect(page.get_by_text("rgb(255, 136, 0)")).to_be_visible()
    look(page, "seek-colour")


@pytest.mark.usefixtures("engines")
def test_evil_results_do_nothing(open_page: OpenPage, web: FakeWeb) -> None:
    web.pages[ENGINE] = Answer(body=results(("https://evil.example/", "<img src=x onerror=window.evil=1> a title", "<script>window.evil=1</script> " * 3)))  # fmt: skip
    page = open_page("#/seek/find/x%20y", **DESKTOP)
    expect(page.get_by_text("<img src=x onerror=window.evil=1> a title")).to_be_visible()
    assert page.evaluate("window.evil") is None


@pytest.mark.usefixtures("engines")
def test_engines_lenses_and_rules(open_page: OpenPage) -> None:
    page = open_page("#/seek/engines", **PHONE)
    page.get_by_role("button", name="New lens").click()
    dialog(page).get_by_label("Name").fill("Sea")
    dialog(page).get_by_role("button", name="Wiki").click()
    look(page, "seek-lens")
    dialog(page).get_by_role("button", name="Save").click()
    page.get_by_role("button", name="New rule").click()
    dialog(page).get_by_label("Website").fill("one3.example")
    dialog(page).get_by_role("button", name="Never").click()
    dialog(page).get_by_role("button", name="Save").click()
    expect(page.get_by_text("one3.example")).to_be_visible()
    page.get_by_role("switch", name="Ask Find").click()
    look(page, "seek-engines")
    page.goto(page.url.replace("engines", "find/ships"))
    expect(page.locator(".seek-result")).to_have_count(2)
    page.get_by_role("button", name="Search lens").click()
    dialog(page).get_by_role("button", name="Sea", exact=True).click()
    expect(page.locator(".seek-tools").get_by_role("button", name="Sea", exact=True)).to_be_visible()


@pytest.mark.usefixtures("engines")
@pytest.mark.parametrize("name", list(LOOKS))
def test_it_fits_every_screen(open_page: OpenPage, name: str) -> None:
    options, prefs = LOOKS[name]
    page = open_page("", **options)
    page.evaluate("prefs => localStorage.setItem('veil.prefs', JSON.stringify(prefs))", prefs)
    for path in ("", "/find/ships", "/look/pictures/week/0/ships", "/kept", "/engines"):
        page.goto(page.url.split("#")[0] + f"#/seek{path}")
        page.reload()
        expect(page.locator("main h1").first).to_be_attached()
        if "ships" in path:
            expect(page.locator(".seek-result, .tile").first).to_be_visible()
        look(page, f"seek-{name}{path.replace('/', '-')}")
