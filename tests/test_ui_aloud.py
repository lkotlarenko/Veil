# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Answers that are read aloud, and choosing a voice, in a real browser. The voices are short tones."""

from __future__ import annotations

import re
import threading
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, OpenPage, playwright  # type: ignore[attr-defined]
from tests.helpers import wait_for
from tests.looks import CHECK_STRUCTURE
from tests.speaking import Mouth, open_mouth, says
from tests.tools import pretend_voices
from veil.addons.chat.addon import ChatAddon
from veil.app import Application

expect = playwright.expect
WIDE = {"viewport": {"width": 1280, "height": 900}}
# Counts what still makes or takes sounds, so that a test sees whether everything was let go.
COUNT = """(() => {
  const open = new Set();
  const Original = window.AudioContext;
  window.AudioContext = class extends Original {
    constructor(...wish) { super(...wish); open.add(this); this.addEventListener('statechange', () => { if (this.state === 'closed') open.delete(this); }); }
  };
  window.openSounds = () => open.size;
})();"""


@pytest.fixture
def mouth(veil: Application) -> Iterator[Mouth]:
    with open_mouth() as found:
        found.connect(veil)
        yield found


@pytest.fixture
def voices(veil: Application, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    return pretend_voices(veil, monkeypatch)


def check(page: Any) -> None:
    found = [*page.evaluate(CHECK_DESIGN), *page.evaluate(CHECK_STRUCTURE)]
    assert not found, "\n".join(map(str, found))


def start(open_page: OpenPage, **more: Any) -> Any:
    page = open_page("#/chat", **{**WIDE, **more})
    page.add_init_script(COUNT)
    page.reload()
    return page


def ask(page: Any, text: str = "Tell me something.") -> None:
    page.get_by_role("textbox", name="Your question").fill(text)
    page.get_by_role("button", name="Send", exact=True).click()


def test_an_answer_is_read_aloud(open_page: OpenPage, mouth: Mouth, voices: SimpleNamespace) -> None:
    mouth.answers = lambda question: says(
        "# Birds\n\nBirds can **fly**. Most of them like the morning.\n\n```\ncode()\n```\n"
    )
    page = start(open_page)
    ask(page)
    voices.go.clear()
    page.get_by_role("button", name="Read aloud").click()
    expect(page.get_by_role("img", name="The voice gets ready…")).to_be_visible()
    expect(page.get_by_role("button", name="Pause")).to_be_focused()
    voices.go.set()
    expect(page.get_by_role("img", name="Speaking…")).to_be_visible()
    check(page)
    page.get_by_role("button", name="Pause").click()
    expect(page.get_by_role("button", name="Go on reading")).to_be_focused()
    page.get_by_role("button", name="Go on reading").click()
    expect(page.get_by_role("button", name="Read aloud")).to_be_visible()
    assert [text for _, text, _ in voices.said] == [
        "Birds.",
        "Birds can fly. Most of them like the morning.",
        "There is a piece of code here.",
    ]
    assert {voice for voice, _, _ in voices.said} == {"kokoro-af_heart"}
    page.wait_for_function("() => openSounds() === 0")


def test_stopping_ends_everything(
    open_page: OpenPage, mouth: Mouth, voices: SimpleNamespace, veil: Application
) -> None:
    mouth.answers = lambda question: says("This is a long story. " * 30)
    voices.seconds = 3
    page = start(open_page)
    ask(page)
    page.get_by_role("button", name="Read aloud").click()
    expect(page.get_by_role("img", name="Speaking…")).to_be_visible()
    wait_for(lambda: len(voices.said) >= 2)
    page.get_by_role("button", name="Stop reading").click()
    expect(page.get_by_role("button", name="Read aloud")).to_be_focused()
    page.wait_for_function("() => openSounds() === 0")
    said = len(voices.said)
    assert said <= 4, "only the next sentences are made ahead"
    page.get_by_role("button", name="Read aloud").click()
    expect(page.get_by_role("img", name="Speaking…")).to_be_visible()
    page.evaluate("location.hash = '#/chat/new'")  # Another chat does not go on talking.
    page.wait_for_function("() => openSounds() === 0")
    wait_for(lambda: not veil.jobs.active())


def test_new_answers_are_read_while_they_are_written(
    open_page: OpenPage, mouth: Mouth, voices: SimpleNamespace, veil: Application
) -> None:
    veil.addons.addons["chat"].context.settings.set("read_aloud", True)
    wait = threading.Event()
    mouth.answers = lambda question: says("The first one is ready. ", "The second ", wait, "one comes later.")
    page = start(open_page)
    ask(page)
    wait_for(lambda: voices.said)
    assert [text for _, text, _ in voices.said] == ["The first one is ready."]
    wait.set()
    wait_for(lambda: len(voices.said) == 2)
    assert voices.said[1][1] == "The second one comes later."


@pytest.mark.parametrize("size", [WIDE, {"viewport": {"width": 320, "height": 640}}], ids=["wide", "phone"])
def test_somebody_chooses_a_voice(
    open_page: OpenPage, mouth: Mouth, voices: SimpleNamespace, size: dict[str, Any]
) -> None:
    mouth.answers = lambda question: says("Hello there, my friend. " * 20)
    voices.seconds = 1
    page = start(open_page, **size)
    ask(page)
    page.get_by_role("button", name="Read aloud").click()
    page.get_by_role("button", name="Voice", exact=True).click()
    window = page.get_by_role("dialog")
    check(page)
    window.locator("[data-filter=language]").click()
    page.get_by_role("dialog").last.get_by_role("button", name="Portuguese").click()
    expect(window.get_by_role("button", name=re.compile("^Dora.*Portuguese"))).to_be_visible()
    expect(window.get_by_role("button", name=re.compile("^Heart"))).to_have_count(0)
    window.get_by_role("button", name="Listen to it: Dora").click()
    wait_for(
        lambda: (
            voices.said
            and voices.said[-1][0] == "kokoro-pf_dora"
            and "Olá" in " ".join(text for _, text, _ in voices.said)
        )
    )
    window.get_by_role("button", name=re.compile("^Dora")).click()
    window.get_by_role("slider", name="Speaking speed").fill("130")
    window.get_by_role("button", name="Use this voice").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    wait_for(lambda: voices.said[-1][::2] == ("kokoro-pf_dora", 1.3))
    expect(page.get_by_role("button", name="Speaking speed")).to_have_text("1.3×")
    page.get_by_role("button", name="Stop reading").click()


def test_a_character_has_its_own_voice(
    open_page: OpenPage, mouth: Mouth, voices: SimpleNamespace, veil: Application
) -> None:
    addon = veil.addons.addons["chat"]
    assert isinstance(addon, ChatAddon)
    number = addon.characters.save({"name": "Captain", "greetings": ["Ahoy, and welcome on board!"]})
    page = start(open_page)
    page.evaluate(f"location.hash = '#/chat/characters/{number}'")
    page.get_by_text("More details").click()
    window = page.get_by_role("dialog")
    expect(window.get_by_text("The voice that you use otherwise")).to_be_visible()
    window.get_by_role("button", name="Choose a voice").click()
    page.get_by_role("button", name=re.compile("^George")).click()
    page.get_by_role("button", name="Use this voice").click()
    expect(window.get_by_text("George")).to_be_visible()
    check(page)
    window.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    assert addon.characters.get(number)["voice"] == "kokoro-bm_george"
    page.evaluate("async ([id]) => { const { api } = await import('/kit/api.js'); const { chat } = await api('/api/addons/chat/character/begin', { id, model: '' }); location.hash = `#/chat/chat/${chat.id}`; }", [number])  # fmt: skip
    page.get_by_role("button", name="Read aloud").click()
    wait_for(lambda: voices.said)
    assert voices.said[0][0] == "kokoro-bm_george"


def test_an_answer_becomes_a_sound_file(open_page: OpenPage, mouth: Mouth, voices: SimpleNamespace) -> None:
    mouth.answers = lambda question: says("One sentence is here. Another sentence follows.")
    voices.seconds = 1
    page = start(open_page)
    ask(page)
    page.get_by_role("button", name="Read aloud").click()
    with page.expect_download() as download:
        page.get_by_role("button", name="Save as a sound file").click()
    data = download.value.path().read_bytes()
    assert data[:4] == b"RIFF" and int.from_bytes(data[24:28], "little") == 24_000
    assert len(data) == 44 + 2 * 2 * (24_000 + 5_760)


def test_without_any_voice_it_says_what_to_do(
    open_page: OpenPage, mouth: Mouth, voices: SimpleNamespace
) -> None:
    voices.voices = []
    page = start(open_page)
    page.evaluate("Object.defineProperty(speechSynthesis, 'getVoices', { value: () => [] }); 0")
    ask(page)
    page.get_by_role("button", name="Read aloud").click()
    expect(page.get_by_text("There is no voice for this language yet.")).to_be_visible()
    expect(page.get_by_role("dialog").get_by_text("Natural voices need a free program.")).to_be_visible()


SPEECH = """(() => {
  const voices = [{ voiceURI: 'one', name: 'Anna', lang: 'en-US', localService: true }, { voiceURI: 'two', name: 'Rosa', lang: 'pt-BR', localService: false }];
  window.uttered = [];
  window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
  Object.defineProperty(window, 'speechSynthesis', { value: { getVoices: () => voices, cancel() {}, pause() {}, resume() {}, addEventListener() {}, removeEventListener() {},
    speak(one) { window.uttered.push([one.voice?.name, one.rate, one.text]); setTimeout(() => one.onend({}), 30); } } });
})();"""


def test_the_browser_reads_if_nothing_is_set_up(
    open_page: OpenPage, mouth: Mouth, voices: SimpleNamespace
) -> None:
    voices.voices = []
    mouth.answers = lambda question: says("Você não está só. Isso é muito bom para você.")
    page = open_page("#/chat", **WIDE)
    page.add_init_script(SPEECH)
    page.reload()
    ask(page)
    page.get_by_role("button", name="Read aloud").click()
    page.wait_for_function("() => uttered.length === 2")
    assert page.evaluate("uttered") == [
        ["Rosa", 1, "Você não está só."],
        ["Rosa", 1, "Isso é muito bom para você."],
    ]
    expect(page.get_by_role("button", name="Read aloud")).to_be_visible()
    assert voices.said == [], "nothing was asked of the computer"
