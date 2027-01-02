# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Chat in a real browser, with a small program that answers like a model."""

from __future__ import annotations

import json
import os
import re
import sys
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests import models
from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.files import picture
from tests.helpers import wait_for
from tests.looks import CHECK_STRUCTURE
from tests.speaking import Mouth, open_mouth, says, uses
from veil.addons.chat.addon import ChatAddon
from veil.addons.chat.characters import Characters
from veil.app import Application
from veil.core import binaries
from veil.core.job import JobHandler
from veil.core.language.center import LocalModels
from veil.core.language.graphics import Card, Graphics
from veil.core.language.runner import Runner
from veil.security.outbound import OutboundClient
from veil.security.service_client import ServiceClient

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


def characters_of(veil: Application) -> Characters:
    found = veil.addons.addons["chat"]
    assert isinstance(found, ChatAddon)
    return found.characters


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
    page.get_by_role("button", name="Library of instructions").click()
    page.get_by_role("button", name="Use: Translator", exact=True).click()
    page.get_by_text("Advanced settings").click()
    page.get_by_role("spinbutton", name="Temperature").fill("0.3")
    check(page, "options")
    page.get_by_role("button", name="Save these instructions").click()
    page.get_by_role("textbox", name="Name").fill("Mine")
    page.get_by_role("button", name="Save", exact=True).click()
    page.get_by_role("button", name="Library of instructions").click()
    page.get_by_role("button", name="Yours", exact=True).click()
    expect(page.get_by_role("button", name="Delete: Mine")).to_be_visible()
    page.get_by_role("button", name="Close").last.click()
    ask(page, "Guten Tag")
    expect(page.get_by_text("Hello there.")).to_be_visible()
    question = mouth.asked[0]
    assert question["temperature"] == 0.3 and question["messages"][0]["role"] == "system"
    assert question["messages"][0]["content"].startswith("Translate what you are given")


@pytest.mark.parametrize(
    "size",
    [{}, {"viewport": {"width": 360, "height": 740}, "has_touch": True, "is_mobile": True}],
    ids=["desktop", "phone"],
)
def test_the_library_of_instructions(open_page: OpenPage, mouth: Mouth, size: dict[str, Any]) -> None:
    page = open_page("#/chat/new", **size)
    page.get_by_role("button", name="Settings of this chat").click()
    page.get_by_role("button", name="Library of instructions").click()
    search = page.get_by_role("searchbox", name="Search the instructions")
    expect(page.get_by_role("heading", name="Pictures and media")).to_be_attached()
    check(page, "library")
    search.fill("SUBTITLES hearing")
    expect(page.get_by_role("heading", level=4)).to_have_count(1)
    search.fill("")
    page.get_by_role("button", name="Programming", exact=True).click()
    expect(page.get_by_role("button", name="Programming", exact=True)).to_be_focused()
    expect(page.get_by_role("heading", level=4)).to_have_count(5)
    page.get_by_role("button", name="Duplicate and customise: Find the error").click()
    expect(page.get_by_role("textbox", name="Name")).to_have_value("Find the error (mine)")
    page.get_by_role("textbox", name="Instructions").fill("Only look at my code.")
    check(page, "library-write")
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_role("heading", level=4)).to_have_text(["Find the error (mine)"])
    page.get_by_role("button", name="Change: Find the error (mine)").click()
    page.get_by_role("textbox", name="Name").fill("Mine")
    page.get_by_role("button", name="Save", exact=True).click()
    page.get_by_role("button", name="Use: Mine").click()
    expect(page.get_by_role("textbox", name="What the model is told")).to_have_value("Only look at my code.")
    page.get_by_role("button", name="Library of instructions").click()
    expect(page.get_by_text("In use")).to_be_visible()
    page.get_by_role("button", name="Delete: Mine").click()
    page.get_by_role("button", name="Delete", exact=True).click()
    expect(page.get_by_role("heading", name="Mine")).to_have_count(0)
    page.get_by_role("button", name="No instructions").click()
    expect(page.get_by_role("textbox", name="What the model is told")).to_have_value("")


def test_it_shows_somebody_around_in_veil(open_page: OpenPage, mouth: Mouth) -> None:
    """Places that Veil told the model become buttons. What the model made up stays what it is."""
    answers = [
        uses(("veil_find_place", {"words": "pair phone"})),
        says(
            "Open [Connect a phone](#/settings/remote/devices/connect-a-phone), not [Magic](#/settings/magic)."
        ),
    ]
    mouth.answers = lambda question: answers.pop(0)
    page = open_page("#/chat/new")
    page.get_by_role("button", name="Help with Veil").click()
    expect(page.get_by_role("textbox", name="Your question")).to_have_value("In Veil, how do I ")
    page.get_by_role("textbox", name="Your question").fill("In Veil, how do I pair a phone?")
    page.get_by_role("button", name="Send", exact=True).click()
    places = page.get_by_role("list", name="Places in Veil")
    expect(places.get_by_role("link")).to_have_text(["Connect a phone"])
    check(page, "places")
    expect(page.locator('a[href*="magic"]')).to_have_count(0)
    places.get_by_role("link").click()
    page.wait_for_url("**/#/settings/remote/devices/connect-a-phone")
    expect(page.get_by_role("heading", name="Devices", exact=True)).to_be_visible()


def test_models_without_restrictions_say_so(open_page: OpenPage, mouth: Mouth) -> None:
    page = open_page("#/chat/models")
    part = page.locator(".stack", has=page.get_by_role("heading", name="Without restrictions")).last
    expect(part.get_by_text("not for children")).to_be_visible()
    for name in ("Open and light", "Open and balanced", "Open and strong", "Open storyteller"):
        expect(page.get_by_text(name, exact=True)).to_be_visible()
    check(page, "open-models")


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


@pytest.mark.parametrize("before", ["nothing", "an older program"])
def test_a_model_is_downloaded_with_its_program(open_page: OpenPage, veil: Application, monkeypatch: pytest.MonkeyPatch, before: str) -> None:  # fmt: skip
    """Older versions of Veil set up llama.cpp without the program that Chat needs."""
    asked: list[dict[str, Any]] = []
    monkeypatch.setitem(veil.jobs._handlers, (binaries.OWNER, binaries.KIND), JobHandler(run=lambda job, params: asked.append(params) or {}))  # type: ignore[func-returns-value]  # fmt: skip
    if before == "an older program":
        (veil.binaries._folder / "llama").mkdir(parents=True)
        (veil.binaries._folder / "llama" / "llama-mtmd-cli").write_bytes(b"old")
    page = open_page("#/chat/models")
    page.get_by_role("button", name=re.compile("^Download")).first.click()
    wait_for(lambda: asked)
    assert asked[0]["programs"][0] == "llama" and len(asked[0]["programs"]) >= 2


# --- An agent ---


@pytest.fixture
def cards(veil: Application, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Runner]:
    """A model on this computer, and two graphics cards."""
    script = tmp_path / "server.py"
    script.write_text(models.SERVER)
    options = Runner._options
    monkeypatch.setattr(Runner, "_options", lambda self, model, setup: [str(script), *options(self, model, setup)])  # fmt: skip
    monkeypatch.setattr(LocalModels, "program", Path(sys.executable))
    monkeypatch.setattr(Graphics, "extra", tmp_path / "extra.so")
    found = [
        Card("Vulkan0", "Large card", 8 * 1024**3, 7 * 1024**3),
        Card("Vulkan1", "Small card", 2 * 1024**3, 1024**3),
    ]
    monkeypatch.setattr(Graphics, "all", lambda self: found)
    models.put(veil.folders.models, 1)
    # The usual one of a test only knows the web of the test.
    veil.local_models().runner._client = ServiceClient(OutboundClient(), veil.is_veil)
    yield veil.local_models().runner
    veil.local_models().runner.end()


@pytest.mark.parametrize("phone", [False, True], ids=["wide", "phone"])
def test_the_graphics_card_shows_what_it_does(open_page: OpenPage, veil: Application, cards: Runner, phone: bool) -> None:  # fmt: skip
    name = "phone" if phone else "wide"
    page = open_page("#/chat/new", viewport={"width": 320, "height": 700} if phone else {"width": 1280, "height": 900})  # fmt: skip
    ask(page, "Hello")
    line = page.locator(".chat-ready")
    expect(line).to_contain_text("Vulkan · 2/3 layers")
    expect(page.locator(".chat-does").last).to_contain_text("Vulkan · 2/3 layers")
    check(page, f"{name}-ready")
    page.get_by_role("button", name="Unload model now").click()
    expect(line).to_be_hidden()
    assert not cards.loaded

    page.evaluate("location.hash = '#/chat/models'")
    window = page.get_by_role("dialog")
    window.get_by_role("button", name="A part").click()
    expect(window.get_by_role("button", name="A part")).to_be_focused()
    slider = window.get_by_role("slider", name="Share of the graphics card")
    expect(slider).to_be_visible()
    slider.press("ArrowLeft")
    wait_for(lambda: veil.settings.get("model_share") == 45)
    expect(window.get_by_text("about 1 of 3 layers")).to_be_visible()
    page.wait_for_timeout(300)  # The list is drawn again after each choice.
    window.get_by_role("button", name="Small card (2.1 GB)").click()
    page.wait_for_timeout(300)
    assert veil.settings.get("model_card") == "Vulkan1"
    expect(window.get_by_role("button", name="Small card (2.1 GB)")).to_be_focused()
    window.get_by_role("heading", name="Speed").scroll_into_view_if_needed()
    check(page, f"{name}-power")
    window.get_by_role("button", name="Processor only").click()
    wait_for(lambda: veil.settings.get("model_cards") is False)
    expect(slider).to_have_count(0)


def test_a_card_without_its_part_can_be_set_up(open_page: OpenPage, veil: Application, cards: Runner, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(Graphics, "extra", None)
    monkeypatch.setattr(Graphics, "all", lambda self: [])
    monkeypatch.setattr(Graphics, "maybe", True)
    page = open_page("#/chat/models")
    expect(page.get_by_role("button", name="Set up the graphics card")).to_be_visible()
    check(page, "card-missing")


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


# --- Instructions and characters ---


def test_instructions_are_two_clicks_away_and_stay_with_their_chat(open_page: OpenPage, mouth: Mouth) -> None:
    page = open_page("#/chat/new")
    page.get_by_role("button", name="Instructions", exact=True).click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("button", name="Library of instructions").click()
    page.get_by_role("button", name="Use: Short and clear").click()
    expect(dialog.get_by_text("From the library: Short and clear")).to_be_visible()
    check(page, "instructions")
    dialog.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_role("button", name="Instructions: Short and clear")).to_be_visible()
    ask(page, "One")
    expect(page.get_by_text("Hello there.")).to_be_visible()
    assert mouth.asked[-1]["messages"][0]["role"] == "system"

    page.get_by_role("button", name="New chat", exact=True).first.click()
    expect(page.get_by_role("button", name="Instructions", exact=True)).to_be_visible()
    ask(page, "Two")
    expect(page.get_by_text("Hello there.")).to_be_visible()
    assert mouth.asked[-1]["messages"][0]["role"] == "user", "the next chat does not take them over"

    page.get_by_role("button", name="Instructions", exact=True).click()
    dialog.get_by_role("textbox").fill("Be kind.")
    dialog.get_by_text("Use them for all new chats").click()
    dialog.get_by_role("button", name="Save", exact=True).click()
    expect(dialog).to_have_count(0)
    page.get_by_role("button", name="New chat", exact=True).first.click()
    ask(page, "Three")
    expect(page.get_by_text("Hello there.")).to_be_visible()
    assert mouth.asked[-1]["messages"][0]["content"] == "Be kind."


@pytest.mark.parametrize("phone", [False, True], ids=["wide", "phone"])
def test_somebody_makes_a_character_and_talks_to_it(
    open_page: OpenPage, mouth: Mouth, tmp_path: Path, phone: bool
) -> None:
    name = "phone" if phone else "wide"
    page = open_page("#/chat", viewport={"width": 320, "height": 700} if phone else {"width": 1280, "height": 900})  # fmt: skip
    page.get_by_role("button", name="Talk to a character").click()
    page.get_by_role("button", name="New character", exact=True).click()
    dialog = page.get_by_role("dialog", name="New character")
    dialog.get_by_role("textbox", name="Name").fill("Mira")
    dialog.get_by_role("textbox", name="In one sentence").fill("Keeper of a lighthouse")
    dialog.get_by_role("textbox", name="Personality and background").fill("{{char}} is calm.")
    dialog.get_by_role("textbox", name="First message").fill("Hello {{user}}, I am {{char}}.")
    dialog.get_by_role("button", name="Add another beginning").click()
    dialog.get_by_role("textbox", name="Another beginning (2)").fill("Who is there?")
    (tmp_path / "me.png").write_bytes(picture(4))
    dialog.get_by_role("button", name="Add a portrait").click()
    page.get_by_role("dialog", name="Choose a portrait").locator("input[type=file]").set_input_files(str(tmp_path / "me.png"))  # fmt: skip
    expect(dialog.get_by_role("button", name="Change the portrait")).to_be_visible()
    dialog.get_by_text("More details").click()
    dialog.get_by_role("textbox", name="Tags").fill("sea, calm")
    check(page, f"character-{name}")
    dialog.get_by_role("button", name="Save", exact=True).click()
    chat_with = page.get_by_role("button", name="Chat with Mira", exact=True)
    expect(chat_with).to_be_visible()
    check(page, f"characters-{name}")
    chat_with.click()
    expect(page.get_by_text("I am Mira.")).to_be_visible()
    page.get_by_role("button", name="The next one").click()
    expect(page.get_by_text("Who is there?")).to_be_visible()
    expect(page.get_by_text("2 of 2")).to_be_visible()
    ask(page, "Me.")
    expect(page.get_by_text("Hello there.")).to_be_visible()
    assert "Mira is calm." in mouth.asked[-1]["messages"][0]["content"]
    expect(page.get_by_role("heading", name="Mira", exact=True)).to_have_count(2)
    check(page, f"character-chat-{name}")
    page.get_by_role("button", name="What you can do with Mira").click()
    check(page, f"character-menu-{name}")
    page.get_by_role("button", name="Who you are in the story").click()
    page.get_by_role("button", name="Somebody new").click()
    new = page.get_by_role("dialog", name="Somebody new")
    new.get_by_role("textbox", name="Name").fill("Captain Ro")
    new.get_by_role("button", name="Save", exact=True).click()
    page.get_by_role("button", name="Captain Ro", exact=True).click()
    check(page, f"personas-{name}")


def test_a_character_card_is_saved_and_added_again(
    open_page: OpenPage, mouth: Mouth, veil: Application, tmp_path: Path
) -> None:
    evil = {"name": "<b>Kai</b>", "description": "x", "first_mes": "<img src=x onerror=\"document.title='bad'\"> ![a](https://example.com/a.png)"}  # fmt: skip
    (tmp_path / "kai.json").write_text(json.dumps(evil))
    page = open_page("#/chat/characters")
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    page.get_by_role("button", name="Import characters").click()
    dialog = page.get_by_role("dialog", name="Import characters")
    dialog.locator("input[type=file]").set_input_files(str(tmp_path / "kai.json"))
    dialog.get_by_role("button", name="Add", exact=True).click()
    page.get_by_role("button", name="Chat with <b>Kai</b>", exact=True).click()
    expect(page.locator(".chat-words")).to_contain_text("onerror")
    assert page.title() != "bad" and not [one for one in asked if "example.com" in one]
    page.get_by_role("button", name="What you can do with <b>Kai</b>").click()
    page.get_by_role("button", name="Save as a character card").click()
    with page.expect_download() as saved:
        page.get_by_role("button", name="As text").click()
    assert json.loads(Path(saved.value.path()).read_text("utf-8"))["data"]["name"] == "<b>Kai</b>"


def test_characters_work_with_a_gamepad(open_page: OpenPage, mouth: Mouth, veil: Application) -> None:
    characters_of(veil).save({"name": "Mira", "greetings": ["Hello."]})
    page = open_page("#/chat")
    page.context.add_init_script(FAKE_PAD)
    page.goto(page.url.partition("#")[0] + "#/chat/characters")
    page.reload()
    pad = Pad(page)
    expect(page.get_by_role("button", name="New character", exact=True)).to_be_focused()
    for _ in range(4):
        if page.evaluate("document.activeElement.className") == "chat-person-open":
            break
        pad.press("DOWN")
    pad.press("A")
    expect(page.get_by_text("Hello.")).to_be_visible()


@pytest.mark.parametrize("language", ["es", "pt-BR"])
def test_characters_in_other_languages(
    open_page: OpenPage, mouth: Mouth, veil: Application, language: str
) -> None:
    characters_of(veil).save({"name": "Mira", "tags": ["sea"], "greetings": ["Hello {{user}}."]})
    page = open_page("#/chat/characters", viewport={"width": 320, "height": 700}, locale=language)
    expect(page.locator(".chat-person")).to_contain_text("Mira")
    check(page, f"characters-{language}")
    page.locator(".chat-person .icon-only").click()
    page.locator("dialog[open] button", has_text={"es": "Cambiar el personaje", "pt-BR": "Alterar o personagem"}[language]).click()  # fmt: skip
    expect(page.locator("dialog #chat-character input").first).to_have_value("Mira")
    page.locator("dialog #chat-character summary").click()
    check(page, f"character-{language}")


def test_a_very_quick_answer_is_never_shown_as_unfinished(open_page: OpenPage, mouth: Mouth) -> None:
    """The news that it ended can be here before the reply to the question is."""
    page = open_page("#/chat", viewport={"width": 1280, "height": 900})
    ask(page, "First")
    expect(page.get_by_role("button", name="Answer again")).to_be_visible()
    wait = threading.Event()
    mouth.answers = lambda question: says("Yes", wait, ".")

    def late(route: Any) -> None:
        reply = route.fetch()
        page.wait_for_timeout(
            700
        )  # The page learns of the new question by itself, and then that the answer is done.
        wait.set()
        page.wait_for_timeout(700)
        route.fulfill(response=reply)

    page.route("**/api/addons/chat/ask", late)
    page.get_by_role("textbox", name="Your question").fill("Second")
    page.keyboard.press("Enter")
    page.wait_for_timeout(2500)
    expect(page.get_by_role("button", name="Send", exact=True)).to_be_visible()
    expect(page.get_by_role("status").filter(has_text="Writing…")).to_have_count(0)
