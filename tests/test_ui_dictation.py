# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Speaking instead of typing in a real browser. Only the words are made up: the microphone hears a real tone."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, OpenPage, playwright  # type: ignore[attr-defined]
from tests.helpers import wait_for
from tests.tools import pretend_ears
from veil.app import Application

expect = playwright.expect
DESKTOP: dict[str, Any] = {"viewport": {"width": 1280, "height": 800}}
PHONE: dict[str, Any] = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
SPEAK = "Speak instead of typing"
# A microphone that somebody talks into for a second. After that it is quiet, like a person who is finished.
MICROPHONE = """navigator.mediaDevices.getUserMedia = async () => {
  const sound = new AudioContext();
  const tone = sound.createOscillator();
  const target = sound.createMediaStreamDestination();
  tone.connect(target);
  tone.start();
  tone.stop(sound.currentTime + (window.talks ?? 1));
  window.kept = [sound, tone, target];
  window.microphone = target.stream.getAudioTracks()[0];
  return target.stream;
}; 0"""
NO_BROWSER = "delete window.SpeechRecognition; delete window.webkitSpeechRecognition;"
BROWSER = """window.SpeechRecognition = window.webkitSpeechRecognition = class {
  start() {
    window.listened = [...(window.listened || []), this.lang];
    setTimeout(() => this.onstart(), 0);
    setTimeout(() => this.onresult({ results: [[{ transcript: 'blue' }]] }), 50);
  }
  stop() { this.onresult({ results: [[{ transcript: 'blue sky' }]] }); setTimeout(() => this.onend(), 0); }
  abort() { window.gaveUp = true; setTimeout(() => this.onend(), 0); }
};"""


@pytest.fixture
def ears(filled: Application, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    return pretend_ears(filled, monkeypatch)


def enter(open_page: OpenPage, *scripts: str, place: str = "#/notes", **options: Any) -> Any:
    page = open_page(place, **(options or DESKTOP))
    for script in scripts:
        page.context.add_init_script(script)
    page.reload()
    return page


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_a_search_is_spoken_and_this_computer_writes_it_down(open_page: OpenPage, ears: SimpleNamespace, size: dict[str, Any], theme: str) -> None:  # fmt: skip
    ears.go.clear()
    page = enter(open_page, MICROPHONE, NO_BROWSER, color_scheme=theme, **size)
    field = page.get_by_role("searchbox")
    field.fill("old words")
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("main").get_by_role("button", name=SPEAK).click()
    dialog = page.get_by_role("dialog", name="Speak")
    expect(dialog.locator(".listen-state")).to_have_text("Listening …")
    assert page.evaluate(CHECK_DESIGN) == []
    # Nobody presses anything: a second without a word is the end.
    wait_for(lambda: ears.heard)
    assert page.evaluate("microphone.readyState") == "ended"
    ears.go.set()
    expect(dialog).to_have_count(0)
    expect(field).to_have_value("Hello there")
    expect(field).to_be_focused()
    sound, _model, language = ears.heard[0]
    # This browser leaves out the quiet end of a made-up sound.
    assert language == "en" and 16_000 < len(sound) < 2 * 16_000 * 6


def test_cancel_stops_everything_at_once(open_page: OpenPage, filled: Application, ears: SimpleNamespace) -> None:  # fmt: skip
    ears.go.clear()
    page = enter(open_page, MICROPHONE, NO_BROWSER)
    speak = page.get_by_role("main").get_by_role("button", name=SPEAK)
    speak.click()
    expect(page.get_by_role("status").get_by_text("Listening …")).to_be_visible()
    page.keyboard.press("Escape")
    wait_for(lambda: page.evaluate("microphone.readyState") == "ended")
    assert not ears.heard
    speak.click()
    wait_for(lambda: ears.heard)
    page.get_by_role("dialog", name="Speak").get_by_role("button", name="Cancel").click()
    wait_for(lambda: not filled.jobs.active())
    expect(page.get_by_role("searchbox")).to_have_value("")


def test_the_browser_only_listens_if_somebody_chose_that(open_page: OpenPage, filled: Application) -> None:
    page = enter(open_page, MICROPHONE, BROWSER)
    page.get_by_role("main").get_by_role("button", name=SPEAK).click()
    dialog = page.get_by_role("dialog", name="Speak")
    expect(dialog.get_by_text("Most browsers send your voice to their maker")).to_be_visible()
    assert page.evaluate("window.listened") is None
    assert page.evaluate(CHECK_DESIGN) == []
    dialog.get_by_role("button", name="This browser").click()
    expect(dialog.locator(".listen-words")).to_have_text("blue")
    dialog.get_by_role("button", name="Language").click()
    page.get_by_role("dialog", name="Which language do you speak?").get_by_role(
        "button", name="Spanish"
    ).click()
    wait_for(lambda: page.evaluate("listened.length") == 2)
    dialog.get_by_role("button", name="Done").click()
    expect(page.get_by_role("searchbox")).to_have_value("blue sky")
    assert page.evaluate("listened[1]").startswith("es") and page.evaluate("gaveUp")
    page.get_by_role("main").get_by_role("button", name=SPEAK).click()
    wait_for(lambda: page.evaluate("listened.length") == 3)


@pytest.mark.parametrize(("name", "said"), [("NotAllowedError", "The microphone is not allowed"), ("NotFoundError", "no microphone"), ("NotReadableError", "could not be used")])  # fmt: skip
def test_a_microphone_that_is_refused_is_no_drama(open_page: OpenPage, ears: SimpleNamespace, name: str, said: str) -> None:  # fmt: skip
    refuse = (
        f"navigator.mediaDevices.getUserMedia = async () => {{ throw new DOMException('no', '{name}'); }};"
    )
    page = enter(open_page, refuse, NO_BROWSER)
    page.get_by_role("main").get_by_role("button", name=SPEAK).click()
    dialog = page.get_by_role("dialog", name="Speak")
    expect(dialog.get_by_role("alert")).to_contain_text(said)
    expect(dialog.get_by_role("button", name="Try again")).to_be_focused()
    page.evaluate(MICROPHONE)
    dialog.get_by_role("button", name="Try again").click()
    expect(dialog, dialog.inner_text() if dialog.count() else "").to_have_count(0, timeout=14_000)
    expect(page.get_by_role("searchbox")).to_have_value("Hello there")


def test_it_says_that_it_hears_nothing(open_page: OpenPage, ears: SimpleNamespace) -> None:
    page = enter(open_page, "window.talks = 0.001;", MICROPHONE, NO_BROWSER)
    page.get_by_role("main").get_by_role("button", name=SPEAK).click()
    state = page.get_by_role("dialog", name="Speak").locator(".listen-state")
    expect(state).to_have_text("Listening …")
    # Somebody who talks into a wrong microphone learns that while they still talk.
    expect(state).to_contain_text("No sound comes from", timeout=7000)
    assert page.evaluate("microphone.readyState") == "live"
    expect(page.get_by_role("alert").get_by_text("No sound comes from")).to_be_visible(timeout=10_000)
    assert not ears.heard


def test_it_listens_again_and_again(open_page: OpenPage, ears: SimpleNamespace) -> None:
    page = enter(open_page, MICROPHONE, NO_BROWSER)
    field = page.get_by_role("searchbox")
    for turn in range(1, 4):
        field.fill("")
        page.get_by_role("main").get_by_role("button", name=SPEAK).click()
        expect(field).to_have_value("Hello there", timeout=14_000)
        assert len(ears.heard) == turn and page.evaluate("microphone.readyState") == "ended"


def test_a_question_is_spoken_to_the_on_screen_keyboard(open_page: OpenPage, ears: SimpleNamespace) -> None:
    always = "localStorage.setItem('veil.prefs', JSON.stringify({ keyboard: 'always' }));"
    page = enter(open_page, always, MICROPHONE, NO_BROWSER)
    field = page.get_by_role("searchbox")
    field.click()
    page.locator(".keys").get_by_role("button", name=SPEAK).click()
    expect(field).to_have_value("Hello there")
    expect(page.locator(".keys-preview")).to_contain_text("Hello there")


def test_the_button_is_only_there_where_it_works(open_page: OpenPage, ears: SimpleNamespace) -> None:
    page = enter(
        open_page, NO_BROWSER, "localStorage.setItem('veil.prefs', JSON.stringify({ speak: false }));"
    )
    expect(page.get_by_role("searchbox")).to_be_visible()
    expect(page.get_by_role("button", name=SPEAK)).to_have_count(0)
    deaf = enter(
        open_page, NO_BROWSER, "Object.defineProperty(navigator, 'mediaDevices', { value: undefined });"
    )
    expect(deaf.get_by_role("searchbox")).to_be_visible()
    expect(deaf.locator(".speak")).to_have_count(0)
