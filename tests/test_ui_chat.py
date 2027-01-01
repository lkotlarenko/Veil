# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Chat in a real browser, with a small program that answers like a model."""

from __future__ import annotations

import os
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.files import picture
from tests.looks import CHECK_STRUCTURE
from tests.speaking import Mouth, open_mouth, says, uses
from veil.app import Application

expect = playwright.expect
SHOTS = os.environ.get("SHOTS")


@pytest.fixture
def mouth(veil: Application) -> Iterator[Mouth]:
    with open_mouth() as found:
        found.connect(veil)
        yield found


def check(page: Any, name: str = "") -> None:
    if SHOTS and name:
        page.screenshot(path=str(Path(SHOTS) / f"{name}.png"))
    found = [*page.evaluate(CHECK_DESIGN), *page.evaluate(CHECK_STRUCTURE)]
    assert not found, "\n".join(map(str, found))


def ask(page: Any, text: str) -> None:
    page.get_by_role("textbox", name="Your question").fill(text)
    page.get_by_role("button", name="Send", exact=True).click()


@pytest.mark.parametrize("phone", [False, True], ids=["wide", "phone"])
def test_a_question_gets_an_answer_while_it_is_written(
    open_page: OpenPage, mouth: Mouth, phone: bool
) -> None:
    wait = threading.Event()
    mouth.answers = lambda question: says("Three things:\n\n", "- one\n- two\n\n```python\nprint(", wait, "'hi')\n```\n", "| A | B |\n|---|---|\n| 1 | 2 |\n", thought="Hm, let me see.")  # fmt: skip
    name = "phone" if phone else "wide"
    page = open_page("#/chat", viewport={"width": 390, "height": 844} if phone else {"width": 1280, "height": 900})  # fmt: skip
    expect(page.get_by_role("button", name="Model: small")).to_be_visible()
    check(page, f"{name}-new")
    ask(page, "What are the three most important things in <b>life</b>?")
    expect(page.get_by_text("two", exact=True)).to_be_visible()
    expect(page.get_by_role("status").filter(has_text="Writing…")).to_be_visible()
    expect(page.get_by_role("button", name="Stop", exact=True)).to_be_visible()
    check(page, f"{name}-writing")
    wait.set()
    expect(page.get_by_role("table")).to_be_visible()
    expect(page.locator(".chat-message.mine")).to_contain_text("in <b>life</b>?")
    expect(page.get_by_role("button", name="Send", exact=True)).to_be_visible()
    page.get_by_text("What the model thought").click()
    expect(page.get_by_text("Hm, let me see.")).to_be_visible()
    check(page, f"{name}-done")
    assert phone or page.evaluate(
        "document.documentElement.scrollHeight <= innerHeight"
    )  # A short chat does not scroll.
    assert "#/chat/chat/1" in page.url
    page.reload()
    expect(page.get_by_role("table")).to_be_visible()


def test_changed_questions_and_new_answers_are_branches(open_page: OpenPage, mouth: Mouth) -> None:
    mouth.answers = lambda question: says(f"Answer {len(mouth.asked)}")
    page = open_page("#/chat/new")
    ask(page, "First")
    expect(page.get_by_text("Answer 1")).to_be_visible()
    page.get_by_role("button", name="Answer again").click()
    expect(page.get_by_text("Answer 2")).to_be_visible()
    expect(page.get_by_text("2 of 2")).to_be_visible()
    page.get_by_role("button", name="The one before").click()
    expect(page.get_by_text("Answer 1")).to_be_visible()
    page.get_by_role("button", name="Change the question").click()
    field = page.get_by_role("textbox", name="Change the question")
    expect(field).to_be_focused()
    field.fill("Second")
    check(page, "edit")
    page.get_by_role("button", name="Ask again").click()
    expect(page.get_by_text("Answer 3")).to_be_visible()
    assert [turn["content"] for turn in mouth.asked[-1]["messages"]] == ["Second"]
    page.get_by_role("button", name="The one before").click()
    expect(page.locator(".chat-message.mine")).to_contain_text("First")


def test_an_answer_can_be_stopped(open_page: OpenPage, mouth: Mouth) -> None:
    wait = threading.Event()
    mouth.answers = lambda question: says("It begins", wait, " and goes on", *["."] * 2000)
    page = open_page("#/chat/new")
    ask(page, "Tell me a story")
    expect(page.get_by_text("It begins")).to_be_visible()
    page.get_by_role("button", name="Stop", exact=True).click()
    expect(page.get_by_text("Stopped.")).to_be_visible()
    wait.set()
    expect(page.get_by_text("It begins")).to_be_visible()
    check(page, "stopped")


def test_files_are_read_and_sent(open_page: OpenPage, mouth: Mouth) -> None:
    page = open_page("#/chat/new")
    page.get_by_role("button", name="Attach files").click()
    page.locator("input[type=file]").set_input_files([
        {"name": "sea.png", "mimeType": "image/png", "buffer": picture(3)},
        {"name": "hello.py", "mimeType": "text/x-python", "buffer": b"print('```')"},
    ])  # fmt: skip
    check(page, "attach")
    page.get_by_role("button", name="Attach", exact=True).click()
    expect(page.locator(".chat-form .chat-file")).to_have_count(2)
    expect(page.get_by_role("button", name="Remove hello.py")).to_be_visible()
    check(page, "attached")
    ask(page, "What is this?")
    expect(page.get_by_text("Hello there.")).to_be_visible()
    check(page, "answered")
    shown, words = mouth.asked[0]["messages"][0]["content"]
    assert shown["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert words["text"] == "File “hello.py”:\n````\nprint('```')\n````\n\nWhat is this?"


def test_nothing_goes_to_a_cloud_before_somebody_agrees(open_page: OpenPage, mouth: Mouth, veil: Application, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    found = veil.services.speakers()
    monkeypatch.setattr(veil.services, "speakers", lambda: [{**one, "where": "cloud"} for one in found])
    page = open_page("#/chat/new", expect="409")
    ask(page, "My secret")
    expect(page.get_by_role("dialog")).to_contain_text("leaves your home")
    check(page, "agree")
    page.get_by_role("button", name="Do not send").click()
    expect(page.get_by_role("textbox", name="Your question")).to_have_value("My secret")
    assert mouth.asked == []
    page.get_by_role("button", name="Send", exact=True).click()
    page.get_by_role("button", name="I agree").click()
    expect(page.get_by_text("Hello there.")).to_be_visible()
    assert len(mouth.asked) == 1


def test_how_the_model_answers(open_page: OpenPage, mouth: Mouth) -> None:
    page = open_page("#/chat/new")
    page.get_by_role("button", name="Settings of this chat").click()
    page.get_by_role("button", name="Use ready instructions").click()
    page.get_by_role("button", name="Translator").click()
    page.get_by_text("Advanced settings").click()
    page.get_by_role("spinbutton", name="Temperature").fill("0.3")
    check(page, "options")
    page.get_by_role("button", name="Save these instructions").click()
    page.get_by_role("textbox", name="Name").fill("Mine")
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_role("button", name="Delete saved instructions")).to_be_visible()
    ask(page, "Guten Tag")
    expect(page.get_by_text("Hello there.")).to_be_visible()
    question = mouth.asked[0]
    assert question["temperature"] == 0.3 and question["messages"][0]["role"] == "system"
    assert question["messages"][0]["content"].startswith("Translate what you are given")


def test_folders_and_the_list(open_page: OpenPage, mouth: Mouth) -> None:
    page = open_page("#/chat/new", viewport={"width": 1280, "height": 900})
    page.get_by_role("button", name="Chats", exact=True).click()
    ask(page, "About the sea")
    expect(page.get_by_text("Hello there.")).to_be_visible()
    page.get_by_role("button", name="More for this chat").click()
    page.get_by_role("button", name="Put into a folder").click()
    page.get_by_role("button", name="New folder").click()
    page.get_by_role("textbox", name="Name").fill("Travel")
    page.get_by_role("button", name="Create").click()
    expect(page.get_by_role("button", name="Folder: all")).to_be_visible()
    page.get_by_role("navigation", name="Chats").get_by_role("button", name="New chat").click()
    ask(page, "About mountains")
    expect(page.locator(".chat-link")).to_have_count(2)
    page.get_by_role("button", name="Folder: all").click()
    page.get_by_role("button", name="Travel").click()
    expect(page.locator(".chat-link")).to_have_count(1)
    check(page, "folders")
    page.get_by_role("button", name="Change the folder").click()
    page.get_by_role("button", name="Delete the folder").click()
    expect(page.locator(".chat-link")).to_have_count(2)


def side(page: Any) -> Any:
    return page.get_by_role("navigation", name="Chats")


def panel(page: Any) -> Any:
    return page.get_by_role("region", name="Settings of this chat")


def test_panels_come_and_go_and_are_remembered(open_page: OpenPage, mouth: Mouth) -> None:
    page = open_page("#/chat", viewport={"width": 1600, "height": 900})
    chats, settings, only = (page.get_by_role("button", name=name, exact=True) for name in ("Chats", "Settings of this chat", "Only the chat"))  # fmt: skip
    expect(chats).to_be_visible()
    expect(side(page)).to_be_hidden()
    expect(panel(page)).to_be_hidden()
    settings.click()
    page.keyboard.press("Control+b")
    expect(side(page)).to_be_visible()
    expect(panel(page)).to_be_visible()
    check(page, "both-panels")
    page.reload()
    expect(side(page)).to_be_visible()
    expect(panel(page)).to_be_visible()
    only.click()
    expect(side(page)).to_be_hidden()
    expect(panel(page)).to_be_hidden()
    expect(page.locator(".rail")).to_be_hidden()
    ask(page, "Hello")
    expect(page.get_by_text("Hello there.")).to_be_visible()
    check(page, "only-the-chat")
    page.evaluate("location.hash = '#/notes'")  # Every other page has the navigation of Veil.
    expect(page.locator(".rail")).to_be_visible()
    page.evaluate("location.hash = '#/chat'")
    expect(page.locator(".rail")).to_be_hidden()
    page.keyboard.press("Control+Shift+F")
    expect(side(page)).to_be_visible()
    expect(page.locator(".rail")).to_be_visible()
    page.keyboard.press("Control+Shift+E")
    expect(panel(page)).to_be_hidden()
    expect(settings).to_have_attribute("aria-expanded", "false")


@pytest.mark.parametrize("width", [320, 820])
def test_without_room_a_panel_slides_over_the_chat(open_page: OpenPage, mouth: Mouth, width: int) -> None:
    page = open_page("#/chat", viewport={"width": width, "height": 720})
    ask(page, "About the sea")
    expect(page.get_by_text("Hello there.")).to_be_visible()
    page.get_by_role("button", name="Chats", exact=True).click()
    expect(page.get_by_role("dialog").get_by_role("link", name="About the sea")).to_be_visible()
    check(page, f"drawer-{width}")
    page.get_by_role("dialog").get_by_role("button", name="New chat").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(page.get_by_role("heading", name="What would you like to know?")).to_be_visible()
    page.get_by_role("button", name="Settings of this chat", exact=True).click()
    expect(panel(page)).to_be_visible()
    check(page, f"settings-{width}")
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_have_count(0)
    check(page, f"new-{width}")


def test_panels_with_a_gamepad(open_page: OpenPage, mouth: Mouth) -> None:
    page = open_page("")
    page.context.add_init_script(FAKE_PAD)
    page.set_viewport_size({"width": 1600, "height": 900})
    page.goto(page.url + "#/chat")
    page.reload()
    expect(page.get_by_role("button", name="Model: small")).to_be_visible()
    page.get_by_role("button", name="Send", exact=True).focus()
    pad = Pad(page)
    pad.press("X")
    expect(side(page)).to_be_visible()
    pad.press("START")
    expect(panel(page)).to_be_visible()
    pad.press("X", "START")
    expect(side(page)).to_be_hidden()
    expect(panel(page)).to_be_hidden()
    pad.go_to("Only the chat", ("UP", "RIGHT"))
    pad.press("A")
    expect(page.locator(".rail")).to_be_hidden()
    pad.press("B")
    expect(page.locator(".rail")).to_be_visible()


def test_the_models(open_page: OpenPage, mouth: Mouth) -> None:
    page = open_page("#/chat/models")
    expect(page.get_by_role("heading", name="Ready to download")).to_be_visible()
    expect(page.get_by_text("My program")).to_be_visible()
    check(page, "models")


# --- An agent ---


def agent_script(mouth: Mouth, *answers: Any) -> None:
    left = list(answers)
    mouth.answers = lambda question: left.pop(0) if len(left) > 1 else left[0]


@pytest.mark.parametrize("phone", [False, True], ids=["wide", "phone"])
def test_an_agent_asks_before_it_changes_something(
    open_page: OpenPage, mouth: Mouth, veil: Application, phone: bool
) -> None:
    wait = threading.Event()
    agent_script(
        mouth,
        uses(("veil_calculate", {"sum": "3 * 1.99"}), text="First I calculate the price, then I write the list.", thought="Three packs."),
        uses(("notes_create", {"title": "Shopping", "text": "- [ ] Milk, 5.97"})),
        says("Your list ", wait, "is ready."),
    )  # fmt: skip
    name = "phone" if phone else "wide"
    page = open_page("#/chat", viewport={"width": 360, "height": 800} if phone else {"width": 1280, "height": 900})  # fmt: skip
    toggle = page.locator(".chat-agent")
    toggle.click()
    expect(toggle).to_have_attribute("aria-pressed", "true")
    expect(toggle).to_contain_text("tools")
    ask(page, "Write a shopping list with three packs of milk.")
    question = page.get_by_role("region", name="Write a new note")
    expect(question).to_contain_text("- [ ] Milk, 5.97")
    expect(page.get_by_text("Native tools")).to_be_visible()
    check(page, f"agent-{name}-asks")
    question.get_by_role("button", name="Change").click()
    question.get_by_role("textbox", name="Text").fill("- [ ] Oat milk")
    check(page, f"agent-{name}-change")
    question.get_by_role("button", name="Allow", exact=True).click()
    expect(page.get_by_text("Your list")).to_be_visible()
    wait.set()
    expect(page.get_by_text("Your list is ready.")).to_be_visible()
    (note,) = veil.database.read("SELECT body FROM notes_notes")
    assert note["body"] == "- [ ] Oat milk"
    page.locator(".agent-work > summary").click()
    page.locator(".agent-step summary", has_text="Calculate").click()
    expect(page.locator(".agent-step").first).to_contain_text("5.97")
    check(page, f"agent-{name}-steps")
    page.reload()
    page.locator(".agent-work > summary").click()
    page.locator(".agent-step summary", has_text="Write a new note").click()
    page.get_by_role("link", name="Open", exact=True).click()
    # The list beside it has the same words, and is not always shown.
    expect(page.get_by_text("Oat milk").filter(visible=True).first).to_be_visible()


def test_refusing_and_websites(open_page: OpenPage, mouth: Mouth, veil: Application) -> None:
    agent_script(mouth, uses(("veil_read_page", {"address": "https://news.example/a?b=c"})), says("All right, then not."))  # fmt: skip
    page = open_page("#/chat", viewport={"width": 1280, "height": 900})
    page.locator(".chat-agent").click()
    page.get_by_role("button", name="Settings of this chat").click()
    row = page.locator('[data-source="~web"]')
    expect(row).to_contain_text("You are asked about every new website.")
    row.get_by_role("switch").check()
    expect(row.get_by_role("switch")).to_be_focused()
    page.locator('[data-source="meds"]').get_by_role("switch").check()
    expect(page.locator('[data-source="meds"]')).to_contain_text("It stays at home")
    check(page, "agent-tools")
    ask(page, "What is in the news?")
    question = page.get_by_role("region", name="Open a web page")
    expect(question).to_contain_text("This goes to news.example.")
    expect(question.get_by_role("switch", name="Always allow news.example in this chat")).not_to_be_checked()
    check(page, "agent-website")
    question.get_by_role("button", name="Do not allow").click()
    expect(page.get_by_text("All right, then not.")).to_be_visible()
    page.locator(".agent-work > summary").click()
    expect(page.locator(".agent-step")).to_contain_text("Not allowed")
    chat = veil.database.read("SELECT agent FROM chats")[0]["agent"]
    assert '"~web": true' in chat and '"meds": true' in chat


def test_an_agent_with_a_gamepad(open_page: OpenPage, mouth: Mouth, veil: Application) -> None:
    agent_script(mouth, uses(("notes_create", {"text": "From the sofa"})), says("Done."))
    page = open_page("")
    page.context.add_init_script(FAKE_PAD)
    page.goto(page.url + "#/chat")
    page.reload()
    page.locator(".chat-agent").click()
    ask(page, "Write a note")
    allow = page.get_by_role("button", name="Allow", exact=True)
    allow.focus()
    Pad(page).press("A")
    expect(page.get_by_text("Done.")).to_be_visible()
    assert veil.database.read("SELECT body FROM notes_notes")[0]["body"] == "From the sofa"
