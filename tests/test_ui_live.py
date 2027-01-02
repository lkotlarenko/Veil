# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Whole conversations by voice in a real browser. The microphone hears a tone whenever the test speaks, and the voices are tones, too."""

from __future__ import annotations

import re
import threading
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.helpers import wait_for
from tests.looks import CHECK_STRUCTURE
from tests.speaking import Mouth, open_mouth, says
from tests.tools import pretend_ears, pretend_voices
from veil.app import Application

expect = playwright.expect
WIDE: dict[str, Any] = {"viewport": {"width": 1280, "height": 900}}
PHONE: dict[str, Any] = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
# ``speak(true)`` begins a tone. ``openSounds`` and ``openMicrophones`` say what was not let go.
ROOM = """(() => {
  const sounds = new Set();
  const tracks = new Set();
  const Original = window.AudioContext;
  window.AudioContext = class extends Original {
    constructor(...wish) { super(...wish); sounds.add(this); this.addEventListener('statechange', () => { if (this.state === 'closed') sounds.delete(this); }); }
  };
  window.openSounds = () => sounds.size;
  window.openMicrophones = () => [...tracks].filter(track => track.readyState === 'live').length;
  window.asked = [];
  let volume;
  window.speak = on => { volume.gain.value = on ? 0.5 : 0; };
  navigator.mediaDevices.getUserMedia = async wish => {
    window.asked.push(wish.audio);
    if (window.refused) throw new DOMException('', window.refused);
    const sound = new Original();
    const tone = sound.createOscillator();
    volume = sound.createGain();
    volume.gain.value = 0;
    const target = sound.createMediaStreamDestination();
    tone.connect(volume).connect(target);
    tone.start();
    window.kept = [sound, tone, target];
    const track = window.track = target.stream.getAudioTracks()[0];
    tracks.add(track);
    return target.stream;
  };
})();"""
NO_BROWSER = "delete window.SpeechRecognition; delete window.webkitSpeechRecognition;"


@pytest.fixture
def mouth(veil: Application) -> Iterator[Mouth]:
    with open_mouth() as found:
        found.connect(veil)
        yield found


@pytest.fixture
def ears(veil: Application, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    return pretend_ears(veil, monkeypatch)


@pytest.fixture
def voices(veil: Application, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    return pretend_voices(veil, monkeypatch)


def check(page: Any) -> None:
    found = [*page.evaluate(CHECK_DESIGN), *page.evaluate(CHECK_STRUCTURE)]
    assert not found, "\n".join(map(str, found))


def enter(open_page: OpenPage, *scripts: str, **size: Any) -> Any:
    page = open_page("#/chat", **(size or WIDE))
    for script in (ROOM, NO_BROWSER, *scripts):
        page.add_init_script(script)
    page.reload()
    page.get_by_role("button", name="Talk live").click()
    return page


def state(page: Any, name: str) -> None:
    expect(page.locator(".live")).to_have_attribute("data-state", name, timeout=8000)


def sentence(page: Any, seconds: float = 0.5) -> None:
    page.evaluate("speak(true); 0")
    page.wait_for_timeout(seconds * 1000)
    page.evaluate("speak(false); 0")


def everything_is_closed(page: Any) -> None:
    expect(page.locator(".live")).to_have_count(0)
    page.wait_for_function("() => openSounds() === 0 && openMicrophones() === 0")


@pytest.mark.parametrize("size", [WIDE, PHONE], ids=["wide", "phone"])
def test_a_whole_conversation(open_page: OpenPage, mouth: Mouth, ears: SimpleNamespace, voices: SimpleNamespace, size: dict[str, Any]) -> None:  # fmt: skip
    ears.text = "How are you?"
    voices.seconds = 0.6
    mouth.answers = lambda question: says("I am fine. ", "**Thank you** for asking.")
    page = enter(open_page, **size)
    state(page, "listening")
    assert page.evaluate("asked") == [
        {"echoCancellation": True, "noiseSuppression": True, "autoGainControl": True}
    ]
    check(page)
    sentence(page)
    state(page, "speaking")
    expect(page.locator(".live-mine")).to_have_text("How are you?")
    check(page)
    state(page, "listening")
    assert [text for _, text, _ in voices.said] == ["I am fine.", "Thank you for asking."]
    ears.text = "And now?"
    sentence(page)
    wait_for(lambda: len(voices.said) == 4)
    state(page, "listening")
    page.get_by_role("button", name="End", exact=True).click()
    everything_is_closed(page)
    expect(page.locator(".chat-message.mine")).to_have_count(2)
    assert "hears your answer" in str(mouth.asked[-1])
    expect(page.get_by_role("button", name="Talk live")).to_be_focused()


def test_somebody_interrupts_by_speaking(open_page: OpenPage, mouth: Mouth, ears: SimpleNamespace, voices: SimpleNamespace) -> None:  # fmt: skip
    wait = threading.Event()
    voices.seconds = 4
    mouth.answers = lambda question: says("This is a very long story. ", wait, "It never ends. " * 20)
    page = enter(open_page)
    state(page, "listening")
    sentence(page)
    state(page, "speaking")
    ears.text = "Stop, please."
    mouth.answers = lambda question: says("All right.")
    page.evaluate("speak(true); 0")
    state(page, "listening")
    page.wait_for_timeout(300)
    page.evaluate("speak(false); 0")
    wait.set()
    expect(page.locator(".live-mine")).to_have_text("Stop, please.")
    wait_for(lambda: voices.said[-1][1] == "All right.")
    page.keyboard.press("Escape")
    everything_is_closed(page)


def test_interrupting_by_speaking_can_be_switched_off(open_page: OpenPage, mouth: Mouth, ears: SimpleNamespace, voices: SimpleNamespace, veil: Application) -> None:  # fmt: skip
    veil.addons.addons["chat"].context.settings.set("live_interrupt", False)
    voices.seconds = 2
    mouth.answers = lambda question: says("This is the whole answer.")
    page = enter(open_page)
    state(page, "listening")
    sentence(page)
    state(page, "speaking")
    sentence(page, 0.8)
    state(page, "speaking")
    page.get_by_role("button", name="Interrupt").click()  # A tap always works.
    state(page, "listening")
    assert len(ears.heard) == 1


def test_only_while_a_button_is_pressed(open_page: OpenPage, mouth: Mouth, ears: SimpleNamespace, voices: SimpleNamespace) -> None:  # fmt: skip
    mouth.answers = lambda question: says("Yes.")
    page = enter(open_page)
    state(page, "listening")
    page.get_by_role("button", name="Only listen while I press").click()
    expect(page.get_by_role("status").filter(has_text="Press and speak")).to_be_visible()
    sentence(page, 0.6)
    page.wait_for_timeout(1700)
    assert ears.heard == [], "nobody pressed anything"
    page.evaluate("speak(true); 0")
    page.get_by_role("button", name="Speak", exact=True).hover()
    page.mouse.down()
    page.wait_for_timeout(700)
    page.mouse.up()
    wait_for(lambda: voices.said)
    state(page, "listening")
    page.locator(".live-orb").focus()  # A short press begins, and another one ends it.
    page.keyboard.press("Space")
    expect(page.get_by_role("button", name="I have finished")).to_be_visible()
    page.wait_for_timeout(600)
    page.keyboard.press("Space")
    wait_for(lambda: len(ears.heard) == 2)
    page.get_by_role("button", name="End", exact=True).click()
    page.get_by_role("button", name="Talk live").click()
    expect(page.get_by_role("button", name="Only listen while I press")).to_have_attribute(
        "aria-pressed", "true"
    )


def test_mute_and_pause(
    open_page: OpenPage, mouth: Mouth, ears: SimpleNamespace, voices: SimpleNamespace
) -> None:
    page = enter(open_page)
    state(page, "listening")
    page.keyboard.press("m")
    expect(page.get_by_role("status").filter(has_text="The microphone is off")).to_be_visible()
    assert page.evaluate("track.enabled") is False
    sentence(page)
    page.wait_for_timeout(1700)
    assert ears.heard == []
    page.keyboard.press("m")
    page.get_by_role("button", name="Pause").click()
    state(page, "paused")
    page.wait_for_function("() => openMicrophones() === 0")
    page.get_by_role("button", name="Go on").first.click()
    state(page, "listening")
    page.evaluate("Object.defineProperty(document, 'hidden', { value: true, configurable: true }); document.dispatchEvent(new Event('visibilitychange')); 0")  # fmt: skip
    state(page, "paused")
    page.wait_for_function("() => openMicrophones() === 0")
    page.evaluate("location.hash = '#/notes'")  # Leaving the chat ends everything.
    everything_is_closed(page)


@pytest.mark.parametrize(("name", "said"), [("NotAllowedError", "The microphone is not allowed"), ("NotFoundError", "no microphone")])  # fmt: skip
def test_a_refused_microphone(open_page: OpenPage, mouth: Mouth, ears: SimpleNamespace, voices: SimpleNamespace, name: str, said: str) -> None:  # fmt: skip
    page = enter(open_page, f"window.refused = '{name}';")
    expect(page.get_by_role("alert").filter(has_text=said)).to_be_visible()
    state(page, "idle")
    page.evaluate("window.refused = ''; 0")
    page.get_by_role("button", name="Start", exact=True).click()
    state(page, "listening")
    page.evaluate("track.dispatchEvent(new Event('ended')); 0")  # The headset was unplugged.
    state(page, "paused")
    expect(page.get_by_role("alert")).to_be_visible()


def test_a_model_that_fails_is_said_and_it_goes_on(open_page: OpenPage, mouth: Mouth, ears: SimpleNamespace, voices: SimpleNamespace) -> None:  # fmt: skip
    mouth.answers = lambda question: (500, {"error": {"message": "broken"}})  # type: ignore[assignment,return-value]
    page = enter(open_page)
    state(page, "listening")
    sentence(page)
    expect(page.locator(".live-note").get_by_role("alert")).to_be_visible()
    state(page, "listening")
    ears.text = ""  # A cough is no question.
    sentence(page)
    wait_for(lambda: len(ears.heard) == 2)
    state(page, "listening")


def test_without_the_program_it_offers_to_set_it_up(open_page: OpenPage, mouth: Mouth) -> None:
    page = enter(open_page)
    page.get_by_role("button", name=re.compile("My computer with Veil")).click()
    expect(page.get_by_role("dialog").get_by_text("Writing down speech needs a free program")).to_be_visible()
    page.keyboard.press("Escape")
    everything_is_closed(page)


def test_with_a_gamepad(
    open_page: OpenPage, mouth: Mouth, ears: SimpleNamespace, voices: SimpleNamespace
) -> None:
    voices.seconds = 3
    mouth.answers = lambda question: says("This takes a while.")
    page = enter(open_page, FAKE_PAD)
    pad = Pad(page)
    state(page, "listening")
    page.locator(".live-orb").focus()
    sentence(page)
    state(page, "speaking")
    pad.press("A")
    state(page, "listening")
    pad.press("B")
    everything_is_closed(page)


def test_a_character_speaks_with_its_voice_and_the_model_is_told(open_page: OpenPage, mouth: Mouth, ears: SimpleNamespace, voices: SimpleNamespace, veil: Application) -> None:  # fmt: skip
    from tests.test_ui_chat import characters_of

    number = characters_of(veil).save({"name": "Captain", "voice": "kokoro-bm_george", "voice_speed": 120})
    page = open_page("#/chat", **WIDE)
    page.add_init_script(ROOM + NO_BROWSER)
    page.reload()
    page.evaluate("async ([id]) => { const { api } = await import('/kit/api.js'); const { models } = await api('/api/addons/chat/overview'); const { chat } = await api('/api/addons/chat/character/begin', { id, model: models[0].id }); location.hash = `#/chat/chat/${chat.id}`; }", [number])  # fmt: skip
    page.get_by_role("button", name="Talk live").click()
    expect(page.get_by_role("heading", name="Live with Captain")).to_be_visible()
    state(page, "listening")
    sentence(page)
    wait_for(lambda: voices.said)
    assert voices.said[0][::2] == ("kokoro-bm_george", 1.2)


def test_it_says_that_nobody_is_heard(open_page: OpenPage, mouth: Mouth, ears: SimpleNamespace, voices: SimpleNamespace) -> None:  # fmt: skip
    mouth.answers = lambda question: says("I am fine.")
    page = enter(open_page)
    state(page, "listening")
    hint = page.locator(".live-note").get_by_role("status")
    expect(hint).to_contain_text("No sound comes from", timeout=8000)
    sentence(page)
    expect(hint).to_have_count(0)
    state(page, "listening")
    ears.text = ""
    sentence(page)
    expect(hint).to_contain_text("I did not understand that", timeout=8000)
    page.keyboard.press("Escape")
    everything_is_closed(page)
