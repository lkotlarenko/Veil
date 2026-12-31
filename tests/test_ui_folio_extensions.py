# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Extensions of Folio in a real browser: repositories, sites, filters, settings and reading."""

from __future__ import annotations

import json
import os
import threading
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
from tests.comics import API, folio_of
from tests.extensions import HOST, ComicSite, package, source
from tests.helpers import Answer, Browser, FakeWeb, wait_for
from tests.test_folio_extensions import added, opened
from tests.test_ui_folio import DARK, PHONE
from tests.tools import needs_tools, use_tools
from veil.addons.folio import checks
from veil.addons.folio.addon import FolioAddon
from veil.app import Application
from veil.security import window

expect = playwright.expect
pytestmark = needs_tools


@pytest.fixture
def folio(veil: Application) -> FolioAddon:
    use_tools(veil)
    return folio_of(veil)


@pytest.fixture
def site(filled: Application, web: FakeWeb) -> ComicSite:
    comics = ComicSite(web)
    comics.offer(source())
    comics.offer(source("de.other", info={"name": "Andere Seite", "languages": ["de"]}))
    comics.offer(source("en.adult", info={"name": "Late Shelf", "contentRating": 2}))
    comics.offer(source("en.future", info={"name": "Future Shelf"}), minAppVersion="0.10")
    return comics


@pytest.fixture
def here(folio: FolioAddon, veil: Application, browser: Browser, site: ComicSite) -> str:
    """An extension that is installed already."""
    folio.context.settings.set("extensions", True)
    return added(veil, browser)


def look(page: Any, name: str) -> None:
    """Check the design, and keep a picture if somebody wants to see it."""
    page.wait_for_timeout(250)
    if folder := os.environ.get("SHOTS"):
        page.screenshot(path=Path(folder) / f"{name}.png")
    assert page.evaluate(CHECK_DESIGN) == []


def test_from_nothing_to_reading(open_page: OpenPage, folio: FolioAddon, site: ComicSite) -> None:
    page = open_page("#/folio/discover")
    page.get_by_role("button", name="Allow extensions").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("small programs by other people")
    dialog.get_by_role("button", name="Allow").click()
    page.get_by_role("button", name="Add a repository").click()
    page.get_by_role("dialog").get_by_label("Address").fill("repo.example")
    page.get_by_role("dialog").get_by_role("button", name="Add").click()
    expect(page.get_by_text("Test Repository")).to_be_visible()
    # Things for adults only appear when somebody asks for them.
    expect(page.get_by_text("Late Shelf")).to_have_count(0)
    page.get_by_role("button", name="Everything").click()
    expect(page.get_by_text("Late Shelf")).to_be_visible()
    expect(page.get_by_role("button", name="Install Future Shelf")).to_be_disabled()
    page.get_by_role("button", name="All languages").click()
    page.get_by_role("dialog").get_by_role("button", name="English").click()
    expect(page.locator(".fo-offer")).to_have_count(3)
    page.get_by_role("button", name="English").click()
    page.get_by_role("dialog").get_by_role("button", name="All languages").click()
    page.get_by_role("searchbox", name="Find an extension").fill("test")
    expect(page.locator(".fo-offer")).to_have_count(1)
    page.get_by_role("button", name="Install Test Shelf").click()
    expect(page.get_by_text("Test Shelf is ready to use.")).to_be_visible()
    expect(page.get_by_role("button", name="Remove Test Shelf")).to_be_visible()
    page.get_by_role("button", name="Discover").click()
    page.get_by_role("button", name="Test Shelf").first.click()
    expect(page.get_by_role("heading", name="Fresh today")).to_be_visible()
    page.get_by_role("button", name="Everything popular").click()
    works = page.get_by_role("group", name="Works").get_by_role("button")
    expect(works).to_have_count(4)
    page.get_by_role("button", name="Show more").click()
    expect(works).to_have_count(8)
    works.first.click()
    expect(page.get_by_text("A garden & its moon.")).to_be_visible()
    page.get_by_role("button", name="Add to library").click()
    page.get_by_role("button", name="Start reading").click()
    expect(page.locator(".fo-page img").first).to_be_visible()
    for _ in range(2):
        page.keyboard.press("ArrowLeft")  # It is read from right to left.
        page.wait_for_timeout(150)
    words = page.get_by_text("Thank you for reading.")
    expect(words).to_be_visible()
    # The book is read from right to left, its words are not.
    assert words.evaluate("element => getComputedStyle(element).direction") == "ltr"


def test_searching_with_filters(open_page: OpenPage, here: str, site: ComicSite) -> None:
    page = open_page(f"#/folio/site/{here}")
    expect(page.get_by_role("heading", name="Fresh today")).to_be_visible()
    page.get_by_role("button", name="Filters").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("button", name="Moon", exact=True).click()
    dialog.get_by_role("button", name="Loud: any").click()
    dialog.get_by_role("button", name="Loud: with").click()
    expect(dialog.get_by_role("button", name="Loud: without")).to_be_visible()
    dialog.get_by_role("button", name="Search").click()
    expect(page.get_by_role("button", name="Filters (2)")).to_be_visible()
    works = page.get_by_role("group", name="Works").get_by_role("button")
    expect(works).to_have_count(4)
    assert any("genre=moon&sort=1down&tags=-Loud" in seen.path for seen in site.asked)
    page.get_by_role("searchbox", name="Search on this site").fill("garden 2")
    page.keyboard.press("Enter")
    expect(works).to_have_count(1)
    works.first.click()
    expect(page.get_by_role("heading", name="Moon Garden 2")).to_be_visible()
    page.get_by_role("button", name="Back").click()
    expect(works).to_have_count(1)
    page.get_by_role("button", name="Start", exact=True).click()
    expect(page.get_by_role("heading", name="Fresh today")).to_be_visible()


def test_the_settings_of_a_site(open_page: OpenPage, here: str, site: ComicSite, browser: Browser) -> None:
    page = open_page(f"#/folio/site/{here}", expect="400")
    page.get_by_role("button", name="Settings of this site").click()
    dialog = page.get_by_role("dialog", name="Settings of Test Shelf")
    dialog.get_by_role("button", name="German").click()
    expect(dialog.get_by_role("button", name="German")).to_be_focused()
    dialog.get_by_role("switch", name="Show everything").click()
    dialog.get_by_role("button", name="Nickname").click()
    page.get_by_role("dialog", name="Nickname").get_by_role("textbox").fill("Ellipsis")
    page.get_by_role("dialog", name="Nickname").get_by_role("button", name="Save").click()
    expect(dialog.get_by_text("Ellipsis")).to_be_visible()
    dialog.get_by_role("button", name="Log in").click()
    login = page.get_by_role("dialog", name="Log in to Test Shelf")
    login.get_by_label("Your name there").fill("reader")
    login.get_by_label("Password").fill("wrong")
    login.get_by_role("button", name="Log in").click()
    expect(login.get_by_role("alert")).to_contain_text("did not accept")
    login.get_by_label("Password").fill("pass")
    login.get_by_role("button", name="Log in").click()
    expect(dialog.get_by_text("Logged in")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.get_by_role("heading", name="Fresh today")).to_be_visible()
    values = {item["key"]: item.get("value") for item in browser.get(f"{API}options?id={here}").json["items"]}
    assert values["language"] == "de"


def test_updates_and_removing(open_page: OpenPage, here: str, site: ComicSite) -> None:
    page = open_page("#/folio/extensions")
    expect(page.get_by_role("button", name="Remove Test Shelf")).to_be_visible()
    site.offer(source(version=2))
    page.get_by_role("button", name="Check for updates").click()
    page.get_by_role("button", name="Update Test Shelf").click()
    expect(page.get_by_text("Version 2 · Installed")).to_be_visible()
    page.get_by_role("button", name="Remove Test Shelf").click()
    page.get_by_role("dialog").get_by_role("button", name="Remove").click()
    expect(page.get_by_role("button", name="Install Test Shelf")).to_be_visible()


def test_an_extension_from_a_file(open_page: OpenPage, folio: FolioAddon, filled: Application) -> None:
    folio.context.settings.set("extensions", True)
    page = open_page("#/folio/extensions")
    page.get_by_role("button", name="From a file").click()
    with page.expect_file_chooser() as chooser:
        page.get_by_role("dialog").get_by_role("button", name="From this device").click()
    chooser.value.set_files(
        {"name": "shelf.aix", "mimeType": "application/octet-stream", "buffer": package()}
    )
    page.get_by_role("dialog").get_by_role("button", name="Install").click()
    expect(page.get_by_role("button", name="Remove Test Shelf")).to_be_visible()


def test_the_program_is_set_up_with_one_click(
    open_page: OpenPage, filled: Application, monkeypatch: pytest.MonkeyPatch
) -> None:
    folio_of(filled).context.settings.set("extensions", True)
    monkeypatch.setattr(filled.binaries, "_of_system", lambda package: {})
    page = open_page("#/folio/extensions")
    expect(page.get_by_role("heading", name="One step to set up")).to_be_visible()
    expect(page.get_by_text("Extensions run in Deno")).to_be_visible()


def test_a_site_that_checks_browsers(open_page: OpenPage, here: str, site: ComicSite) -> None:
    site.guarded = True
    page = open_page(f"#/folio/site/{here}/list/popular", expect="502")
    expect(page.get_by_text("you can pass the check yourself")).to_be_visible()
    site.guarded = False
    page.get_by_role("button", name="Try again").click()
    expect(page.get_by_role("group", name="Works").get_by_role("button")).to_have_count(4)


@pytest.mark.parametrize("theme", [{}, DARK], ids=["light", "dark"])
@pytest.mark.parametrize("screen", [{}, PHONE], ids=["desktop", "phone"])
def test_the_design(
    open_page: OpenPage, here: str, browser: Browser, site: ComicSite, screen: Any, theme: Any
) -> None:
    name = f"{'phone' if screen else 'desk'}{'-dark' if theme else ''}"
    page = open_page("#/folio/discover", **screen, **theme)
    expect(page.get_by_role("button", name="Test Shelf").first).to_be_visible()
    look(page, f"{name}-discover")
    page.get_by_role("button", name="Extensions").click()
    expect(page.locator(".fo-offer").first).to_be_visible()
    look(page, f"{name}-extensions")
    page.evaluate(f"location.hash = '#/folio/site/{here}'")
    expect(page.get_by_role("heading", name="Fresh today")).to_be_visible()
    look(page, f"{name}-site")
    page.get_by_role("button", name="Filters").click()
    page.get_by_role("button", name="Loud: any").click()
    look(page, f"{name}-filters")
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Settings of this site").click()
    expect(page.get_by_role("dialog").get_by_text("Quality", exact=True)).to_be_visible()
    look(page, f"{name}-options")
    page.keyboard.press("Escape")
    page.evaluate(f"location.hash = '#/folio/read/{opened(browser)}/4'")
    expect(page.get_by_text("Thank you for reading.")).to_be_visible()
    look(page, f"{name}-words")


def test_everything_with_a_gamepad(open_page: OpenPage, folio: FolioAddon, site: ComicSite) -> None:
    """Allow extensions, add a repository, install one, change its settings, search with a filter, and read."""
    page = open_page("")
    page.context.add_init_script(FAKE_PAD)
    page.goto(page.url + "#/folio/discover")
    page.reload()
    pad = Pad(page)
    expect(page.get_by_role("button", name="Add a catalog")).to_be_focused()
    pad.walk_to("Allow extensions")
    pad.press("A")
    pad.walk_to("Allow")
    pad.press("A")
    expect(page.get_by_role("button", name="Add a repository")).to_be_visible()
    pad.walk_to("Add a repository")
    pad.press("A", "A")
    pad.type("repo.example")
    pad.press("START")
    expect(page.locator(".fo-offer")).to_have_count(3)
    pad.press("Y", "Y")  # The search of everything, and then the one of the page.
    pad.type("test")
    pad.press("START")
    expect(page.locator(".fo-offer")).to_have_count(1)
    pad.walk_to("Install")
    pad.press("A")
    expect(page.get_by_role("button", name="Remove Test Shelf")).to_be_visible()
    pad.press("B")
    pad.walk_to("Test Shelf")
    pad.press("A")
    expect(page.get_by_role("heading", name="Fresh today")).to_be_visible()
    pad.walk_to("Settings of this site")
    pad.press("A")
    options = page.get_by_role("dialog", name="Settings of Test Shelf")
    pad.walk_to("German")
    pad.press("A")
    expect(options.get_by_role("button", name="German")).to_have_attribute("aria-pressed", "true")
    pad.press("B")
    expect(options).to_have_count(0)
    expect(page.get_by_role("heading", name="Fresh today")).to_be_visible()
    expect(page.get_by_role("button", name="Settings of this site")).to_be_focused()
    pad.walk_to("Filters")
    pad.press("A")
    pad.walk_to("Loud")
    pad.press("A", "A")
    pad.walk_to("Search")
    pad.press("A")
    expect(page.get_by_role("button", name="Filters (1)")).to_be_visible()
    pad.press("Y", "Y")  # The search of everything, and then the one of the page.
    pad.type("garden 3")
    pad.press("START")
    expect(page.locator(".tile")).to_have_count(1)
    assert "q=garden%203" in site.asked[-2].path + site.asked[-1].path
    pad.go_to("Moon Garden 3", ("DOWN",))
    pad.press("A")
    expect(page.get_by_role("button", name="Start reading")).to_be_visible()
    pad.walk_to("Start reading")
    pad.press("A")
    expect(page.locator(".fo-position")).to_have_text("1 / 4")
    pad.press("B", "B")
    expect(page.locator(".tile")).to_have_count(1)


def test_a_check_of_the_browser_leads_to_the_session(open_page: OpenPage, here: str, site: ComicSite) -> None:
    site.guarded = True
    page = open_page("#/folio/site/en.shelf", expect="502 (Bad Gateway)")
    expect(page.get_by_text("This site checks browsers before it answers.")).to_be_visible()
    look(page, "browser-check")
    page.get_by_role("button", name="Enter cookies by hand").click()
    dialog = page.get_by_role("dialog", name="Browser check of")
    verify = dialog.get_by_role("link", name="Open site to verify")
    assert verify.get_attribute("href") == f"https://{HOST}" and "noopener" in verify.get_attribute("rel")
    look(page, "browser-session")
    dialog.get_by_role("textbox", name="Cookies").fill("passed=yes")
    dialog.get_by_role("button", name="Save").click()
    expect(page.get_by_role("heading", name="Fresh today")).to_be_visible()
    assert site.asked[-1].headers["User-Agent"] == page.evaluate("navigator.userAgent")
    page.get_by_role("button", name="Settings of this site").click()
    page.get_by_role("button", name="Browser check and cookies").click()
    dialog.get_by_role("button", name="In another browser").click()
    dialog.get_by_role("textbox", name="User agent of that browser").fill("Mine/2")
    dialog.get_by_role("button", name="Save").click()
    expect(dialog).to_have_count(0)
    page.keyboard.press("Escape")
    expect(page.get_by_role("heading", name="Fresh today")).to_be_visible()
    wait_for(lambda: site.asked[-1].headers["User-Agent"] == "Mine/2")


def test_a_check_is_passed_in_a_window_and_the_page_goes_on(
    open_page: OpenPage, here: str, site: ComicSite, monkeypatch: pytest.MonkeyPatch
) -> None:
    answers: list[window.Passed | None] = [None, window.Passed("Window/1", "good")]
    found = window.InstalledBrowser("Firefox", "firefox", Path("/usr/bin/firefox"))
    go = threading.Event()

    def pass_check(*_given: Any, **_more: Any) -> window.Passed | None:
        assert go.wait(20)
        go.clear()
        return answers.pop(0)

    monkeypatch.setattr(window, "installed_browser", lambda: found)
    monkeypatch.setattr(window, "pass_check", pass_check)
    monkeypatch.setattr(checks, "has_screen", lambda: True)
    site.guarded, site.token = True, "cf_clearance=good"
    page = open_page("#/folio/site/en.shelf", expect="502 (Bad Gateway)")
    page.get_by_role("button", name="Pass the check").click()
    dialog = page.get_by_role("dialog", name="Browser check of")
    expect(dialog).to_contain_text("A window of Firefox opens on this computer.")
    look(page, "browser-window")
    go.set()
    expect(dialog).to_contain_text("The window was closed before the check was passed.")
    dialog.get_by_role("button", name="Close").last.click()
    page.get_by_role("button", name="Pass the check").click()
    go.set()
    expect(page.get_by_role("heading", name="Fresh today")).to_be_visible()
    page.get_by_role("button", name="Settings of this site").click()
    page.get_by_role("button", name="Browser check and cookies").click()
    expect(dialog.get_by_role("button", name="Open in verification window")).to_be_focused()
    look(page, "browser-choices")
    dialog.get_by_role("button", name="Clear source cookies").click()
    expect(dialog).to_have_count(0)
    page.keyboard.press("Escape")
    expect(page.get_by_text("This site checks browsers before it answers.")).to_be_visible()


@pytest.mark.parametrize("letters", [100, 150])
def test_lists_for_rakuyomi_are_pasted(
    open_page: OpenPage, folio: FolioAddon, site: ComicSite, web: FakeWeb, letters: int
) -> None:
    """Several addresses at once, on a phone. What does not work is named, and the rest is there."""
    folio.context.settings.set("extensions", True)
    offered = {"id": "en.older", "name": "Old Shelf", "version": 3, "lang": "en", "nsfw": 0, "file": "en.older-v3.aix"}  # fmt: skip
    web.pages["old.example"] = Answer(body=json.dumps([offered]).encode())
    site.files["/sources/en.older-v3.aix"] = b""
    kotlin = {"name": "A", "pkg": "org.example.a", "apk": "a.apk", "lang": "en", "version": "1.4.2"}
    web.pages["other.example"] = Answer(body=json.dumps([kotlin]).encode())
    page = open_page("#/folio/extensions", **PHONE)
    page.evaluate("size => { document.documentElement.style.fontSize = size + '%'; }", letters)
    page.get_by_role("button", name="Add a repository").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Address").fill(
        "https://old.example/index.min.json\nhttps://other.example/index.min.json"
    )
    look(page, f"folio-lists-{letters}")
    dialog.get_by_role("button", name="Add").click()
    failed = page.get_by_role("dialog", name="Not every repository could be added")
    expect(failed).to_contain_text("another kind of extension")
    expect(failed).to_contain_text("https://other.example/index.min.json")
    look(page, f"folio-lists-failed-{letters}")
    page.keyboard.press("Escape")
    expect(page.get_by_role("button", name="Install Old Shelf")).to_be_visible()
    expect(page.get_by_role("button", name="Add a repository")).to_be_visible()
