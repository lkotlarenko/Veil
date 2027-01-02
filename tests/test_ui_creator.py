# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Addon Creator in a browser: putting an addon together, trying it in its frame, its code, and installing it."""

from __future__ import annotations

import json
import re
import time
from typing import Any

import pytest

from tests.browser import FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.community import allow
from tests.helpers import Browser, wait_for
from tests.test_ui_community import frame_of, look
from tests.test_ui_folio import PHONE
from veil.app import Application

expect = playwright.expect


def begin(page: Any, start: str = "A list of things", name: str = "My things") -> None:
    page.get_by_role("button", name=start).click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Name of your addon").fill(name)
    dialog.get_by_label("Your name").fill("Ada")
    dialog.get_by_role("button", name="Begin").click()
    expect(page.get_by_role("heading", name=name, level=1)).to_be_visible()


@pytest.fixture
def allowed(filled: Application) -> Application:
    allow(filled)
    return filled


def test_an_addon_is_put_together_and_used(open_page: OpenPage, allowed: Application) -> None:
    page = open_page("#/creator")
    look(page, "creator-start")
    begin(page)
    frame = frame_of(page)
    expect(frame.get_by_role("heading", name="Add something")).to_be_visible()
    look(page, "creator-pages")
    frame.get_by_label("Title").fill("Buy tea")
    frame.get_by_role("button", name="Save").click()
    expect(frame.get_by_role("listitem").get_by_text("Buy tea")).to_be_visible()
    # A new heading shows in the preview, and what was saved there is still there.
    page.get_by_role("button", name="Add a part", exact=True).click()
    page.get_by_role("dialog").get_by_role("button", name="Heading").click()
    page.get_by_label("Text", exact=True).fill("Everything I need")
    expect(frame_of(page).get_by_role("heading", name="Everything I need")).to_be_visible()
    expect(frame_of(page).get_by_role("listitem").get_by_text("Buy tea")).to_be_visible()
    look(page, "creator-part")
    page.get_by_role("button", name="Undo").click()
    for name in ("Data", "About", "Languages", "Code", "Check and share"):
        page.get_by_role("link", name=name, exact=True).click()
        page.wait_for_timeout(700)
        look(page, f"creator-{name.split()[0].lower()}")


@pytest.mark.parametrize("width", [320, 390])
def test_the_creator_on_a_phone(open_page: OpenPage, allowed: Application, width: int) -> None:
    page = open_page("#/creator", **{**PHONE, "viewport": {"width": width, "height": 800}})
    look(page, f"creator-phone-{width}")
    begin(page, "A diary with numbers", "Sleep")
    page.get_by_role("button", name="Chart").first.click()
    look(page, f"creator-phone-{width}-part")
    for name in ("Data", "About", "Languages", "Code", "Check and share", "Preview"):
        page.get_by_role("link", name=name, exact=True).click()
        page.wait_for_timeout(700)
        look(page, f"creator-phone-{width}-{name.split()[0].lower()}")


# --- What an addon from the builder can do ---

ALL = {
    "version": 1,
    "tables": [{"id": "costs", "label": "Costs", "fields": [
        {"id": "what", "label": "What", "kind": "text", "needed": True}, {"id": "price", "label": "Price", "kind": "number", "unit": "coins"},
        {"id": "day", "label": "Day", "kind": "date"}, {"id": "kind", "label": "Kind", "kind": "choice", "choices": ["Food", "Travel"]}, {"id": "paid", "label": "Paid", "kind": "switch"},
    ]}],
    "pages": [
        {"id": "home", "title": "Money", "parts": [
            {"kind": "heading", "text": "Hello {who}"}, {"kind": "text", "text": "You wrote **{who}**."}, {"kind": "line"},
            {"kind": "row", "parts": [{"kind": "input", "name": "who", "label": "Who", "input": "text", "value": "Ada"}, {"kind": "input", "name": "much", "label": "How much", "input": "slider", "min": 0, "max": 10, "value": "3"}]},
            {"kind": "button", "label": "Write down", "look": "primary", "actions": [{"do": "add", "table": "costs", "entry": {"what": "Gift for {who}", "price": "{much} * 2", "day": "2026-05-04", "kind": "Food"}}, {"do": "say", "text": "Written for {who}"}]},
            {"kind": "button", "label": "Delete all", "actions": [{"do": "empty", "table": "costs"}]},
            {"kind": "button", "label": "More", "actions": [{"do": "dialog", "page": "more"}]},
            {"kind": "button", "label": "Go on", "actions": [{"do": "go", "page": "more"}]},
            {"kind": "button", "label": "Own", "actions": [{"do": "own", "run": "twice"}]},
            {"kind": "number", "label": "Together", "table": "costs", "of": "sum", "field": "price", "unit": "coins"},
            {"kind": "table", "table": "costs", "search": True, "buttons": [{"label": "Paid now", "icon": "check", "actions": [{"do": "update", "table": "costs", "entry": {"paid": "1"}}]}]},
            {"kind": "chart", "label": "By kind", "table": "costs", "by": "kind", "of": "sum", "field": "price"},
            {"kind": "chart", "label": "By day", "table": "costs", "by": "day", "of": "sum", "field": "price", "look": "line"},
            {"kind": "fold", "title": "Notes", "parts": [{"kind": "form", "table": "costs", "label": "Keep"}]},
            {"kind": "files", "label": "Add receipts"},
        ]},
        {"id": "more", "title": "More about it", "parts": [{"kind": "text", "text": "The second page"}, {"kind": "button", "label": "Close it", "actions": [{"do": "close"}]}]},
    ],
}  # fmt: skip


def seed(
    browser: Browser,
    design: dict[str, Any] | None = None,
    start: str = "list",
    name: str = "Money",
    **facts: Any,
) -> str:
    """Make a project like a click on the start page does. Return its address."""
    made = browser.post("/api/addons/creator/new", {"start": start, "name": name, "author": "Ada"}).json
    project = made["project"]
    if design:
        answer = browser.post(
            "/api/addons/creator/design",
            {"id": project["id"], "revision": project["revision"], "design": design},
        )
        assert answer.status == 200, answer.json
    if facts:
        answer = browser.post(
            "/api/addons/creator/about",
            {"id": project["id"], "revision": project["revision"], "facts": facts},
        )
        assert answer.status == 200, answer.json
    return f"#/creator/p/{project['id']}"


def test_every_part_and_most_actions_work_in_the_frame(
    open_page: OpenPage, allowed: Application, browser: Browser
) -> None:
    place = seed(browser, ALL)
    page = open_page(f"{place}/code", expect="409")
    page.get_by_role("combobox", name="File").select_option("ui/index.js")
    code = page.get_by_role("textbox", name="The content of ui/index.js")
    code.fill(
        "import { build } from './builder.js';\nimport design from './design.js';\nconst own = { twice: ({ values, set }) => set('who', values.who + values.who) };\nexport default host => build(host, design, own);\n"
    )
    expect(page.get_by_text("Nothing is wrong.")).to_be_visible()
    page.get_by_role("link", name="Pages", exact=True).click()
    agree(page)
    frame = frame_of(page)
    expect(frame.get_by_role("heading", name="Hello Ada")).to_be_visible()
    frame.get_by_label("Who").fill("Bo")
    frame.get_by_role("button", name="Write down").click()
    expect(frame.get_by_text("Written for Bo")).to_be_visible()
    expect(frame.get_by_role("cell", name="Gift for Bo", exact=True)).to_be_visible()
    expect(frame.get_by_role("cell", name="6 coins", exact=True)).to_be_visible()
    expect(frame.get_by_text("You wrote Bo.")).to_be_visible()
    frame.get_by_role("button", name="Own", exact=True).click()
    expect(frame.get_by_label("Who")).to_have_value("BoBo")
    frame.get_by_role("button", name="Write down").click()
    expect(frame.locator(".made-value")).to_have_text("12 coins")
    frame.get_by_role("button", name="Paid now: Gift for BoBo", exact=True).click()
    expect(
        frame.get_by_role("row").filter(has_text="Gift for BoBo").get_by_role("cell", name="Yes", exact=True)
    ).to_be_visible()
    frame.get_by_label("Search").fill("bobo")
    expect(frame.get_by_role("cell", name="Gift for Bo", exact=True)).to_have_count(0)
    frame.get_by_text("Notes", exact=True).click()
    frame.get_by_role("button", name="Keep").click()
    expect(frame.get_by_text("“What” is still empty.")).to_be_visible()
    frame.get_by_label("What", exact=True).fill("Train")
    frame.get_by_label("What", exact=True).press("Enter")
    expect(frame.get_by_label("What", exact=True)).to_have_value("")
    look(page, "creator-all")
    frame.get_by_role("button", name="More", exact=True).click()
    frame.get_by_role("dialog").get_by_role("button", name="Close it").click()
    expect(frame.get_by_role("dialog")).to_have_count(0)
    frame.get_by_role("button", name="Delete all").click()
    frame.get_by_role("dialog").get_by_role("button", name="Delete").click()
    expect(frame.get_by_text("Nothing here yet.").first).to_be_visible()
    frame.get_by_role("button", name="Go on").click()
    expect(frame.get_by_role("heading", name="More about it", level=1)).to_be_visible()


def agree(page: Any) -> None:
    page.get_by_role("button", name="Look at it").click()
    look(page, "creator-agree")
    page.get_by_role("dialog").get_by_role("button", name="Try it").click()


def outline(page: Any) -> list[str]:
    return [
        text.split("\n")[0]
        for text in page.get_by_role("list", name="Parts of this page")
        .get_by_role("listitem")
        .all_inner_texts()
    ]


def test_parts_move_with_the_mouse_the_keyboard_and_buttons(
    open_page: OpenPage, allowed: Application, browser: Browser
) -> None:
    page = open_page(f"{seed(browser)}/pages")
    expect(page.get_by_role("button", name="Down: Card")).to_be_visible()
    assert outline(page) == ["Card", "Form", "List"]
    page.get_by_role("button", name="Down: Card").click()
    expect(page.get_by_role("listitem").first).to_contain_text("List")
    assert outline(page) == ["List", "Card", "Form"]
    page.keyboard.press("Control+z")
    expect(page.get_by_role("listitem").first).to_contain_text("Card")
    items = page.get_by_role("list", name="Parts of this page").get_by_role("listitem")
    items.nth(2).drag_to(items.nth(0), target_position={"x": 20, "y": 4})
    expect(items.nth(0)).to_contain_text("List")
    page.get_by_role("button", name="Undo").click()
    expect(items.nth(0)).to_contain_text("Card")
    # Out of the card, and into it again.
    page.get_by_role("button", name="Up: Form").click()
    expect(items.nth(0)).to_contain_text("Form")


def test_the_builder_and_the_code_are_the_same_project(
    open_page: OpenPage, allowed: Application, browser: Browser
) -> None:
    page = open_page(f"{seed(browser)}/code/ui/design.js")
    code = page.get_by_role("textbox", name="The content of ui/design.js")
    text = code.input_value()
    code.fill(text.replace('"Add something"', '"Add a book"'))
    expect(frame_of(page).get_by_role("heading", name="Add a book")).to_be_visible()
    page.get_by_role("link", name="Pages", exact=True).click()
    expect(page.get_by_text("Add a book")).to_be_visible()
    page.get_by_role("link", name="Code", exact=True).click()
    code = page.get_by_role("textbox", name="The content of ui/design.js")
    code.fill("export default make();")
    expect(page.get_by_text("The design cannot be read at line 1.").first).to_be_visible()
    look(page, "creator-code-wrong")
    page.get_by_role("link", name="Pages", exact=True).click()
    expect(page.get_by_text("The design cannot be read at line 1.").first).to_be_visible()
    look(page, "creator-pages-code")


def test_an_addon_is_installed_with_one_click(
    open_page: OpenPage, allowed: Application, browser: Browser
) -> None:
    page = open_page(f"{seed(browser, name='Shelf')}/share")
    page.get_by_role("button", name="Install into my Veil").click()
    look(page, "creator-install")
    page.get_by_role("dialog").get_by_role("button", name="Install").click()
    page.get_by_role("dialog").get_by_role("link", name="Open").click()
    expect(frame_of(page).get_by_role("heading", name="Shelf", level=1)).to_be_visible()
    assert allowed.addons.stands["x-shelf"]


def test_an_addon_is_saved_as_a_file_and_gets_its_entry(
    open_page: OpenPage, allowed: Application, browser: Browser
) -> None:
    page = open_page(f"{seed(browser, name='Shelf', homepage='https://github.com/ada/shelf')}/share")
    with page.expect_download() as made:
        page.get_by_role("button", name="Save as a file").click()
    assert made.value.suggested_filename == "shelf-1.0.0.veiladdon"
    page.get_by_text("Give it to everybody").click()
    page.get_by_label("Public address of this file").fill(
        "https://github.com/ada/shelf/raw/main/shelf-1.0.0.veiladdon"
    )
    page.get_by_role("button", name="Make the file for the list").click()
    expect(page.get_by_text("website", exact=False).first).to_be_visible()
    look(page, "creator-share")


def test_the_preview_changes_its_colours_and_its_size(
    open_page: OpenPage, allowed: Application, browser: Browser
) -> None:
    page = open_page(f"{seed(browser)}/pages")
    body = frame_of(page).locator("html")
    expect(body).to_have_attribute("data-theme", "light")
    page.get_by_role("button", name="Dark", exact=True).click()
    expect(body).to_have_attribute("data-theme", "dark")
    narrow = page.locator("iframe").bounding_box()["width"]
    page.get_by_role("button", name="Computer", exact=True).click()
    expect(frame_of(page).get_by_role("heading", name="Add something")).to_be_visible()
    assert page.locator("iframe").bounding_box()["width"] > narrow + 200
    page.get_by_role("button", name="Gamepad", exact=True).click()
    expect(body).to_have_attribute("data-input", "gamepad")
    look(page, "creator-dark")


def test_questions_never_meet_a_draft_that_is_being_exchanged(
    open_page: OpenPage, allowed: Application, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The page of a draft may ask at any moment, also right when the next one starts or when somebody leaves."""
    from veil.core.registry import AddonRegistry

    end = AddonRegistry.end_draft

    def slowly(self: AddonRegistry, addon_id: str) -> None:
        end(self, addon_id)
        time.sleep(0.15)

    monkeypatch.setattr(AddonRegistry, "end_draft", slowly)
    place = seed(browser)
    page = open_page(f"{place}/code")  # It fails if the browser notes any refused question.
    page.get_by_role("combobox", name="File").select_option("ui/index.js")
    code = page.get_by_role("textbox", name="The content of ui/index.js")
    code.fill(
        "export default host => { const p = host.h('p', {}, 'Busy'); host.root.append(p);"
        " setInterval(() => { void host.db.all('SELECT 1 AS one').then(() => { p.textContent = 'Asked'; }, () => {}); }, 20); return { show: () => {} }; };\n"
    )
    expect(page.get_by_text("Nothing is wrong.")).to_be_visible()
    page.get_by_role("link", name="Pages", exact=True).click()
    frame = frame_of(page)
    for _ in range(4):
        expect(frame.get_by_text("Asked")).to_be_visible()
        page.get_by_role("button", name="Start again").click()
    expect(frame.get_by_text("Asked")).to_be_visible()
    page.evaluate("location.hash = '#/creator'; 0")  # The list of projects. Nobody needs the draft there.
    expect(page.get_by_role("heading", name="Addon Creator", level=1)).to_be_visible()
    wait_for(lambda: not allowed.addons.drafts)


def test_the_creator_works_with_a_gamepad(
    open_page: OpenPage, allowed: Application, browser: Browser
) -> None:
    place = seed(browser)
    page = open_page("#/creator")
    page.context.add_init_script(FAKE_PAD)
    page.goto(page.url.split("#")[0] + f"{place}/pages")
    page.reload()
    expect(frame_of(page).get_by_role("heading", name="Add something")).to_be_visible()
    pad = Pad(page)
    page.get_by_role("button", name="List Things").focus()
    pad.press("A")
    expect(page.get_by_role("button", name="Remove")).to_be_visible()


def test_without_the_switch_the_creator_says_what_to_do(
    open_page: OpenPage, filled: Application, browser: Browser
) -> None:
    page = open_page(f"{seed(browser)}/pages")
    expect(page.get_by_text("The preview needs one switch")).to_be_visible()
    look(page, "creator-not-allowed")
    page.get_by_role("button", name="Open the settings").click()
    expect(page).to_have_url(re.compile("#/settings/addons"))


def test_the_creator_is_found_in_the_settings_and_shown_in_the_bar(
    open_page: OpenPage, filled: Application
) -> None:
    page = open_page("#/settings/advanced")
    bar = page.get_by_role("navigation").first
    expect(bar.get_by_role("link", name="Creator")).to_have_count(0)
    page.get_by_role("switch", name="Show in the navigation bar").click()
    expect(bar.get_by_role("link", name="Creator")).to_be_visible()
    look(page, "creator-settings")


def test_a_button_tells_the_person_something(
    open_page: OpenPage, allowed: Application, browser: Browser
) -> None:
    design = {"version": 1, "tables": [], "pages": [{"id": "home", "title": "Kitchen", "parts": [
        {"kind": "button", "label": "Tell me", "actions": [{"do": "notify", "title": "Tea is ready", "text": "Have a break."}, {"do": "say", "text": "Told"}]},
    ]}]}  # fmt: skip
    page = open_page(f"{seed(browser, design, name='Kitchen')}/preview", expect="409")
    page.get_by_role("button", name="Look at it").click()
    page.get_by_role("dialog").get_by_role("button", name="Try it").click()
    frame = frame_of(page)
    frame.get_by_role("button", name="Tell me").click()
    expect(frame.get_by_text("Told")).to_be_visible()  # Also while nobody wants to hear from Veil.
    assert browser.get("/api/notifications").json["notes"] == []
    allowed.notifications.change({"on": True, "host": False})
    allowed.notifications.choose("x--try", "", True)
    allowed.notifications.choose("x--try", "news", True)
    frame.get_by_role("button", name="Tell me").click()
    page.wait_for_function("async () => (await (await fetch('/api/notifications')).json()).notes.length")
    notes = json.dumps(browser.get("/api/notifications").json)
    assert "Tea is ready" in notes and "Have a break." in notes
