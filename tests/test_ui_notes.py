# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Notes in a real browser, on two devices at once."""

from __future__ import annotations

from typing import Any

import pytest

from tests.browser import (  # type: ignore[attr-defined]
    CHECK_DESIGN,
    FAKE_PAD,
    OpenPage,
    Pad,
    playwright,
)
from tests.helpers import Browser

expect = playwright.expect
DESKTOP = {"viewport": {"width": 1280, "height": 800}}
PHONE = {"viewport": {"width": 360, "height": 740}, "has_touch": True, "is_mobile": True}


def make(browser: Browser, **note: Any) -> int:
    return int(browser.post("/api/addons/notes/save", note).json["note"]["id"])


def body(browser: Browser, note_id: int) -> str:
    return str(browser.get(f"/api/addons/notes/note?id={note_id}").json["note"]["body"])


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_a_text_appears_at_once_on_the_other_device(open_page: OpenPage, theme: str) -> None:
    computer = open_page(
        "#/notes", color_scheme=theme, permissions=["clipboard-read", "clipboard-write"], **DESKTOP
    )
    phone = open_page(
        "#/notes", color_scheme=theme, permissions=["clipboard-read", "clipboard-write"], **PHONE
    )
    expect(phone.get_by_text("Share a text, a picture or a sound here.")).to_be_visible()
    assert computer.evaluate(CHECK_DESIGN) == phone.evaluate(CHECK_DESIGN) == []
    field = computer.get_by_role("textbox", name="A text, a link or some code")
    field.fill("Read https://example.org/page, please")
    computer.get_by_role("button", name="Share", exact=True).click()
    expect(field).to_have_value("")
    link = phone.get_by_role("link", name="https://example.org/page")
    expect(link).to_be_visible()
    assert (link.get_attribute("href"), link.get_attribute("rel")) == (
        "https://example.org/page",
        "noopener noreferrer",
    )
    phone.get_by_role("button", name="Copy: Read https").click()
    assert phone.evaluate("() => navigator.clipboard.readText()") == "Read https://example.org/page, please"
    assert phone.evaluate(CHECK_DESIGN) == []
    computer.evaluate("() => navigator.clipboard.writeText('function a() {\\n  return 1;\\n}\\n')")
    computer.get_by_role("button", name="Paste and share").click()
    expect(phone.locator(".notes-text.code")).to_have_text("function a() {\n  return 1;\n}")
    phone.get_by_role("button", name="Pin: Read").click()
    expect(computer.locator(".notes-clip").first).to_contain_text("Read https")
    computer.get_by_role("button", name="Delete: function").click()
    expect(phone.locator(".notes-clip")).to_have_count(1)


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_a_note_is_written_ticked_off_and_deleted(
    open_page: OpenPage, browser: Browser, size: dict[str, Any], theme: str
) -> None:
    page = open_page("#/notes", color_scheme=theme, **size)

    def check(place: str) -> None:
        assert page.evaluate(CHECK_DESIGN) == [], place

    page.get_by_role("button", name="New note").click()
    expect(page.get_by_label("Title")).to_be_focused()
    check("empty")
    page.get_by_label("Title").fill("Trip")
    text = page.get_by_role("textbox", name="Text")
    text.click()
    page.get_by_role("button", name="List to tick off").click()
    page.keyboard.type("Tent")
    page.keyboard.press("Enter")
    page.keyboard.type("Lamp")
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    page.keyboard.type("**bold** <img src=x onerror=alert(1)>\n```\ncode here\n```")
    expect(text).to_have_value(
        "- [ ] Tent\n- [ ] Lamp\n**bold** <img src=x onerror=alert(1)>\n```\ncode here\n```"
    )
    check("writing")
    page.get_by_role("button", name="Done").click()
    expect(page.get_by_text("Saved", exact=True)).to_be_visible()
    expect(page.locator(".notes-page")).to_contain_text("bold <img src=x onerror=alert(1)>")
    page.get_by_role("checkbox", name="Lamp").click()
    expect(page.get_by_role("checkbox", name="Lamp")).to_be_focused()
    check("reading")
    note = int(page.evaluate("() => location.hash.split('/').at(-1)"))
    page.wait_for_function(
        "() => document.querySelector('.notes [role=status].small').textContent === 'Saved'"
    )
    assert body(browser, note).startswith("- [ ] Tent\n- [x] Lamp\n")
    page.get_by_role("button", name="All notes").click()
    expect(page.get_by_role("link", name="Trip")).to_be_visible()
    check("list")
    page.get_by_role("link", name="Trip").click()
    page.get_by_role("button", name="Delete", exact=True).click()
    page.get_by_role("dialog").get_by_role("button", name="Delete").click()
    expect(page.get_by_text("No notes yet.")).to_be_visible()


def test_two_devices_write_the_same_note(open_page: OpenPage, browser: Browser) -> None:
    note = make(browser, title="Both", body="start")
    one, two = (open_page(f"#/notes/note/{note}", expect="Failed to load resource") for _ in range(2))
    expect(two.locator(".notes-page")).to_have_text("start")
    one.get_by_role("button", name="Edit").click()
    one.get_by_role("textbox", name="Text").fill("from one")
    expect(two.locator(".notes-page")).to_have_text("from one")  # It appears while somebody reads.
    two.get_by_role("button", name="Edit").click()
    two.context.set_offline(True)
    two.get_by_role("textbox", name="Text").fill("from two")
    expect(two.get_by_text("Not saved:")).to_be_visible()
    one.get_by_role("textbox", name="Text").fill("from one again")
    one.wait_for_function(
        "() => document.querySelector('.notes [role=status].small').textContent === 'Saved'"
    )
    two.context.set_offline(False)
    two.get_by_role("dialog").get_by_role("button", name="Keep both").click(timeout=15_000)
    expect(two.get_by_label("Title")).to_have_value("Both (copy)")
    expect(two.get_by_text("Saved", exact=True)).to_be_visible()
    assert body(browser, note) == "from one again"
    assert sorted(item["title"] for item in browser.get("/api/addons/notes/list").json["notes"]) == [
        "Both",
        "Both (copy)",
    ]


def test_notes_are_filtered_saved_as_files_and_sent_to_text(open_page: OpenPage, browser: Browser) -> None:
    make(browser, title="Recipe", body="Flour\u200b and **sugar**", folder="Kitchen", tags=["cake"])
    make(browser, title="Work", body="Mails")
    page = open_page("#/notes")
    page.get_by_role("button", name="Folder: all").click()
    page.get_by_role("dialog").get_by_role("button", name="Kitchen").click()
    expect(page.locator(".notes-link")).to_have_count(1)
    page.get_by_role("button", name="Folder: Kitchen").click()
    page.get_by_role("dialog").get_by_role("button", name="All").click()
    page.get_by_role("searchbox").fill("mails")
    expect(page.locator(".notes-link")).to_have_count(1)
    page.get_by_role("searchbox").fill("sugar")
    page.get_by_role("link", name="Recipe").click()
    page.get_by_role("button", name="Save as a file").click()
    with page.expect_download() as waiting:
        page.get_by_role("dialog").get_by_role("button", name="Plain text").click()
    assert waiting.value.suggested_filename == "Recipe.txt"
    assert waiting.value.path().read_text(encoding="utf-8") == "Recipe\n\nFlour\u200b and sugar"
    page.get_by_role("button", name="Use in another tool").click()
    page.get_by_role("dialog").get_by_role("button", name="Open as text").click()
    expect(page.get_by_role("heading", name="Text", exact=True)).to_be_visible()
    expect(page.get_by_text("Opened “Recipe.md”.")).to_be_visible()


def test_notes_can_be_used_with_a_gamepad_alone(open_page: OpenPage, browser: Browser) -> None:
    make(browser, title="List", body="- [ ] Milk\n- [ ] Bread")
    page = open_page("#/notes")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.get_by_role("link", name="List")).to_be_visible()
    pad = Pad(page)
    page.get_by_role("textbox", name="A text, a link or some code").focus()
    pad.press("A")
    pad.type("hi there")
    pad.press("START")
    pad.walk_to("Share")
    pad.press("A")
    expect(page.locator(".notes-clip")).to_have_count(1)
    page.get_by_role("link", name="List").focus()
    pad.press("A")
    expect(page.get_by_role("checkbox", name="Bread")).to_be_visible()
    pad.walk_to("Bread")
    pad.press("A")
    expect(page.get_by_role("checkbox", name="Bread")).to_be_checked()
    expect(page.get_by_text("Saved", exact=True)).to_be_visible()
    pad.press("B")
    expect(page.get_by_role("heading", name="Your notes")).to_be_visible()
