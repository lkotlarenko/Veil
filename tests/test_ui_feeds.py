# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The page of Feeds: following, reading with keys, fingers and a gamepad, and what an article can become."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, OpenPage
from tests.files import picture
from tests.helpers import Answer, Browser, FakeWeb
from tests.looks import CHECK_STRUCTURE, LOOKS
from tests.music import mp3
from tests.test_feeds import BASE, LONG, SITE, item, rss
from tests.test_ui_gallery import DESKTOP, PHONE, dialog, expect, press
from veil.addons.feeds.addon import FeedsAddon
from veil.app import Application

WORD = "Donaudampfschifffahrtsgesellschaft"


def look(page: Any, name: str) -> None:
    if folder := os.environ.get("VEIL_SCREENS"):
        page.wait_for_timeout(300)
        page.screenshot(path=Path(folder) / f"{name}.png")
    assert page.evaluate(CHECK_DESIGN) == [], name
    assert page.evaluate(CHECK_STRUCTURE) == [], name


def subscribe(browser: Browser, web: FakeWeb) -> None:
    """Three feeds with many articles, a folder, long words, a picture and a sound."""
    web.pages[SITE] = Answer(body=picture(3), headers={"Content-Type": "image/png"})
    sound = '<enclosure url="https://news.example/episode.mp3" type="audio/mpeg" length="12345678"/>'
    body = f"<h2>Part</h2><p>Some <b>words</b> with <a href='https://example.org/'>a link</a>.</p><img src='/a.png'>{LONG * 3}<ul><li>{WORD}</li></ul><blockquote>Quoted</blockquote>"
    first = [item(number, body=body if number % 2 else "", more=sound if number == 25 else "") for number in range(1, 28)]  # fmt: skip
    for name, title, items in (("a", "Harbour news", first), ("b", f"{WORD} {WORD}", [item(1, f"{WORD} {WORD} and its ships")]), ("c", "Quiet blog", [item(2, "A walk")])):  # fmt: skip
        web.pages[f"{SITE}/{name}.xml"] = Answer(body=rss(*items, title=title))
        folder = {"folder_name": "Reading"} if name == "c" else {}
        feed = browser.post(f"{BASE}look", {"address": f"https://{SITE}/{name}.xml"}).json["feed"]
        if folder:
            browser.post(f"{BASE}feed/change", {"id": feed, "title": title, **folder})


@pytest.fixture
def feeds(veil: Application, browser: Browser, web: FakeWeb) -> FeedsAddon:
    subscribe(browser, web)
    addon = veil.addons.addons["feeds"]
    assert isinstance(addon, FeedsAddon)
    return addon


def shown(page: Any) -> Any:
    return page.locator(".fd-page h2")


def test_the_first_feed(open_page: OpenPage, veil: Application, web: FakeWeb) -> None:
    web.pages[f"{SITE}/"] = Answer(body=b'<link rel="alternate" type="application/rss+xml" title="Sport" href="/a.xml"><link rel="alternate" type="application/rss+xml" title="World" href="/b.xml">')  # fmt: skip
    web.pages["nowhere.example/"] = Answer(body=b"<html>Nothing")
    web.pages[f"{SITE}/b.xml"] = Answer(body=rss(item(1, "Ships"), title="World"))
    page = open_page("#/feeds", expect="status of 400", **DESKTOP)
    expect(page.get_by_text("Your own newspaper")).to_be_visible()
    look(page, "feeds-empty")
    page.locator("main").get_by_role("button", name="Follow a website").click()
    dialog(page).get_by_label("Address of the website").fill("nowhere.example")
    page.keyboard.press("Enter")
    expect(dialog(page).get_by_role("alert")).not_to_be_empty()
    dialog(page).get_by_label("Address of the website").fill(SITE)
    page.keyboard.press("Enter")
    expect(dialog(page).get_by_text("This website has several feeds")).to_be_visible()
    look(page, "feeds-several")
    dialog(page).get_by_role("button", name=re.compile("Follow.*World")).click()
    expect(page.locator(".fd-row")).to_have_count(1)
    expect(page.locator(".fd-listhead h2")).to_have_text("World")


def test_reading_with_the_keyboard(open_page: OpenPage, feeds: FeedsAddon) -> None:
    page = open_page("#/feeds", **DESKTOP)
    expect(page.locator(".fd-row")).to_have_count(29)
    look(page, "feeds-list")
    page.keyboard.press("j")
    expect(shown(page)).to_have_text("Article 27")
    expect(page.locator(".fd-text b, .fd-text strong").first).to_have_text("words")
    look(page, "feeds-article")
    page.keyboard.press("j")
    expect(shown(page)).to_have_text("Article 26")
    page.keyboard.press("s")
    expect(page.get_by_role("button", name="Take the star away")).to_have_attribute("aria-pressed", "true")
    page.keyboard.press("k")
    expect(shown(page)).to_have_text("Article 27")
    page.keyboard.press("m")
    expect(page.get_by_role("button", name="Mark as read", exact=True)).to_be_visible()
    unread = page.locator('.fd-source[data-path="unread"]')
    expect(unread).to_contain_text("28")
    expect(page.locator('.fd-source[data-path="starred"]')).to_contain_text("1")
    unread.click()
    expect(page.locator(".fd-listhead h2")).to_have_text("Unread")
    page.reload()
    expect(page.locator(".fd-row")).to_have_count(28)


def test_reading_on_a_phone(open_page: OpenPage, feeds: FeedsAddon) -> None:
    page = open_page("#/feeds", **PHONE)
    expect(page.locator(".fd-heading")).to_have_text("3 feeds")
    look(page, "feeds-phone-side")
    expect(page.locator(".fd-row").first).to_be_hidden()
    page.locator('.fd-source[data-path="unread"]').tap()
    row = page.locator(".fd-row").nth(3)
    look(page, "feeds-phone-list")
    row.tap()
    expect(shown(page)).to_have_text("Article 24")
    expect(page.locator(".fd-middle")).to_be_hidden()
    look(page, "feeds-phone-article")
    page.get_by_role("button", name="Next article").tap()
    expect(shown(page)).to_have_text("Article 23")
    page.get_by_role("button", name="Back to the list").tap()
    expect(page.locator(".fd-item.fd-read")).to_have_count(2)
    page.get_by_role("button", name="Your feeds").tap()
    expect(page.locator('.fd-source[data-path="unread"]')).to_contain_text("27")


def test_articles_are_read_when_they_leave_the_top(open_page: OpenPage, feeds: FeedsAddon) -> None:
    feeds.context.settings.set("scroll_reads", True)
    page = open_page("#/feeds/unread", **PHONE)
    row = page.locator(".fd-item").nth(6)
    row.evaluate("e => e.scrollIntoView({ block: 'start' })")
    expect(page.locator(".fd-item.fd-read")).to_have_count(5)
    page.reload()
    expect(page.locator(".fd-row")).to_have_count(24)


def test_everything_read_and_back(open_page: OpenPage, feeds: FeedsAddon) -> None:
    page = open_page("#/feeds/unread", **DESKTOP)
    press(page, "Mark all as read")
    expect(page.get_by_text("Everything read")).to_be_visible()
    look(page, "feeds-read")
    press(page, "Undo")
    expect(page.locator(".fd-row")).to_have_count(29)


def test_looks_cards_and_other_tools(open_page: OpenPage, feeds: FeedsAddon, web: FakeWeb) -> None:
    page = open_page("#/feeds/all", **DESKTOP)
    page.locator(".fd-row", has_text="Article 25").click()
    expect(page.get_by_text("With this article")).to_be_visible()
    expect(page.get_by_role("button", name=re.compile("Listen in Tunes"))).to_be_visible()
    press(page, "How articles look")
    dialog(page).get_by_role("button", name="Sepia").click()
    dialog(page).get_by_role("button", name="Newspaper").click()
    look(page, "feeds-look")
    page.keyboard.press("Escape")
    expect(page.locator(".fd-page")).to_have_attribute("data-paper", "sepia")
    look(page, "feeds-sepia")
    press(page, "Save or send")
    look(page, "feeds-send")
    dialog(page).get_by_role("button", name=re.compile("Make a card for learning")).click()
    expect(dialog(page).get_by_label("Front")).to_have_value("Article 25")
    look(page, "feeds-card")
    press(page, "Make the card")
    expect(page.get_by_text("The card is there.")).to_be_visible()
    press(page, "Save or send")
    dialog(page).get_by_role("button", name=re.compile("Keep as a note")).click()
    expect(page).to_have_url(re.compile("#/notes/note/"))
    page.goto(page.url.split("#")[0] + "#/feeds/article/25")
    page.get_by_role("button", name=re.compile("Download with Fetch")).click()
    expect(page).to_have_url(re.compile("#/fetch"))
    expect(page.locator("main")).to_contain_text("episode.mp3")


def test_an_episode_goes_to_tunes(open_page: OpenPage, feeds: FeedsAddon, browser: Browser, web: FakeWeb, tmp_path: Path) -> None:  # fmt: skip
    web.pages[f"{SITE}/episode.mp3"] = Answer(
        body=mp3(tmp_path / "episode.mp3").read_bytes(), headers={"Content-Type": "audio/mpeg"}
    )
    page = open_page("#/feeds/all", **DESKTOP)
    page.locator(".fd-row", has_text="Article 25").click()
    page.get_by_role("button", name=re.compile("Listen in Tunes")).click()
    dialog(page).get_by_role("button", name="Follow", exact=True).click()
    expect(page).to_have_url(re.compile("#/tunes/now"))
    expect(page.locator("main")).to_contain_text("Article 25")
    assert len(browser.get("/api/addons/tunes/shows").json["shows"]) == 1


def test_changing_what_is_followed(open_page: OpenPage, feeds: FeedsAddon) -> None:
    page = open_page("#/feeds/feed/1", **DESKTOP)
    expect(page.locator(".fd-row")).to_have_count(27)
    press(page, "More")
    look(page, "feeds-menu")
    dialog(page).get_by_role("button", name=re.compile("Name, folder")).click()
    dialog(page).get_by_label("Name", exact=True).fill("The sea")
    dialog(page).get_by_role("button", name="New folder").click()
    dialog(page).get_by_label("Name of the new folder").fill("Water")
    look(page, "feeds-change")
    press(page, "Save")
    expect(page.locator(".fd-listhead h2")).to_have_text("The sea")
    expect(page.locator('.fd-source[data-path^="folder/"]', has_text="Water")).to_be_visible()
    press(page, "Hide the feeds in Water")
    expect(page.locator('.fd-source[data-path="feed/1"]')).to_have_count(0)
    press(page, "More")
    dialog(page).get_by_role("button", name=re.compile("Stop following")).click()
    dialog(page).get_by_role("button", name="Stop following").click()
    expect(page.locator(".fd-heading")).to_have_text("2 feeds")


@pytest.mark.parametrize("name", list(LOOKS))
def test_it_fits_every_screen(open_page: OpenPage, feeds: FeedsAddon, name: str) -> None:
    options, prefs = LOOKS[name]
    page = open_page("", **options)
    page.evaluate("prefs => localStorage.setItem('veil.prefs', JSON.stringify(prefs))", prefs)
    for path in ("", "/all", "/article/25"):
        page.goto(page.url.split("#")[0] + f"#/feeds{path}")
        page.reload()
        page.locator(".fd-page h2" if "article" in path else ".fd-desk").wait_for()
        look(page, f"feeds-{name}{path.replace('/', '-')}")
        assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth"), path
