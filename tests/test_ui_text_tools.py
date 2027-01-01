# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tools of Text on their pages: the list of all tools, pins, recipes, and every tool with every kind of input."""

from __future__ import annotations

import json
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
from tests.looks import CHECK_STRUCTURE

expect = playwright.expect
DESKTOP = {"viewport": {"width": 1280, "height": 800}}
SMALL = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
# A phone with letters twice as large has half the room.
ZOOMED = {"viewport": {"width": 640, "height": 400}, "device_scale_factor": 2}
CLIPBOARD = {"permissions": ["clipboard-read", "clipboard-write"]}
API = "/api/addons/text"
TOOLS = ["hidden", "format", "lines", "recipes", "letters", "find", "pattern", "convert", "data", "markup", "address",
         "encrypt", "codes", "token", "compress", "compare", "statistics", "checksums", "schedule", "password", "ids"]  # fmt: skip


@pytest.fixture
def page(open_page: OpenPage) -> Any:
    page = open_page("#/text", **DESKTOP, **CLIPBOARD)
    expect(area(page)).to_be_visible()
    return page


def area(page: Any) -> Any:
    return page.get_by_role("textbox", name="Your text")


def open_tool(page: Any, tool: str) -> None:
    if not page.get_by_role("searchbox", name="Find a tool").is_visible():
        page.get_by_role("button", name="All tools").click()
    page.locator(f"[data-tool='{tool}']").click()
    expect(page.locator(f".tx-tabs [data-key='{tool}'][aria-pressed='true']")).to_be_visible()


def press(page: Any, name: str) -> None:
    page.get_by_role("button", name=name, exact=True).click()


# --- All tools ---


def test_tools_are_found_with_ordinary_words(page: Any) -> None:
    press(page, "All tools")
    expect(page.locator("[data-tool]")).to_have_count(len(TOOLS))
    assert set(page.locator("[data-tool]").evaluate_all("all => all.map(item => item.dataset.tool)")) == set(
        TOOLS
    )
    field = page.get_by_role("searchbox", name="Find a tool")
    for words, first in {"sha256": "checksums", "cron": "schedule", "regex": "pattern", "yaml": "data", "uuid": "ids",
                         "tracking": "address", "word count": "statistics", "aes": "encrypt", "morse": "codes", "jwt": "token", "invisible": "hidden"}.items():  # fmt: skip
        field.fill(words)
        assert page.locator("[data-tool]").first.get_attribute("data-tool") == first, words
    field.fill("nothing like this")
    expect(page.get_by_text("No tool fits.")).to_be_visible()
    field.fill("password")
    field.press("Enter")
    expect(page.get_by_role("heading", name="Passwords")).to_be_visible()


def test_pinned_tools_are_there_on_every_device(page: Any, open_page: OpenPage, browser: Browser) -> None:
    keys = "all => all.map(item => item.dataset.key)"
    tabs = page.locator(".tx-tabs button")
    usual = ["hidden", "format", "letters", "find", "compare", "convert"]
    assert tabs.evaluate_all(keys) == usual
    press(page, "All tools")
    press(page, "Pin: Data")
    expect(page.locator("[data-pin='data']")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("[data-pin='data']")).to_be_focused()
    press(page, "Pin: Letters")
    wait_for(lambda: browser.get(f"{API}/state").json["pinned"] == ["hidden", "format", "find", "compare", "convert", "data"])  # fmt: skip
    other = open_page("#/text")
    expect(other.locator(".tx-tabs [data-key='data']")).to_be_visible()
    expect(other.locator(".tx-tabs [data-key='letters']")).to_have_count(0)
    # A tool without a pin is there while it is open.
    open_tool(other, "ids")
    open_tool(other, "schedule")
    assert other.locator(".tx-tabs button").evaluate_all(keys)[-1] == "schedule"
    expect(other.locator(".tx-tabs [data-key='ids']")).to_have_count(0)


# --- Each tool ---


def test_lines_are_changed_with_their_choices(page: Any) -> None:
    area(page).fill("b\na")
    open_tool(page, "lines")
    page.locator("summary", has_text="Add a beginning or an end").click()
    page.get_by_role("textbox", name="Before every line").fill("- ")
    page.locator("details[open]").get_by_role("button", name="Add a beginning or an end").click()
    expect(area(page)).to_have_value("- b\n- a")
    press(page, "Undo")
    expect(area(page)).to_have_value("b\na")
    area(page).fill("x@example.org and y@example.org and x@example.org")
    press(page, "E-mail addresses")
    expect(area(page)).to_have_value("x@example.org\ny@example.org")


def test_a_pattern_is_tried_while_somebody_writes(page: Any) -> None:
    area(page).fill("ann@home <b>bob@work</b>\ncat")
    open_tool(page, "pattern")
    field = page.get_by_role("textbox", name="Pattern", exact=True)
    field.fill(r"(?<who>\w+)@(\w+)")
    expect(page.get_by_text("Found 2 times.")).to_be_visible()
    seen = page.get_by_role("region", name="The beginning of your text")
    assert (
        seen.locator("mark").all_inner_texts() == ["ann", "@", "home", "bob", "@", "work"]
        and "<b>" in seen.inner_text()
    )
    page.locator("summary", has_text="Every match and its groups").click()
    expect(page.locator(".tx-groups").first).to_contain_text("who")
    page.get_by_role("button", name="Line 1 bob@work").click()
    assert page.evaluate("() => { const a = document.activeElement; return a.value.slice(a.selectionStart, a.selectionEnd); }") == "bob@work"  # fmt: skip
    page.get_by_role("textbox", name="Replace with").fill("$2")
    page.locator("summary", has_text="How it would be after replacing").click()
    expect(page.get_by_role("region", name="How it would be after replacing")).to_have_text(
        "home <b>work</b>\ncat"
    )
    page.locator("summary", has_text="How the list is made").click()
    press(page, "Group 2")
    press(page, "List what was found")
    expect(area(page)).to_have_value("home\nwork")
    field.fill("(")
    expect(page.locator(".problem[role='status']")).to_be_visible()


def test_a_pattern_that_never_ends_is_stopped(page: Any) -> None:
    area(page).fill("a" * 40 + "!")
    open_tool(page, "pattern")
    page.get_by_role("textbox", name="Pattern", exact=True).fill("(a+)+$")
    expect(page.locator(".problem[role='status']")).to_contain_text("too long", timeout=6000)
    # The page works all the time, and the next pattern too.
    page.get_by_role("textbox", name="Pattern", exact=True).fill("a+")
    expect(page.get_by_text("Found 1 time.")).to_be_visible()


def test_data_is_converted_and_shown_as_a_table(page: Any) -> None:
    area(page).fill("name,age\n<b>Ann</b>,31\nBob,27")
    open_tool(page, "data")
    press(page, "Show as a table")
    table = page.get_by_role("region", name="Table")
    expect(table).to_contain_text("<b>Ann</b>")
    expect(page.get_by_text("CSV: 2 rows, 2 columns.")).to_be_visible()
    page.locator(".tx-panel .button.primary", has_text="Convert").click()
    expect(area(page)).to_have_value('- name: "<b>Ann</b>"\n  age: 31\n- name: Bob\n  age: 27\n')
    expect(table).to_have_count(0)
    area(page).fill("a: &x 1")
    press(page, "Show as a table")
    expect(page.locator(".problem[role='status']")).to_contain_text("YAML")


def test_the_preview_of_strange_html_runs_and_loads_nothing(page: Any) -> None:
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    page.evaluate("() => { window.alert = () => { window.fell = true; }; }")
    assert page.evaluate("window.fell") is None
    area(
        page
    ).fill("""<h1>Title</h1><img src="https://evil.example/x.png" onerror="alert(1)" alt="cat"><script>alert(1)</script>
<iframe src="https://evil.example"></iframe><a href="javascript:alert(1)">bad</a><style>* { display: none }</style><p>safe</p>""")
    open_tool(page, "markup")
    view = page.get_by_role("region", name="Preview")
    expect(view).to_contain_text("safe")
    assert (
        view.evaluate("item => item.querySelectorAll('img, script, iframe, style, a, [onerror]').length") == 0
    )
    press(page, "To clean HTML")
    expect(area(page)).to_have_value("<h1>Title</h1>\ncat bad<p>safe</p>\n")
    press(page, "To Markdown")
    expect(area(page)).to_have_value("# Title\n\ncat bad\n\nsafe\n")
    press(page, "To HTML")
    expect(area(page)).to_have_value("<h1>Title</h1>\n<p>cat bad</p>\n<p>safe</p>\n")
    assert not [url for url in asked if "evil" in url] and page.evaluate("window.fell") is None


def test_an_address_loses_what_tracks_people(page: Any) -> None:
    area(page).fill("https://example.org/a?q=1&utm_source=x&fbclid=2")
    open_tool(page, "address")
    press(page, "Remove 2 parts that track you")
    expect(page.get_by_role("button", name="Put it into the text")).to_be_focused()
    page.get_by_role("textbox", name="Value 1").fill("two words")
    press(page, "Put it into the text")
    expect(area(page)).to_have_value("https://example.org/a?q=two%20words")


def test_statistics_and_checksums_follow_the_text(page: Any) -> None:
    area(page).fill("hello hello world.")
    open_tool(page, "statistics")
    expect(page.get_by_role("region", name="The most frequent words")).to_contain_text("hello")
    area(page).fill("hello")
    expect(page.get_by_role("region", name="The most frequent words")).not_to_contain_text("world")
    open_tool(page, "checksums")
    expect(page.get_by_text("5d41402abc4b2a76b9719d911017c592")).to_be_visible()
    known = page.get_by_role("textbox", name="Compare with")
    known.fill("5D41402A BC4B2A76 B9719D91 1017C592")
    expect(page.get_by_text("It is the same: MD5.")).to_be_visible()
    area(page).fill("hello!")
    expect(page.get_by_text("It is not the same.")).to_be_visible()
    area(page).fill("")
    expect(page.get_by_text("d41d8cd98f00b204e9800998ecf8427e")).to_be_visible()


def test_a_schedule_is_explained(page: Any) -> None:
    area(page).fill("30 8 * * 1-5")
    open_tool(page, "schedule")
    expect(page.get_by_text("At 08:30, on Monday to Friday.")).to_be_visible()
    expect(page.locator(".tx-times li")).to_have_count(5)
    page.get_by_role("textbox", name="Schedule").fill("99 * * * *")
    expect(page.locator(".tx-says.problem")).to_be_visible()


def test_a_password_is_never_sent_or_kept(page: Any, browser: Browser) -> None:
    sent: list[str] = []
    page.on("request", lambda request: sent.append(request.url + (request.post_data or "")))
    open_tool(page, "password")
    shown = page.locator(".tx-secret")
    first = shown.inner_text()
    press(page, "Another one")
    second = shown.inner_text()
    assert len(first) == len(second) == 20 and first != second
    page.locator(".tx-panel").get_by_role("button", name="Copy", exact=True).click()
    assert page.evaluate("navigator.clipboard.readText()") == second
    press(page, "Words, easy to type")
    assert len(shown.inner_text().split("-")) == 6
    kept = page.evaluate("JSON.stringify([localStorage, sessionStorage])") + json.dumps(
        browser.get(f"{API}/state").json
    )
    assert second not in kept and not [line for line in sent if second in line]
    open_tool(page, "ids")
    assert shown.count() == 0
    open_tool(page, "password")
    assert shown.inner_text() not in {first, second, ""}


def test_ids_go_into_the_text(page: Any) -> None:
    area(page).fill("id: ")
    open_tool(page, "ids")
    page.get_by_role("spinbutton", name="How many").fill("3")
    press(page, "Generate new ones")
    press(page, "Put into the text")
    assert len(area(page).input_value().split("\n")) == 3


# --- Recipes ---


def test_a_recipe_is_made_changed_used_and_deleted(page: Any, open_page: OpenPage, browser: Browser) -> None:
    open_tool(page, "recipes")
    area(page).fill("  b\u200b \n1. a\n\n  b ")
    page.get_by_role("button", name="Make a clean list").first.click()
    expect(area(page)).to_have_value("a\nb")
    press(page, "New recipe")
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("textbox", name="Name").fill("Mine <b>")
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    expect(dialog.get_by_text("Add at least one step.")).to_be_visible()
    press(page, "Add a step")
    page.get_by_role("dialog").last.get_by_role("button", name="ALL CAPITALS").click()
    expect(dialog.get_by_role("button", name="Remove: ALL CAPITALS")).to_be_visible()
    press(page, "Add a step")
    page.get_by_role("dialog").last.get_by_role("button", name="Join all lines").click()
    page.get_by_role("textbox", name="Between the lines").fill(" + ")
    press(page, "Done")
    expect(dialog.get_by_text("Between the lines: “ + ”")).to_be_visible()
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    expect(dialog).to_have_count(0)
    page.get_by_role("button", name="Mine <b>").first.click()
    expect(area(page)).to_have_value("A + B")
    (recipe,) = browser.get(f"{API}/state").json["recipes"]
    assert recipe["steps"] == [{"do": "upper"}, {"do": "join", "with": {"between": " + ", "empty": False}}]
    press(page, "Change: Mine <b>")
    press(page, "Remove: ALL CAPITALS")
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    wait_for(lambda: len(browser.get(f"{API}/state").json["recipes"][0]["steps"]) == 1)
    press(page, "Delete: Mine <b>")
    press(page, "Delete")
    expect(page.get_by_role("button", name="New recipe")).to_be_focused()
    assert browser.get(f"{API}/state").json["recipes"] == []


def test_a_recipe_of_a_newer_veil_does_not_run(page: Any, browser: Browser) -> None:
    recipe = {"id": "n", "name": "Newer", "steps": [{"do": "trim"}, {"do": "fly"}, {"do": "constructor"}]}
    browser.post(f"{API}/prefs", {"prefs": {"recipes": [recipe], "pinned": ["hidden", "later-tool"]}})
    page.reload()
    open_tool(page, "recipes")
    expect(page.get_by_role("button", name="Newer This recipe needs a newer Veil.")).to_be_disabled()
    assert page.locator(".tx-tabs button").evaluate_all("all => all.map(item => item.dataset.key)") == ["hidden", "recipes"]  # fmt: skip


# --- Every kind of input and screen ---


@pytest.mark.parametrize("theme", ["light", "dark", "contrast-dark"])
@pytest.mark.parametrize("size", [DESKTOP, SMALL, ZOOMED], ids=["desktop", "small phone", "zoomed"])
def test_every_tool_follows_the_design(open_page: OpenPage, theme: str, size: dict[str, Any]) -> None:
    page = open_page("#/text", **size)
    page.evaluate("theme => localStorage.setItem('veil.prefs', JSON.stringify({ theme }))", theme)
    page.reload()
    area(page).fill("name,age\nAnn,31\nhttps://example.org/a?utm_source=" + "x" * 80)
    press(page, "All tools")
    assert page.evaluate(CHECK_DESIGN) == [] and page.evaluate(CHECK_STRUCTURE) == []
    for tool in TOOLS:
        open_tool(page, tool)
        page.evaluate("document.querySelectorAll('.tx-fold').forEach(item => { item.open = true; })")
        if tool == "pattern":
            page.get_by_role("textbox", name="Pattern", exact=True).fill("(a)|(b)")
            expect(page.locator(".tx-matches li").first).to_be_visible()
        if tool == "data":
            press(page, "Show as a table")
        assert page.evaluate(CHECK_DESIGN) == [] and page.evaluate(CHECK_STRUCTURE) == [], tool
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), tool


def test_every_tool_works_with_a_gamepad(open_page: OpenPage, browser: Browser) -> None:
    page = open_page("#/text")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(area(page)).to_be_visible()
    area(page).fill("b\na")
    pad = Pad(page)
    pad.walk_to("All tools")
    pad.press("A")
    pad.walk_to("Pin: Lines")
    pad.press("A")
    wait_for(lambda: "lines" in (browser.get(f"{API}/state").json["pinned"] or []))
    pad.walk_to("Number, wrap, filter")
    pad.press("A")
    expect(page.get_by_role("heading", name="Lines")).to_be_focused()
    pad.walk_to("Number the lines")
    pad.press("A")
    pad.walk_to("More: Begin with")
    pad.press("A")
    expect(page.get_by_role("spinbutton", name="Begin with")).to_have_value("2")
    page.locator("details[open] .button.primary").focus()
    pad.press("A")
    expect(area(page)).to_have_value("2. b\n3. a")
    pad.press("RB")
    expect(page.get_by_role("group", name="Tools").locator("[aria-pressed='true']")).to_be_focused()


def test_a_large_text_does_not_stop_the_page(page: Any) -> None:
    """1.2 MB in long lines. With 40,000 short ones, Chromium itself needs seconds for the field, on an empty page, too."""
    page.evaluate("text => { const a = document.querySelector('textarea'); a.value = text.repeat(2000); a.dispatchEvent(new Event('input', { bubbles: true })); }", "some words, here and 12 there " * 20 + "\n")  # fmt: skip
    for tool in ("statistics", "checksums", "markup", "address"):
        open_tool(page, tool)
    page.evaluate("window.ticks = 0; setInterval(() => { window.ticks += 1; }, 20)")
    open_tool(page, "lines")
    press(page, "Numbers")
    expect(area(page)).to_have_value("12", timeout=8000)
    assert page.evaluate("window.ticks") > 5
