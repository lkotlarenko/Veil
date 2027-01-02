# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What addons from the builder can do for people, in the real frame: every beginning opens, and the newer parts work."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

import pytest

from tests.browser import OpenPage, playwright  # type: ignore[attr-defined]
from tests.helpers import Answer, Browser, FakeWeb
from tests.speaking import open_mouth, says
from tests.test_creator import ALL_STARTS
from tests.test_ui_community import frame_of, look
from tests.test_ui_creator import agree, allowed, seed
from tests.test_ui_folio import PHONE
from veil.app import Application

__all__ = ["allowed"]
expect = playwright.expect
FEED = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><title>News</title>
<entry><title>Second &lt;b&gt;news&lt;/b&gt;</title><link href="https://site.example/2"/><updated>2026-05-02T10:00:00Z</updated><content type="html">&lt;script&gt;steal()&lt;/script&gt;&lt;p&gt;Two words&lt;/p&gt;</content></entry>
<entry><title>First news</title><link href="https://site.example/1"/><updated>2026-05-01T10:00:00Z</updated><summary>One</summary></entry></feed>"""


def show(open_page: OpenPage, browser: Browser, start: str, **phone: Any) -> tuple[Any, Any]:
    """Begin with one of the templates and try it. Return the page and the frame."""
    place = seed(browser, start=start, name="My own tool")
    page = open_page(f"{place}/preview", expect="409", **phone)
    asks, heading = page.get_by_role("button", name="Look at it"), page.locator("iframe")
    expect(asks.or_(heading).first).to_be_visible()
    if asks.is_visible():
        agree(page)
    frame = frame_of(page)
    expect(frame.get_by_role("heading", level=1)).to_be_visible()
    return page, frame


@pytest.mark.parametrize("start", ALL_STARTS)
def test_every_beginning_opens_on_a_phone(
    open_page: OpenPage,
    allowed: Application,
    browser: Browser,
    start: str,
) -> None:
    page, frame = show(open_page, browser, start, **{**PHONE, "viewport": {"width": 390, "height": 800}})
    tabs = frame.get_by_role("navigation", name="Pages").get_by_role("button")
    for index in range(max(1, tabs.count())):
        if tabs.count():
            tabs.nth(index).click()
            expect(tabs.nth(index)).to_have_attribute("aria-pressed", "true")
        page.wait_for_timeout(300)
        expect(frame.get_by_role("alert").filter(has_text=re.compile(r"\w"))).to_have_count(0)
        assert frame.locator("body").evaluate("body => body.scrollWidth <= innerWidth"), (start, index)
        look(page, f"creator-start-{start}-{index}")


def test_the_projects_offer_the_tools_of_veil(open_page: OpenPage, allowed: Application) -> None:
    page = open_page("#/creator", expect="409")
    expect(page.get_by_role("heading", name="Start from a tool of Veil")).to_be_visible()
    look(page, "creator-blueprints")
    page.get_by_role("button", name=re.compile("^Notes")).click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_label("Name of your addon")).to_have_value("My notes")
    dialog.get_by_label("Your name").fill("Ada")
    dialog.get_by_role("button", name="Begin").click()
    expect(page.get_by_role("heading", name="My notes", level=1)).to_be_visible()


PARTS = {
    "version": 1,
    "tables": [{"id": "walks", "label": "Walks", "fields": [
        {"id": "title", "label": "Title", "kind": "text", "needed": True}, {"id": "day", "label": "Day", "kind": "date", "value": "today"},
        {"id": "km", "label": "Distance", "kind": "number", "unit": "km", "value": 4}, {"id": "hours", "label": "Hours", "kind": "number", "value": 2},
        {"id": "speed", "label": "Speed", "kind": "formula", "formula": "round(km / hours, 1)", "unit": "km/h"},
        {"id": "area", "label": "Where", "kind": "choice", "choices": ["Forest", "Town"], "value": "Forest"}, {"id": "liked", "label": "Liked", "kind": "switch"},
    ]}],
    "pages": [{"id": "home", "title": "Walks", "parts": [
        {"kind": "text", "text": "No walks yet", "when": {"table": "walks", "how": "empty"}},
        {"kind": "input", "name": "who", "label": "Who", "input": "text"},
        {"kind": "text", "text": "Hello {who}", "when": {"name": "who", "how": "filled"}},
        {"kind": "result", "label": "Words", "formula": "words(who) * 2"},
        {"kind": "button", "label": "Shout", "actions": [{"do": "reshape", "from": "who", "how": "upper", "into": "who"}]},
        {"kind": "form", "table": "walks"},
        {"kind": "number", "label": "In a row", "table": "walks", "of": "streak", "field": "day"},
        {"kind": "number", "label": "Fastest", "table": "walks", "of": "highest", "field": "speed", "trend": "day"},
        {"kind": "list", "table": "walks", "title": "title", "details": ["speed", "area"], "tick": "liked", "filters": ["area", "liked"], "sort": "speed", "order": "down"},
    ]}],
}  # fmt: skip


def test_rules_formulas_filters_and_ticks(
    open_page: OpenPage,
    allowed: Application,
    browser: Browser,
) -> None:
    page = open_page(f"{seed(browser, PARTS)}/pages")
    frame = frame_of(page)
    expect(frame.get_by_text("No walks yet")).to_be_visible()
    expect(frame.get_by_text("Hello")).to_be_hidden()
    frame.get_by_label("Who").fill("ada lovelace")
    expect(frame.get_by_text("Hello ada lovelace")).to_be_visible()
    expect(frame.get_by_role("status").filter(has_text="4")).to_be_visible()
    frame.get_by_role("button", name="Shout").click()
    expect(frame.get_by_label("Who")).to_have_value("ADA LOVELACE")
    for title, km, where in (("River", "9", "Forest"), ("Shops", "4", "Town")):
        frame.get_by_label("Title").fill(title)
        frame.get_by_role("spinbutton", name="Distance").fill(km)
        frame.get_by_role("combobox", name="Where").first.select_option(where)
        frame.get_by_role("button", name="Save").click()
        expect(frame.get_by_role("listitem").filter(has_text=title)).to_be_visible()
    expect(frame.get_by_text("No walks yet")).to_be_hidden()
    expect(frame.get_by_text("4.5 km/h · Forest")).to_be_visible()
    expect(frame.get_by_text("4.5 km/h", exact=True)).to_be_visible()  # The highest one.
    expect(frame.get_by_text("1 day", exact=True)).to_be_visible()
    assert frame.get_by_role("listitem").first.inner_text().startswith("River")
    frame.get_by_role("checkbox", name="Liked: Shops").check()
    expect(frame.get_by_role("checkbox", name="Liked: Shops")).to_be_checked()
    filters = frame.locator(".made-chips")
    filters.get_by_label("Liked").select_option(label="No")
    expect(frame.get_by_role("listitem")).to_have_count(1)
    expect(frame.get_by_role("listitem")).to_contain_text("River")
    filters.get_by_label("Where").select_option("Town")
    expect(frame.get_by_text("Nothing here yet.")).to_be_visible()
    look(page, "creator-parts")
    # The inspector shows what is really saved, and each question with its SQL.
    page.get_by_text("Look inside").first.click()
    rows = page.get_by_role("region", name="walks")
    expect(rows.get_by_role("cell", name="Shops")).to_be_visible()
    expect(page.get_by_text("2 rows")).to_be_visible()
    # Every new entry begins with the real day, also the second one.
    expect(rows.get_by_role("cell", name=date.today().isoformat(), exact=True)).to_have_count(2)
    look(page, "creator-inspector")
    page.get_by_role("button", name="What it asked for").click()
    expect(page.get_by_role("list", name="What it asked for").get_by_text(re.compile("INSERT INTO")).first).to_be_visible()  # fmt: skip
    look(page, "creator-events")


def test_an_older_answer_never_covers_a_newer_list(open_page: OpenPage, allowed: Application, browser: Browser) -> None:  # fmt: skip
    """Somebody ticks a box and chooses a filter at once. The list from before the filter may arrive late."""
    page = open_page(f"{seed(browser, PARTS)}/pages")
    frame = frame_of(page)
    for title in ("River", "Shops"):
        frame.get_by_label("Title").fill(title)
        frame.get_by_role("button", name="Save").click()
        expect(frame.get_by_role("listitem").filter(has_text=title)).to_be_visible()
    late: list[Any] = []
    early = True

    def hold(route: Any) -> None:
        if early and "SELECT" in (route.request.post_data or ""):
            late.append(route)
        else:
            route.continue_()

    page.route("**/ask", hold)
    frame.get_by_role("checkbox", name="Liked: Shops").check()
    for _ in range(100):
        if late:
            break
        page.wait_for_timeout(50)
    page.wait_for_timeout(200)
    assert late, "nothing was asked for"
    early = False
    frame.locator(".made-chips").get_by_label("Liked").select_option(label="No")
    page.wait_for_timeout(300)
    for route in late:
        route.continue_()
    page.wait_for_timeout(500)
    assert frame.get_by_role("listitem").count() == 1


def test_questions_come_back_later_when_somebody_knows_them(
    open_page: OpenPage,
    allowed: Application,
    browser: Browser,
) -> None:
    _, frame = show(open_page, browser, "like-kana")
    frame.get_by_role("button", name="Begin with five signs").click()
    expect(frame.get_by_text("Waiting: 5")).to_be_visible()
    frame.get_by_role("button", name="Show the answer").click()
    expect(frame.get_by_text("a", exact=True)).to_be_visible()
    frame.get_by_role("button", name="Not yet").click()
    expect(frame.get_by_text("い", exact=True)).to_be_visible()  # Another one first.
    for _ in range(5):
        frame.get_by_role("button", name="Show the answer").click()
        frame.get_by_role("button", name="I knew it").click()
    expect(frame.get_by_text("Done for today. Come back tomorrow.")).to_be_visible()


def test_a_feed_is_loaded_once_and_nothing_in_it_runs(
    open_page: OpenPage,
    allowed: Application,
    browser: Browser,
    web: FakeWeb,
) -> None:
    web.pages["github.com/lkotlarenko/Veil/releases.atom"] = Answer(body=FEED)
    page, frame = show(open_page, browser, "reader")
    frame.get_by_role("button", name="Load the news").click()
    expect(frame.get_by_text("New entries: 2")).to_be_visible()
    expect(frame.get_by_text("Second news")).to_be_visible()
    expect(frame.get_by_text("Two words")).to_be_visible()
    assert frame.locator(".made-cards script, .made-cards b").count() == 0
    frame.get_by_role("button", name="Load the news").click()
    expect(frame.get_by_text("There is nothing new.")).to_be_visible()
    assert frame.get_by_role("list", name="News").get_by_role("listitem").count() == 2
    look(page, "creator-reader")


def test_medicines_count_down_and_a_month_shows_them(
    open_page: OpenPage,
    allowed: Application,
    browser: Browser,
) -> None:
    page, frame = show(open_page, browser, "like-meds")
    frame.get_by_role("button", name="Medicines", exact=True).click()
    frame.get_by_label("Name").fill("Vitamin")
    frame.get_by_role("spinbutton", name="How many are left").fill("10")
    frame.get_by_role("button", name="Save").click()
    expect(frame.get_by_text("10 days")).to_be_visible()
    frame.get_by_role("button", name="Today", exact=True).click()
    frame.get_by_role("button", name="Taken: Vitamin").click()
    expect(frame.get_by_text("9 days")).to_be_visible()
    frame.get_by_role("button", name="History").click()
    expect(frame.get_by_role("list", name="Taken").get_by_text("Vitamin")).to_be_visible()
    frame.get_by_role("button", name="Earlier").click()
    expect(frame.locator(".made-day[aria-pressed=true]")).to_have_count(0)
    look(page, "creator-month")


def test_a_rule_and_a_formula_are_set_in_the_builder(
    open_page: OpenPage,
    allowed: Application,
    browser: Browser,
) -> None:
    page = open_page(f"{seed(browser, start='list', name='Shelf')}/pages")
    page.get_by_role("button", name="List Things").click()
    page.get_by_label("Depends on").select_option(label="How many entries “Things” has")
    expect(frame_of(page).get_by_label("Search")).to_be_hidden()
    look(page, "creator-rule")
    page.get_by_role("link", name="Data", exact=True).click()
    page.get_by_role("button", name="Add a field").click()
    page.get_by_role("dialog").get_by_label("Name of the field").fill("Length")
    page.get_by_role("dialog").get_by_role("button", name="Add").click()
    page.get_by_role("combobox", name="Kind").last.select_option(label="Worked out")
    page.get_by_label("Formula").fill("letters(title)")
    frame = frame_of(page)
    frame.get_by_label("Title").fill("Tea")
    frame.get_by_role("button", name="Save").click()
    expect(frame.get_by_role("list", name="Things")).to_be_visible()
    look(page, "creator-formula")


def test_pictures_become_a_wall_and_open_large(
    open_page: OpenPage,
    allowed: Application,
    browser: Browser,
) -> None:
    page, frame = show(open_page, browser, "media")
    frame.get_by_role("button", name="Add pictures and videos").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("button", name="From Gallery").click()
    picker = page.get_by_role("dialog").last
    picker.get_by_role("button", name="picture 001.png").click()
    picker.get_by_role("button", name="Use 1 file").click()
    page.get_by_role("button", name=re.compile("^Hand to")).click()
    expect(frame.locator(".made-tile canvas")).to_be_visible()
    look(page, "creator-wall")
    frame.get_by_role("button", name="picture 001.png", exact=True).click()
    expect(page.get_by_role("dialog").locator("img").first).to_be_visible()
    page.keyboard.press("Escape")
    frame.get_by_role("button", name="Delete: picture 001.png").click()
    frame.get_by_role("dialog").get_by_role("button", name="Delete").click()
    expect(frame.get_by_text("No pictures yet.")).to_be_visible()


def test_a_talk_remembers_what_was_said(
    open_page: OpenPage,
    allowed: Application,
    browser: Browser,
) -> None:
    with open_mouth() as mouth:
        mouth.connect(allowed, "My program")
        answers = iter(["Water boils at 100 degrees.", "On a mountain it is less."])
        mouth.answers = lambda question: says(next(answers))
        page, frame = show(open_page, browser, "talk")
        frame.get_by_label("Your message").fill("When does water boil?")
        frame.get_by_role("button", name="Send").click()
        page.get_by_role("dialog").get_by_role("button", name="small", exact=False).first.click()
        page.wait_for_timeout(300)
        if page.get_by_role("button", name="I agree").count():
            page.get_by_role("button", name="I agree").click()
        expect(frame.get_by_text("Water boils at 100 degrees.")).to_be_visible()
        expect(frame.get_by_label("Your message")).to_have_value("")
        frame.get_by_label("Your message").fill("And on a mountain?")
        frame.get_by_role("button", name="Send").click()
        expect(frame.get_by_text("On a mountain it is less.")).to_be_visible()
        said = [turn["content"] for turn in mouth.asked[-1]["messages"]]
        assert "Answer briefly" in said[0]
        assert said[1:] == ["When does water boil?", "Water boils at 100 degrees.", "And on a mountain?"]
        look(page, "creator-talk")
