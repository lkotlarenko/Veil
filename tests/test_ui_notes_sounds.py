# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sounds in Notes in a real browser: recorded, sent, played, written down, and taken back."""

from __future__ import annotations

import base64
import os
import re
from pathlib import Path
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.helpers import Browser, finish, wait_for
from tests.test_notes_sounds import HEADERS, memo
from tests.tools import needs_tools, use_tools
from veil.addons.notes.addon import NotesAddon
from veil.app import Application
from veil.core.binaries import Binaries
from veil.core.jobs import Job
from veil.core.subtitles import Cue
from veil.core.transcription import Transcriber, Transcript

expect = playwright.expect
DESKTOP: dict[str, Any] = {"viewport": {"width": 1280, "height": 800}}
PHONE: dict[str, Any] = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
SIZES = pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
THEMES = pytest.mark.parametrize("theme", ["light", "dark"])
API = "/api/addons/notes/"
# A microphone that hears one tone. The rest is the real recorder of the browser.
MICROPHONE = """navigator.mediaDevices.getUserMedia = async wishes => {
  window.wishes = wishes;
  const sound = new AudioContext();
  const tone = sound.createOscillator();
  const target = sound.createMediaStreamDestination();
  tone.connect(target);
  tone.start();
  window.kept = [sound, tone, target]; // Otherwise the browser may tidy them up.
  window.microphone = target.stream.getAudioTracks()[0];
  return target.stream;
};"""
REFUSED = "navigator.mediaDevices.getUserMedia = async () => { throw new DOMException('no', '%s'); };"
DROP = """(element, [name, data]) => {
    const files = new DataTransfer();
    files.items.add(new File([Uint8Array.from(atob(data), sign => sign.charCodeAt(0))], name, { type: 'audio/ogg' }));
    return element.dispatchEvent(new DragEvent('drop', { dataTransfer: files, bubbles: true, cancelable: true }));
}"""
WORDS = "Buy bread and milk.\n\nCall Ana tomorrow."

pytestmark = needs_tools


def look(page: Any, name: str) -> None:
    """Keep a picture of the page for people, if they want one."""
    if folder := os.environ.get("VEIL_SCREENS"):
        size = page.viewport_size["width"]
        dark = page.evaluate("matchMedia('(prefers-color-scheme: dark)').matches")
        page.screenshot(path=f"{folder}/{name}-{size}-{'dark' if dark else 'light'}.png")


@pytest.fixture
def notes(filled: Application, monkeypatch: pytest.MonkeyPatch) -> Application:
    """FFmpeg is real. The model is not: every sound says the same."""
    use_tools(filled)

    def write_down(
        self: Transcriber, job: Job, sound: Path, model: str, language: str, tell: Any
    ) -> Transcript:
        for _ in range(4):  # Pages hear of it a few times each second at most.
            tell(0.37)
            job.pause(0.3)
        return Transcript((Cue(0, 900, "Buy bread and milk."), Cue(3500, 4000, "Call Ana tomorrow.")), "en")

    options = {
        "models": [{"id": "whisper-tiny", "name": "Fast", "help": "Quick, with more mistakes."}, {"id": "whisper-base", "name": "Balanced", "help": "A good middle."}],
        "languages": [{"id": key, "name": name, "usual": key in {"en", "ja", "pt"}} for key, name in (("en", "English"), ("ja", "Japanese"), ("pt", "Portuguese"), ("de", "German"), ("fr", "French"))],
    }  # fmt: skip
    monkeypatch.setattr(Transcriber, "options", lambda self: options)
    monkeypatch.setattr(Transcriber, "check", lambda self, model, language: (str(model), str(language)))
    monkeypatch.setattr(Transcriber, "write_down", write_down)
    public = Binaries.public

    def ready(self: Binaries, needed_by: dict[str, list[str]]) -> list[dict[str, Any]]:
        return [{**package, "state": "own"} if str(package["id"]).startswith("whisper") else package for package in public(self, needed_by)]  # fmt: skip

    monkeypatch.setattr(Binaries, "public", ready)
    return filled


def add(notes: Application, browser: Browser, name: str = "Memo.webm", share: bool = False, seconds: float = 2) -> dict[str, Any]:  # fmt: skip
    reply = browser.send(
        "POST", f"{API}sound?name={name}{'&share=1' if share else ''}", memo(seconds), HEADERS
    )
    return dict(finish(notes.jobs, reply.json["job"]["id"]).result["sound"])


def note_with(browser: Browser, *sounds: dict[str, Any], after: str = "") -> int:
    body = "\n".join(f"![{sound['name']}](sound:{sound['id']})" for sound in sounds) + after
    return int(browser.post(f"{API}save", {"title": "Plans", "body": body}).json["note"]["id"])


def body_of(browser: Browser, note: int) -> str:
    return str(browser.get(f"{API}note?id={note}").json["note"]["body"])


def start_recording(page: Any) -> Any:
    page.get_by_role("button", name="Sound", exact=True).click()
    page.get_by_role("dialog", name="Add a sound").get_by_role("button", name="Record now").click()
    dialog = page.get_by_role("dialog", name="Recording")
    expect(dialog).to_be_visible()
    return dialog


@SIZES
@THEMES
def test_a_voice_memo_is_recorded_and_heard_on_the_other_device(open_page: OpenPage, notes: Application, size: dict[str, Any], theme: str) -> None:  # fmt: skip
    page = open_page("#/notes", color_scheme=theme, **size)
    other = open_page("#/notes", **DESKTOP)
    page.context.add_init_script(MICROPHONE)
    page.reload()
    dialog = start_recording(page)
    wait_for(lambda: dialog.locator(".notes-clock").inner_text() == "0:01")
    assert page.evaluate("wishes.video") is False
    loudest = "Math.max(...[...document.querySelectorAll('.notes-levels span')].map(bar => Number(bar.style.getPropertyValue('--level'))))"
    wait_for(lambda: page.evaluate(loudest) > 0.5)
    look(page, "recording")
    assert page.evaluate(CHECK_DESIGN) == []
    dialog.get_by_role("button", name="Pause").click()
    expect(dialog.get_by_text("Paused")).to_be_visible()
    before = dialog.locator(".notes-clock").inner_text()
    page.wait_for_timeout(1200)
    assert dialog.locator(".notes-clock").inner_text() == before
    dialog.get_by_role("button", name="Go on").click()
    page.wait_for_timeout(300)
    dialog.get_by_role("button", name="Done").click()
    review = page.get_by_role("dialog", name="Listen to it")
    expect(review.get_by_role("textbox", name="Name")).to_have_value(re.compile("^Voice memo "))
    assert page.evaluate("microphone.readyState") == "ended", "the microphone is off at once"
    review.get_by_role("button", name="Play: Your recording").click()
    expect(review.get_by_role("button", name="Pause: Your recording")).to_be_visible()
    look(page, "review")
    assert page.evaluate(CHECK_DESIGN) == []
    review.get_by_role("textbox", name="Name").fill("Shopping")
    review.get_by_role("button", name="Save").click()
    for screen in (page, other):
        expect(screen.get_by_role("button", name="Play: Shopping")).to_be_visible()
    expect(page.locator(".notes-clip")).to_contain_text("Sound")
    look(page, "shared")
    assert page.evaluate(CHECK_DESIGN) == [] and other.evaluate(CHECK_DESIGN) == []
    other.get_by_role("button", name="Play: Shopping").click()
    expect(other.get_by_role("button", name="Pause: Shopping")).to_be_visible()
    wait_for(lambda: other.get_by_role("slider", name="Position in Shopping").input_value() != "0")


def test_a_recording_is_not_lost_by_accident(open_page: OpenPage, notes: Application) -> None:
    page = open_page("#/", **DESKTOP)
    page.evaluate("location.hash = '#/notes'")
    page.evaluate(f"() => {{ {MICROPHONE} }}")
    dialog = start_recording(page)
    wait_for(lambda: dialog.locator(".notes-clock").inner_text() == "0:01")
    ask = page.get_by_role("dialog", name="Delete this recording?")
    for _ in range(2):
        page.keyboard.press("Escape")
        expect(ask).to_be_visible()
        ask.get_by_role("button", name="Cancel").click()
        expect(ask).to_be_hidden()
        expect(dialog.get_by_role("button", name="Done")).to_be_focused()
        page.wait_for_timeout(100)  # The question has ended completely.
    page.evaluate("history.back()")  # The button of a phone.
    expect(dialog).to_be_visible()
    dialog.get_by_role("button", name="Close").click()
    ask.get_by_role("button", name="Delete").click()
    expect(dialog).to_be_hidden()
    assert page.evaluate("microphone.readyState") == "ended"


def test_a_microphone_that_goes_away_ends_the_recording(open_page: OpenPage, notes: Application) -> None:
    page = open_page("#/notes", **DESKTOP)
    page.evaluate(f"() => {{ {MICROPHONE} }}")
    dialog = start_recording(page)
    wait_for(lambda: dialog.locator(".notes-clock").inner_text() == "0:01")
    page.evaluate("microphone.stop(), microphone.dispatchEvent(new Event('ended'))")
    expect(page.get_by_role("dialog", name="Listen to it")).to_be_visible()


@pytest.mark.parametrize(("code", "words"), [
    (REFUSED % "NotAllowedError", "The microphone is not allowed for this page."), (REFUSED % "NotFoundError", "This device has no microphone."),
    (REFUSED % "NotReadableError", "Another program may be using it."), ("Object.defineProperty(navigator, 'mediaDevices', { value: undefined });", "This browser cannot record sound."),
    ("Object.defineProperty(navigator, 'mediaDevices', { value: undefined }); Object.defineProperty(window, 'isSecureContext', { value: false });", "does not trust the certificate of Veil yet"),
])  # fmt: skip
def test_without_a_microphone_there_is_a_calm_word(open_page: OpenPage, notes: Application, code: str, words: str) -> None:  # fmt: skip
    page = open_page("#/notes", **PHONE)
    page.evaluate(f"() => {{ {code} }}")
    page.get_by_role("button", name="Sound", exact=True).click()
    page.get_by_role("button", name="Record now").click()
    expect(page.get_by_text(words)).to_be_visible()
    expect(page.get_by_text("You can still add a sound file.")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []


def test_only_the_page_may_use_the_microphone(open_page: OpenPage, notes: Application) -> None:
    page = open_page("#/notes", **DESKTOP)
    allowed = "document.featurePolicy ? document.featurePolicy.allowsFeature('%s') : null"
    assert page.evaluate(allowed % "microphone") in {True, None}
    assert page.evaluate(allowed % "camera") in {False, None}


@SIZES
@THEMES
def test_a_sound_in_a_note_becomes_text(open_page: OpenPage, browser: Browser, notes: Application, size: dict[str, Any], theme: str) -> None:  # fmt: skip
    note = note_with(browser, add(notes, browser), after="\nAfterwards")
    page = open_page(f"#/notes/note/{note}", color_scheme=theme, **size)
    page.get_by_role("button", name="Transcribe: Memo").click()
    dialog = page.get_by_role("dialog", name="Transcribe “Memo”")
    expect(dialog.get_by_role("button", name="Find it out")).to_have_attribute("aria-pressed", "true")
    look(page, "dialog")
    assert page.evaluate(CHECK_DESIGN) == []
    dialog.get_by_role("button", name="Another language").click()
    page.get_by_role("dialog", name="Which language is spoken?").get_by_role("button", name="French").click()
    expect(dialog.get_by_role("button", name="French")).to_have_attribute("aria-pressed", "true")
    dialog.get_by_role("button", name="Balanced").click()
    dialog.get_by_role("button", name="Transcribe", exact=True).click()
    expect(page.get_by_text("Transcribing · 40 %")).to_be_visible()
    look(page, "working")
    expect(page.get_by_text("The text of “Memo” is in your note.")).to_be_visible()
    expect(page.locator(".notes-page")).to_contain_text("Buy bread and milk.")
    look(page, "text")
    assert page.evaluate(CHECK_DESIGN) == []
    wait_for(lambda: WORDS in body_of(browser, note))
    assert body_of(browser, note).endswith(f"\n\n{WORDS}\n\nAfterwards")
    page.get_by_role("button", name="Undo").click()
    expect(page.locator(".notes-page")).not_to_contain_text("Buy bread")
    wait_for(lambda: WORDS not in body_of(browser, note))
    assert body_of(browser, note).endswith(")\nAfterwards")
    # The text is still there, and what was chosen is remembered.
    page.get_by_role("button", name="Put the text into the note: Memo").click()
    expect(page.locator(".notes-page")).to_contain_text("Buy bread and milk.")
    page.get_by_role("button", name="More: Memo").click()
    page.get_by_role("button", name="Transcribe again").click()
    expect(dialog.get_by_role("button", name="French")).to_have_attribute("aria-pressed", "true")
    expect(dialog.get_by_role("button", name="Balanced")).to_have_attribute("aria-pressed", "true")


@SIZES
def test_a_sound_is_added_and_written_down_while_a_note_is_written(open_page: OpenPage, browser: Browser, notes: Application, size: dict[str, Any], tmp_path: Path) -> None:  # fmt: skip
    page = open_page("#/notes/note/new", **size)
    area = page.get_by_role("textbox", name="Text", exact=True)
    area.fill("Before")
    (tmp_path / "Idea [1].webm").write_bytes(memo())
    page.get_by_role("button", name="Sound", exact=True).click()
    with page.expect_file_chooser() as chooser:
        page.get_by_role("button", name="Choose a file").click()
    chooser.value.set_files(tmp_path / "Idea [1].webm")
    expect(area).to_have_value(re.compile(r"^Before\n!\[Idea 1\]\(sound:[0-9a-f]{32}\)\n$"))
    expect(page.get_by_role("heading", name="Sound in this note")).to_be_visible()
    look(page, "writing")
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="Transcribe: Idea 1").click()
    page.get_by_role("dialog").get_by_role("button", name="Transcribe", exact=True).click()
    expect(page.get_by_role("dialog")).to_be_hidden()
    area.focus()
    area.press("End")
    area.type("More")
    expect(area).to_have_value(re.compile(re.escape(WORDS)))
    assert "More" in area.input_value()
    page.keyboard.press("Control+z")
    expect(area).not_to_have_value(re.compile("Buy bread"))
    page.get_by_role("button", name="Undo").click()
    expect(page.get_by_text("The text was changed since then.")).to_be_visible()


def test_a_text_that_somebody_changed_is_not_taken_back(open_page: OpenPage, browser: Browser, notes: Application) -> None:  # fmt: skip
    sound = add(notes, browser)
    addon = notes.addons.addons["notes"]
    assert isinstance(addon, NotesAddon)
    addon.sounds.set_text(sound["id"], WORDS)
    page = open_page(f"#/notes/note/{note_with(browser, sound)}", **DESKTOP)
    page.get_by_role("button", name="Put the text into the note: Memo").click()
    expect(page.locator(".notes-page")).to_contain_text("Buy bread")
    page.get_by_role("button", name="Edit").click()
    area = page.get_by_role("textbox", name="Text", exact=True)
    area.fill(area.input_value().replace("bread", "rice"))
    page.get_by_role("button", name="Undo").click()
    expect(area).to_have_value(re.compile("Buy rice"))


@SIZES
def test_the_text_of_a_shared_sound_is_only_shown(open_page: OpenPage, browser: Browser, notes: Application, size: dict[str, Any]) -> None:  # fmt: skip
    add(notes, browser, share=True)
    page = open_page("#/notes", **size)
    other = open_page("#/notes", **DESKTOP)
    page.get_by_role("button", name="Transcribe: Memo").click()
    page.get_by_role("dialog").get_by_role("button", name="Transcribe", exact=True).click()
    expect(other.get_by_text("Transcribing · 40 %")).to_be_visible()
    expect(page.get_by_role("region", name="Text of Memo")).to_contain_text("Call Ana tomorrow.")
    look(page, "shared-text")
    assert page.evaluate(CHECK_DESIGN) == []
    expect(other.get_by_role("button", name="Show the text: Memo")).to_be_visible()
    expect(other.get_by_role("region", name="Text of Memo")).to_be_hidden()
    page.get_by_role("button", name="More: Memo").click()
    page.get_by_role("button", name="Clean up the text").click()
    page.get_by_role("dialog", name="What would you like to do?").get_by_role("button", name="Clean up").first.click()  # fmt: skip
    expect(page.get_by_role("heading", name="Text", exact=True)).to_be_visible()


def test_transcribing_can_be_stopped(open_page: OpenPage, browser: Browser, notes: Application) -> None:
    page = open_page(f"#/notes/note/{note_with(browser, add(notes, browser))}", **DESKTOP)
    page.get_by_role("button", name="Transcribe: Memo").click()
    page.get_by_role("dialog").get_by_role("button", name="Transcribe", exact=True).click()
    page.get_by_role("button", name="Stop: Memo").click()
    expect(page.get_by_role("button", name="Transcribe: Memo")).to_be_visible()
    expect(page.locator(".notes-news")).to_be_hidden()


def test_a_text_is_never_read_as_markup(open_page: OpenPage, browser: Browser, notes: Application) -> None:
    sound = add(notes, browser, share=True)
    addon = notes.addons.addons["notes"]
    assert isinstance(addon, NotesAddon)
    addon.sounds.set_text(sound["id"], "<img src=x onerror=alert(1)> <script>alert(1)</script>")
    page = open_page("#/notes", **DESKTOP)
    page.get_by_role("button", name="Show the text: Memo").click()
    expect(page.get_by_role("region", name="Text of Memo")).to_contain_text("<script>alert(1)</script>")
    page.evaluate(f"location.hash = '#/notes/note/{note_with(browser, sound)}'")
    page.get_by_role("button", name="Put the text into the note: Memo").click()
    expect(page.locator(".notes-page")).to_contain_text("<img src=x onerror=alert(1)>")
    assert page.locator(".notes-page img, .notes-page script").count() == 0


def test_a_missing_sound_is_explained(open_page: OpenPage, browser: Browser, notes: Application) -> None:
    note = note_with(browser, {"name": "Song", "id": "0" * 32})
    page = open_page(f"#/notes/note/{note}", **PHONE)
    expect(page.get_by_text("Song: this sound is missing.")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []


def test_a_sound_is_dropped_and_a_wrong_file_is_explained(open_page: OpenPage, notes: Application) -> None:
    page = open_page("#/notes", **PHONE)
    field = page.get_by_role("textbox", name="A text, a link or some code")
    field.evaluate(DROP, ["Song.ogg", base64.b64encode(memo()).decode()])
    expect(page.get_by_role("button", name="Play: Song")).to_be_visible()
    field.evaluate(DROP, ["Broken.ogg", base64.b64encode(b"nothing").decode()])
    expect(page.get_by_role("heading", name="That did not work")).to_be_visible()
    expect(page.get_by_text("Broken.ogg")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="Close").click()
    expect(page.get_by_role("heading", name="That did not work")).to_be_hidden()


def test_ffmpeg_is_set_up_before_somebody_speaks(open_page: OpenPage, filled: Application, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    public = Binaries.public
    monkeypatch.setattr(Binaries, "find", lambda self, name: None)
    monkeypatch.setattr(Binaries, "public", lambda self, by: [{**package, "state": "missing"} for package in public(self, by)])  # fmt: skip
    page = open_page("#/notes", **PHONE)
    page.get_by_role("button", name="Sound", exact=True).click()
    dialog = page.get_by_role("dialog", name="Sounds in Notes")
    expect(dialog.get_by_text("so that every device can play your sounds")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []


def test_a_sound_of_another_tool_comes_to_notes(
    open_page: OpenPage, browser: Browser, notes: Application
) -> None:
    add(notes, browser, "First.webm", share=True)
    page = open_page("#/notes", **DESKTOP)
    page.get_by_role("button", name="Use in another tool: First").click()
    page.get_by_role("dialog", name="What would you like to do?").get_by_role(
        "button", name="Save in Drop"
    ).click()
    expect(page.get_by_text("Saved in Drop.")).to_be_visible()
    page.evaluate("location.hash = '#/drop'")
    page.get_by_role("button", name=re.compile("^Use First")).first.click()
    page.get_by_role("dialog", name="What would you like to do?").get_by_role(
        "button", name="Send to Notes"
    ).click()
    page.get_by_role("dialog", name="Where should the sound go?").get_by_role("button", name="In a new note").click()  # fmt: skip
    expect(page.locator(".notes-page .notes-sound")).to_have_count(1)


def test_sounds_work_with_a_gamepad(open_page: OpenPage, browser: Browser, notes: Application) -> None:
    add(notes, browser, share=True, seconds=20)
    page = open_page("#/notes", **DESKTOP)
    page.context.add_init_script(f"{FAKE_PAD};\n{MICROPHONE}")
    page.reload()
    expect(page.locator(".notes-clip")).to_have_count(1)
    pad = Pad(page)
    place = page.get_by_role("slider", name="Position in Memo")
    pad.walk_to("Position in Memo")
    pad.press("LEFT")
    expect(page.get_by_role("button", name="Play: Memo")).to_be_focused()
    pad.press("A")
    expect(page.get_by_role("button", name="Pause: Memo")).to_be_visible()
    pad.press("RIGHT", "A")  # The button works on the slider as well.
    expect(page.get_by_role("button", name="Play: Memo")).to_be_visible()
    before = float(place.input_value())
    pad.press("RIGHT")
    wait_for(lambda: float(place.input_value()) >= before + 4)
    pad.walk_to("Sound")
    pad.press("A")
    pad.walk_to("Record now")
    pad.press("A")
    dialog = page.get_by_role("dialog", name="Recording")
    expect(dialog).to_be_visible()
    wait_for(lambda: dialog.locator(".notes-clock").inner_text() == "0:01")
    pad.press("B")
    expect(page.get_by_role("dialog", name="Delete this recording?")).to_be_visible()
    pad.press("B")
    expect(dialog).to_be_visible()
    pad.walk_to("Done")
    pad.press("A")
    expect(page.get_by_role("dialog", name="Listen to it")).to_be_visible()


def test_nothing_runs_when_nothing_is_recorded(
    open_page: OpenPage, browser: Browser, notes: Application
) -> None:
    """No timer, no microphone and no loaded sound, only because the page shows one."""
    add(notes, browser, share=True)
    page = open_page("#/notes", **DESKTOP)
    page.context.add_init_script("""window.timers = 0; const every = window.setInterval;
      window.setInterval = (...all) => { window.timers += 1; return every(...all); };""")
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    page.reload()
    expect(page.get_by_role("button", name="Play: Memo")).to_be_visible()
    assert page.evaluate("window.timers") == 0
    assert not [url for url in asked if "/notes/sound/" in url]
