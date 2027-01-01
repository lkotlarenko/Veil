# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kana in a real browser: learning row by row, all kinds of questions, drawing, and every kind of input."""

from __future__ import annotations

import itertools
import re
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
from veil.addons.kana.content import KANA, PAIRS, words
from veil.addons.kana.material import contrasts, loanwords, phrases
from veil.app import Application

expect = playwright.expect
API = "/api/addons/kana"
DESKTOP = {"viewport": {"width": 1280, "height": 800}}
PHONE = {"viewport": {"width": 360, "height": 740}, "has_touch": True, "is_mobile": True}
SIGNS = {kana.sign: kana for kana in KANA.values()}


# Remembers every sound that the browser really began to play, and how long it is. Nothing is heard.
PLAYING = """(() => {
  window.played = [];
  const play = HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play = function () { this.muted = true; return play.call(this).then(() => { window.played.push(this.duration); }); };
})()"""


def speaking(*, local: bool, begins: bool = True) -> str:
    """A browser with a Japanese voice. Remembers what it said. Some voices never begin to speak."""
    return """(() => {
      window.said = [];
      const voices = [{ lang: 'en-US', localService: true, name: 'Other' }, { lang: 'ja-JP', localService: LOCAL, name: 'Voice' }];
      Object.defineProperty(window, 'speechSynthesis', { value: { getVoices: () => voices, speak: words => { window.said.push([words.voice.name, words.text]); if (BEGINS) words.onstart(); }, resume() {}, cancel() {}, addEventListener() {}, removeEventListener() {} } });
      window.SpeechSynthesisUtterance = function (text) { this.text = text; };
    })()""".replace("LOCAL", str(local).lower()).replace("BEGINS", str(begins).lower())


def know(browser: Browser, *ids: str, times: int = 2) -> None:
    for start in range(0, len(ids), 20):
        answers = [{"id": one, "skill": "read", "right": True} for one in ids[start : start + 20]] * times
        assert browser.post(f"{API}/answer", {"answers": answers}).status == 200


def state(browser: Browser) -> dict[str, Any]:
    return browser.get(f"{API}/state").json


def prefer(browser: Browser, **prefs: Any) -> None:
    assert browser.post(f"{API}/prefs", {"prefs": prefs}).status == 200


def press(page: Any, name: str) -> None:
    page.get_by_role("button", name=name, exact=True).click()


def choices(page: Any) -> Any:
    return page.get_by_role("group", name="Answers").get_by_role("button")


def solve(page: Any) -> str:
    """Answer a question about reading, and return its character."""
    sign = str(page.locator(".kn-face").inner_text())
    page.get_by_role("group", name="Answers").get_by_role(
        "button", name=SIGNS[sign].romaji, exact=True
    ).click()
    expect(page.locator(".kn-result")).to_contain_text("Right")
    return sign


def draw(page: Any, sign: str, *, backwards: bool = False, stroke: int = -1) -> None:
    """Draw with the mouse exactly along the lines, or only one stroke."""
    lines = page.evaluate(
        """async sign => { const { strokesOf, pointsOf, widthOf } = await import(`/addons/kana/glyph.js`);
        const box = document.querySelector('.kn-board').getBoundingClientRect();
        const svg = (name, set) => { const e = document.createElementNS('http://www.w3.org/2000/svg', name); for (const k in set) e.setAttribute(k, set[k]); return e; };
        return strokesOf(sign).map(stroke => pointsOf({ svg }, stroke).map(([x, y]) => [box.x + x / widthOf(sign) * box.width, box.y + y / 109 * box.height])); }""",
        sign,
    )
    for line in lines if stroke < 0 else [lines[stroke]]:
        points = line[::-1] if backwards else line
        page.mouse.move(*points[0])
        page.mouse.down()
        for point in points[1:]:
            page.mouse.move(*point)
        page.mouse.up()


@pytest.mark.parametrize(("theme", "size"), [("light", DESKTOP), ("dark", PHONE)])
def test_a_first_row_is_learned(
    open_page: OpenPage, browser: Browser, theme: str, size: dict[str, Any]
) -> None:
    page = open_page("#/kana/training", color_scheme=theme, **size)

    def check(place: str) -> None:
        assert page.evaluate(CHECK_DESIGN) == [], place

    expect(page.get_by_text("0 of 26 rows known")).to_be_visible()
    check("start")
    prefer(browser, length=10)
    press(page, "Start")
    for sign in "あいうえお":
        expect(page.get_by_role("img", name=re.compile(f"^{sign}"))).to_be_visible()
        expect(page.locator(".kn-romaji")).to_have_text(SIGNS[sign].romaji)
        if sign == "あ":
            check("lesson")
        press(page, "Practise this row" if sign == "お" else "Next")
    expect(page.get_by_role("heading", name="Read")).to_be_visible()
    check("question")
    seen = []
    for number in range(10):
        expect(page.get_by_text(f"{number + 1} of 10")).to_be_visible()
        seen.append(solve(page))
        if not number:
            check("answer")
        press(page, "Finish" if number == 9 else "Next")
    assert set(seen) <= set("あいうえお") and all(one != other for one, other in itertools.pairwise(seen))
    expect(page.get_by_role("heading", name="10 of 10 right")).to_be_visible()
    check("end")
    know(browser, "h-a", "h-i", "h-u", "h-e", "h-o")
    press(page, "Done")
    expect(page.get_by_text("1 of 26 rows known")).to_be_visible()
    expect(page.locator(".kn-next")).to_contain_text("か き く け こ")
    expect(page.get_by_text("10 characters")).to_be_visible()


def test_a_late_answer_never_brings_back_old_numbers(open_page: OpenPage, browser: Browser) -> None:
    page = open_page("#/kana/training")
    expect(page.get_by_text("0 of 26 rows known")).to_be_visible()
    late: list[Any] = []

    def slow(route: Any) -> None:
        if late:
            route.continue_()
        else:
            late.append((route, route.fetch()))

    page.route("**/api/addons/kana/state", slow)
    know(browser, "h-a", "h-i", "h-u", "h-e", "h-o")
    page.wait_for_timeout(300)
    know(browser, "h-ka", "h-ki", "h-ku", "h-ke", "h-ko")
    expect(page.get_by_text("2 of 26 rows known")).to_be_visible()
    route, old = late[0]
    route.fulfill(response=old)
    page.wait_for_timeout(300)
    expect(page.get_by_text("2 of 26 rows known")).to_be_visible()


def test_a_wrong_answer_explains_and_comes_back(open_page: OpenPage, browser: Browser) -> None:
    prefer(browser, length=10)
    page = open_page("#/kana/practise/read/h-na")
    sign = page.locator(".kn-face").inner_text()
    right = SIGNS[sign].romaji
    wrong = next(item for item in choices(page).all_inner_texts() if item != right)
    page.get_by_role("group", name="Answers").get_by_role("button", name=wrong, exact=True).click()
    result = page.locator(".kn-result")
    expect(result).to_contain_text("Not quite")
    expect(result).to_contain_text(f"{sign} is {right}")
    expect(result).to_contain_text(SIGNS[sign].aid)
    expect(choices(page).filter(has_text=wrong)).to_be_disabled()
    press(page, "View")
    expect(page.get_by_role("dialog").get_by_role("heading")).to_contain_text(sign)
    page.keyboard.press("Escape")
    press(page, "Next")
    again = 0
    for number in range(1, 10):
        again += solve(page) == sign
        press(page, "Finish" if number == 9 else "Next")
    assert again >= 1
    expect(page.get_by_role("heading", name="9 of 10 right")).to_be_visible()
    expect(page.get_by_role("button", name=f"{sign}, {right}")).to_be_visible()
    wait_for(lambda: state(browser)["mixups"] == [] or state(browser)["mixups"][0]["id"] == SIGNS[sign].id)


def test_answers_can_be_typed(open_page: OpenPage, browser: Browser) -> None:
    page = open_page("#/kana/practise/read/h-sa")
    press(page, "Type the answer")
    field = page.get_by_role("textbox", name="Type it in Latin letters")
    expect(field).to_be_focused()
    others = {"し": "si"}  # Another way to write it.
    for _ in range(6):
        sign = page.locator(".kn-face").inner_text()
        field.fill(f" {others.get(sign, SIGNS[sign].romaji).upper()} ")
        page.keyboard.press("Enter")
        expect(page.locator(".kn-result")).to_contain_text("Right")
        page.keyboard.press("Enter")
    assert state(browser)["prefs"]["typing"] is True
    field.fill("xyz")
    page.keyboard.press("Enter")
    expect(page.locator(".kn-result")).to_contain_text("Not quite")


def test_questions_with_keys_only(open_page: OpenPage) -> None:
    page = open_page("#/kana/practise/recall/h-ma")
    for _ in range(3):
        romaji = page.locator(".kn-face").inner_text()
        labels = choices(page).all_inner_texts()
        assert len(set(labels)) == 4
        page.keyboard.press(
            str(1 + next(index for index, sign in enumerate(labels) if SIGNS[sign].romaji == romaji))
        )
        expect(page.locator(".kn-result")).to_contain_text("Right")
        page.keyboard.press("Enter")


def test_the_same_sound_in_the_other_script(open_page: OpenPage, browser: Browser) -> None:
    prefer(browser, path="free", rows=["h-ka", "k-sa"], script="hk")
    page = open_page("#/kana/practise/match")
    for _ in range(4):
        kana = SIGNS[page.locator(".kn-face").inner_text()]
        expect(
            page.get_by_text(f"Which one is it in {'katakana' if kana.script == 'h' else 'hiragana'}?")
        ).to_be_visible()
        choices(page).filter(has_text=KANA[kana.twin].sign).click()
        expect(page.locator(".kn-result")).to_contain_text("Right")
        press(page, "Next")


def test_lookalikes_are_offered_together(open_page: OpenPage, browser: Browser) -> None:
    prefer(browser, script="k")
    page = open_page("#/kana/practise/pairs")
    for _ in range(5):
        romaji = page.locator(".kn-face").inner_text()
        offered = choices(page).all_inner_texts()
        assert any(set(offered) == set(signs.split()) for signs, _text in PAIRS), offered
        choices(page).filter(has_text=next(sign for sign in offered if SIGNS[sign].romaji == romaji)).click()
        expect(page.locator(".kn-result")).to_contain_text("Right")
        press(page, "Next")


def test_words_open_with_the_characters(open_page: OpenPage, browser: Browser) -> None:
    page = open_page("#/kana/training")
    page.get_by_role("button", name=re.compile("^Words Opens when")).click()
    expect(page.get_by_text("Opens when you know enough characters for five words.").last).to_be_visible()
    know(browser, *(f"h-{name}" for name in ("a", "i", "u", "e", "o", "ka", "ki", "ku", "ke", "ko")))
    page.get_by_role("button", name=re.compile("^Words Read real words")).click()
    readable = {word.kana: word for word in words()}
    word = readable[page.locator(".kn-face").inner_text()]
    assert set("".join(word.kana)) <= set("あいうえおかきくけこ")
    page.get_by_role("group", name="Answers").get_by_role("button", name=word.romaji, exact=True).click()
    expect(page.locator(".kn-result")).to_contain_text(word.meaning)


# --- Drawing ---


def test_a_character_is_drawn_with_the_mouse(open_page: OpenPage, browser: Browser) -> None:
    page = open_page("#/kana/practise/draw/h-ka")
    assert page.evaluate(CHECK_DESIGN) == []
    for _ in range(3):
        romaji = page.locator(".kn-face").inner_text()
        sign = KANA[f"h-{romaji}"].sign
        expect(page.get_by_text("Stroke 1 of")).to_be_visible()
        draw(page, sign)
        expect(page.locator(".kn-result")).to_contain_text(f"{sign} is {romaji}")
        expect(page.locator(".kn-result")).to_contain_text("Right")
        press(page, "Next")
    wait_for(lambda: all("draw" in known["skills"] for known in state(browser)["progress"].values()))


def test_drawing_helps_with_order_and_direction(open_page: OpenPage, browser: Browser) -> None:
    page = open_page("#/kana/chart")
    page.get_by_role("button", name=re.compile("^き, ki")).click()
    page.mouse.move(5, 5)
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("button", name="Try it").click()
    say = dialog.locator(".kn-say")
    draw(page, "き", stroke=3)
    expect(say).to_have_text("This stroke comes later. Another one is first.")
    draw(page, "き", stroke=0, backwards=True)
    expect(say).to_contain_text("start at the other end")
    expect(dialog.locator(".kn-below.help")).to_have_count(1)
    draw(page, "き")
    expect(say).to_have_text("Done.")
    wait_for(lambda: state(browser)["progress"].get("h-ki", {}).get("correct") == 0)


def test_every_stroke_of_every_character_is_recognised(open_page: OpenPage) -> None:
    page = open_page("#/kana/practise/draw/h-a")
    expect(page.locator(".kn-board")).to_be_visible()
    wrong = page.evaluate(
        """async signs => { const { strokesOf, pointsOf, judge } = await import('/addons/kana/glyph.js');
        const svg = (name, set) => { const e = document.createElementNS('http://www.w3.org/2000/svg', name); for (const k in set) e.setAttribute(k, set[k]); return e; };
        const wrong = [];
        for (const sign of signs) {
          const strokes = strokesOf(sign).map(stroke => pointsOf({ svg }, stroke));
          strokes.forEach((points, index) => {
            // A hand is never exact: a little shifted, and a little smaller.
            const hand = points.map(([x, y]) => [x * 0.95 + 6, y * 0.95 - 2]);
            if (judge(hand, strokes, index) !== 'right') wrong.push(`${sign} ${index + 1}`);
            if (judge([[5, 105], [104, 105]], strokes, index) === 'right') wrong.push(`${sign} ${index + 1} takes a line at the floor`);
          });
        }
        return wrong; }""",
        list(SIGNS),
    )
    assert wrong == []


def test_somebody_who_cannot_draw_chooses_the_strokes(open_page: OpenPage, browser: Browser) -> None:
    page = open_page("#/kana/practise/draw/h-ta")
    press(page, "Choose the strokes instead")
    romaji = page.locator(".kn-face").inner_text()
    expect(page.get_by_text(re.compile("^(Which stroke comes first|At which end)"))).to_be_visible()
    page.evaluate(
        """() => { while (!document.querySelector('.kn-result'))
          for (const letter of document.querySelectorAll('.kn-letters button:not(:disabled)')) letter.click(); }"""
    )
    expect(page.locator(".kn-result")).to_contain_text(KANA[f"h-{romaji}"].sign)


# --- Everything else ---


def test_the_strokes_are_shown_one_after_another(open_page: OpenPage) -> None:
    page = open_page("#/kana/learn/h-a")
    steps = page.get_by_text("3 of 3")
    expect(steps).to_be_visible()
    press(page, "One stroke less")
    expect(page.get_by_text("2 of 3")).to_be_visible()
    visible = "() => [...document.querySelectorAll('.kn-stroke')].filter(item => getComputedStyle(item).visibility === 'visible').length"
    assert page.evaluate(visible) == 2
    # This device asks for less movement, so nothing moves by itself.
    press(page, "Show how")
    assert page.evaluate(visible) == 3 and page.evaluate("document.getAnimations().length") == 0


def test_movement_ends_by_itself(open_page: OpenPage) -> None:
    page = open_page("#/kana/learn/h-ku", reduced_motion="no-preference")
    expect(page.locator(".kn-figure")).to_be_visible()
    moving = "() => document.getAnimations().filter(item => item.playState === 'running').length"
    wait_for(lambda: page.evaluate(moving) == 0, 15)
    press(page, "Show how")
    assert page.evaluate(moving) >= 1


def test_only_voices_of_this_device_speak(open_page: OpenPage) -> None:
    page = open_page("#/kana/training")
    page.context.add_init_script(speaking(local=True))
    page.reload()
    page.get_by_role("button", name=re.compile("^Listen Hear a sound")).click()
    wait_for(lambda: page.evaluate("said.length") == 1)
    ((voice, sign),) = page.evaluate("said")
    assert voice == "Voice"
    choices(page).filter(has_text=re.compile(f"^{sign}$")).click()
    expect(page.locator(".kn-result")).to_contain_text("Right")


@pytest.mark.parametrize(
    "voices",
    [None, speaking(local=False), speaking(local=True, begins=False)],
    ids=["none", "only online", "silent"],
)
def test_every_character_can_be_heard_without_a_voice(open_page: OpenPage, voices: str | None) -> None:
    page = open_page("#/kana/training")
    page.context.add_init_script(PLAYING)
    page.context.add_init_script(
        voices or "Object.defineProperty(window, 'speechSynthesis', { value: undefined })"
    )
    page.goto(re.sub("#.*", "#/kana/chart", page.url))
    page.reload()
    page.get_by_role("button", name=re.compile("^か, ka")).click()
    wait_for(lambda: page.evaluate("played.length") == 1)
    page.get_by_role("dialog").get_by_role("button", name="Say ka").click()
    wait_for(lambda: page.evaluate("played.length") == 2)
    assert min(page.evaluate("played")) > 0.2
    said = page.evaluate("window.said || []")
    assert said == ([["Voice", "か"]] if voices and "true" in voices and "false) words" in voices else []), (
        "asked once, and never again"
    )


def test_somebody_can_choose_the_voice_of_veil(open_page: OpenPage, filled: Application) -> None:
    filled.addons.addons["kana"].context.settings.set("voice", "The voice of Veil")
    page = open_page("#/kana/training")
    page.context.add_init_script(PLAYING)
    page.context.add_init_script(speaking(local=True))
    page.goto(re.sub("#.*", "#/kana/words/ai", page.url))
    page.reload()
    page.get_by_role("button", name="Say ai", exact=True).click()
    wait_for(lambda: page.evaluate("played.length") == 1)
    assert page.evaluate("said") == []


def test_a_browser_that_holds_the_sound_back_is_explained(open_page: OpenPage) -> None:
    page = open_page("#/kana/words/ai")
    page.evaluate(
        "HTMLMediaElement.prototype.play = () => Promise.reject(new DOMException('', 'NotAllowedError')); 0"
    )
    page.get_by_role("button", name="Say ai", exact=True).click()
    expect(page.get_by_text("Your browser holds the sound back")).to_be_visible()


def test_the_calculated_voice_says_everything_there_is(open_page: OpenPage) -> None:
    """Every character and every word gives a clean sound that is as long as it has beats, and no two characters are alike."""
    page = open_page("#/kana/training")
    found = page.evaluate("""async () => {
      const { speak, beats, wave, RATE } = await import('/addons/kana/synth.js');
      const content = await (await fetch('/api/addons/kana/content')).json();
      const look = text => {
        const sound = speak(text);
        let loud = 0, sum = 0, fine = true;
        for (const value of sound) { loud = Math.max(loud, Math.abs(value)); sum += value * value; fine &&= Number.isFinite(value); }
        return { text, beats: beats(text).filter(beat => beat[0] !== ' ').length, seconds: sound.length / RATE, loud, mean: Math.sqrt(sum / sound.length), fine };
      };
      const header = new TextDecoder('latin1').decode(wave('か').slice(0, 12));
      const signs = content.kana.map(kana => [kana.romaji, String(speak(kana.sign).filter((_, at) => at % 50 === 0))]);
      const all = [...content.kana.map(kana => kana.sign), ...[...content.words, ...content.loanwords, ...content.phrases, ...content.contrasts.flat()].map(item => item.sound || item.kana)];
      const begin = performance.now();
      const looked = all.map(look);
      return { looked, signs, header, took: (performance.now() - begin) / all.length, nothing: [speak('').length, speak('abc 1').length], long: speak('あ'.repeat(5000)).length / RATE };
    }""")
    for item in found["looked"]:
        assert item["fine"] and 0.75 < item["loud"] <= 0.81 and item["mean"] > 0.04, item
        assert 0.09 * item["beats"] < item["seconds"] < 0.4 * item["beats"] + 0.4, item
    by_name: dict[str, set[str]] = {}
    for name, sound in found["signs"]:
        by_name.setdefault(sound, set()).add(name)
    # Most people in Japan say ヴァ like バ.
    alike = [names for names in by_name.values() if len(names) > 1]
    assert sorted(map(sorted, alike)) == [["ba", "va"], ["bu", "vu"]]
    assert found["header"].startswith("RIFF") and found["header"].endswith("WAVE")
    assert found["nothing"] == [0, 0] and found["long"] < 30 and found["took"] < 100
    lengths = {item["text"]: item["beats"] for item in found["looked"]}
    assert (
        lengths["きゃ"],
        lengths["きって"],
        lengths["おばあさん"],
        lengths["とうきょう"],
        lengths["ファン"],
    ) == (1, 3, 5, 4, 2)


def test_own_choice_of_rows(open_page: OpenPage, browser: Browser) -> None:
    page = open_page("#/kana/training")
    press(page, "My choice")
    page.get_by_role("button", name="か き く け こ").click()
    expect(page.get_by_text("10 characters")).to_be_visible()
    expect(page.get_by_role("button", name="か き く け こ")).to_be_focused()
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="All", exact=True).first.click()
    expect(page.get_by_text("46 characters")).to_be_visible()
    press(page, "None")
    page.reload()
    expect(page.get_by_role("button", name="My choice")).to_have_attribute("aria-pressed", "true")


def test_the_chart_shows_what_is_known(open_page: OpenPage, browser: Browser) -> None:
    know(browser, "h-a")
    know(browser, "h-i", times=1)
    page = open_page("#/kana/chart")
    expect(page.get_by_role("button", name="あ, a. Known")).to_be_visible()
    expect(page.get_by_role("button", name="い, i. Learning")).to_be_visible()
    press(page, "Side by side")
    expect(page.get_by_role("button", name="あ ア, a. Not practised yet")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    press(page, "Katakana")
    expect(page.get_by_role("button", name=re.compile("^ファ, fa"))).to_be_visible()
    page.get_by_role("button", name=re.compile("^シ, shi")).click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("The short lines of シ lie flat")
    assert page.evaluate(CHECK_DESIGN) == []
    dialog.get_by_role("button", name="ツ, tsu").click()
    expect(page.get_by_role("dialog").get_by_role("heading")).to_have_text("ツ · tsu")
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_have_count(0)


def test_words_are_found_and_hidden(open_page: OpenPage, browser: Browser) -> None:
    page = open_page("#/kana/words", **PHONE)
    page.get_by_role("searchbox", name="Search words").fill("cherry")
    expect(page.locator(".kn-words li")).to_have_count(1)
    page.locator("label").filter(has_text="Hide the answers").click()
    expect(page.locator(".kn-words")).not_to_contain_text("sakura")
    press(page, "Show")
    expect(page.locator(".kn-words")).to_contain_text("sakura")
    assert page.evaluate(CHECK_DESIGN) == []
    page.locator("label").filter(has_text="Only what I can read").click()
    expect(page.get_by_text("No word matches.")).to_be_visible()


def test_characters_go_to_cards_and_only_once(open_page: OpenPage, browser: Browser) -> None:
    page = open_page("#/kana/training")
    press(page, "Practise in Cards")
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("button", name=re.compile("^My weakest"))).to_be_disabled()
    assert page.evaluate(CHECK_DESIGN) == []
    dialog.get_by_role("button", name=re.compile("^All hiragana")).click()
    dialog.get_by_role("button", name="Add to Cards").click()
    expect(dialog.get_by_text("Done: 104 new.")).to_be_visible(timeout=30_000)
    dialog.get_by_role("button", name="Open Cards").click()
    page.get_by_role("button", name=re.compile("^Learn Kana, Hiragana")).click()
    expect(page.locator(".cd-face")).to_contain_text("あ")
    press(page, "Show answer")
    expect(page.locator(".cd-face")).to_contain_text("antenna")
    shown = page.locator(".cd-face img")
    wait_for(lambda: shown.evaluate("image => image.naturalWidth") == 320)
    page.goto(re.sub("#.*", "#/kana/training", page.url))
    press(page, "Practise in Cards")
    page.get_by_role("dialog").get_by_role("button", name="Add to Cards").click()
    expect(page.get_by_text("Done: 5 were up to date already.")).to_be_visible()


def test_everything_works_with_a_gamepad(open_page: OpenPage, browser: Browser) -> None:
    prefer(browser, length=10)
    page = open_page("#/kana/training")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.get_by_text("0 of 26 rows known")).to_be_visible()
    pad = Pad(page)
    pad.press("DOWN")
    pad.walk_to("Start")
    pad.press("A")
    for name in ("あ", "い", "う", "え", "お"):
        expect(page.get_by_role("img", name=re.compile(f"^{name}"))).to_be_visible()
        assert pad.focused() in {"Next", "Practise this row"}
        pad.press("A")
    expect(page.get_by_text("How does it sound?")).to_be_visible()
    romaji = SIGNS[page.locator(".kn-face").inner_text()].romaji
    pad.walk_to(romaji)
    pad.press("A")
    expect(page.locator(".kn-result")).to_contain_text("Right")
    expect(page.locator(".prompts")).to_contain_text("Next")
    pad.press("A")
    expect(page.get_by_text("2 of 10")).to_be_visible()
    pad.press("B")
    expect(page.get_by_text("0 of 26 rows known")).to_be_visible()
    pad.walk_to("Write")
    pad.press("A")
    # Nobody can draw with a gamepad, so it asks for the order of the strokes.
    expect(page.locator(".kn-letters button").first).to_be_focused()
    pad.press("B")
    pad.walk_to("Characters")
    pad.press("A")
    pad.go_to("あ", ("DOWN",))
    pad.press("A")
    expect(page.get_by_role("dialog")).to_be_visible()
    pad.press("B")
    expect(page.get_by_role("dialog")).to_have_count(0)
    assert "あ" in pad.focused()


# --- Review, sounds, sentences and typing ---


def all_known(browser: Browser, script: str = "h") -> None:
    know(browser, *(kana.id for kana in KANA.values() if kana.script in script))


def test_a_review_asks_what_waits_and_ends(
    open_page: OpenPage, browser: Browser, filled: Application
) -> None:
    know(browser, "h-a", "h-i", "h-u")
    page = open_page("#/kana/training", **PHONE)
    page.context.add_init_script(PLAYING)
    page.reload()
    expect(
        page.get_by_text(re.compile("Nothing waits. The next one comes back (today|tomorrow) at"))
    ).to_be_visible()
    filled.database.write("UPDATE kana_reviews SET due = 1000 WHERE id != 'h-u'")
    page.reload()
    expect(page.get_by_text("2 characters should come back now.")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    press(page, "Begin the review")
    # The first one goes wrong and comes once more at the end. Each is asked in another way.
    for right, wanted in ((False, "あ"), (True, "い"), (True, "a")):
        expect(choices(page).first).to_be_enabled()
        labels = [label.strip() for label in choices(page).all_inner_texts()]
        at = labels.index(wanted)
        choices(page).nth(at if right else (at + 1) % 4).click()
        expect(page.locator(".kn-result")).to_contain_text("Right" if right else "Not quite")
        page.locator(".kn-result").get_by_role("button", name=re.compile("Next|Finish")).click()
    expect(page.get_by_role("heading", name=re.compile("^2 of 3 right"))).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []


@pytest.mark.parametrize("mode", ["marks", "joined", "length", "loan"])
def test_sounds_are_practised_by_ear_and_eye(open_page: OpenPage, browser: Browser, mode: str) -> None:
    all_known(browser, "hk")
    page = open_page("#/kana/training")
    page.context.add_init_script(PLAYING)
    page.goto(re.sub("#.*", f"#/kana/practise/{mode}", page.url))
    page.reload()
    days = {word.kana: word for word in loanwords()}
    for _ in range(4):
        expect(choices(page).first).to_be_enabled()
        labels = [label.strip() for label in choices(page).all_inner_texts()]
        assert len(labels) == (2 if mode == "length" else 4) and len(set(labels)) == len(labels)
        assert page.evaluate(CHECK_DESIGN) == []
        shown = page.locator(".kn-face").first.inner_text().strip()
        if mode == "loan":
            choices(page).nth(labels.index(days[shown].meaning)).click()
            expect(page.locator(".kn-result")).to_contain_text("Right")
        else:
            if shown not in SIGNS:
                wait_for(lambda: page.evaluate("played.length") > 0)
            choices(page).first.click()
            expect(page.locator(".kn-result")).to_be_visible()
        assert page.evaluate(CHECK_DESIGN) == []
        page.locator(".kn-result").get_by_role("button", name="Next").click()
    if mode == "length":
        assert set(labels) in [{word.kana for word in pair} for pair in contrasts()]


def test_sentences_open_with_the_characters(open_page: OpenPage, browser: Browser) -> None:
    page = open_page("#/kana/reading", **PHONE)
    expect(page.get_by_role("heading", name="Your first sentence is close")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    all_known(browser)
    page.reload()
    sentence = page.locator(".kn-face")
    known = {phrase.kana: phrase for phrase in phrases()}
    now = known[sentence.inner_text()]
    assert all(part.startswith("h-") for part in now.parts)
    expect(page.get_by_text(now.meaning, exact=True)).to_be_visible()
    for name in ("Show the Latin letters", "Show the meaning"):
        page.locator("label").filter(has_text=name).click()
    expect(page.get_by_text(now.meaning, exact=True)).to_be_hidden()
    expect(page.get_by_text(now.romaji, exact=True)).to_be_hidden()
    assert page.evaluate(CHECK_DESIGN) == []
    press(page, "Show the answer")
    expect(page.get_by_text(now.meaning, exact=True)).to_be_visible()
    press(page, "I could read it")
    expect(sentence).not_to_have_text(now.kana)
    wait_for(lambda: state(browser)["progress"][now.parts[0]]["seen"] >= 3)
    page.locator("label").filter(has_text="Only characters that I know").click()
    expect(page.get_by_text(f"{len(known)} sentences")).to_be_visible()


@pytest.mark.parametrize(
    ("word", "typed", "fits"),
    [("きって", "kitte", True), ("ほんや", "honnya", True), ("ほんや", "hon'ya", True), ("ほんや", "honya", False), ("さんぽ", "sanpo", True), ("しゃしん", "syasinn", True),
     ("しゃしん", "shashin", True), ("コーヒー", "ko-hi-", True), ("コーヒー", "koohii", True), ("ちょっと", "chotto", True), ("ねこ", "ねこ", True), ("ねこ", "nako", False),
     ("マッチ", "macchi", True), ("マッチ", "matchi", True), ("そんな", "sonna", False), ("そんな", "sonnna", True)],
)  # fmt: skip
def test_every_usual_way_to_type_counts(open_page: OpenPage, word: str, typed: str, fits: bool) -> None:
    page = open_page("#/kana/training")
    found = page.evaluate("""async ([word, typed]) => {
      const { cut, follow } = await import('/addons/kana/typing.js');
      const { kana } = await (await fetch('/api/addons/kana/content')).json();
      const signs = new Map(kana.map(one => [one.sign, one.answers]));
      const parts = cut(word, signs);
      const steps = [...typed].map((_, at) => follow(typed.slice(0, at + 1), parts, signs));
      return { every: steps.every(step => step.fits), complete: steps.at(-1).done === parts.length && !steps.at(-1).rest };
    }""", [word, typed])  # fmt: skip
    assert (found["every"] and found["complete"]) is fits


def test_words_are_typed_as_on_a_japanese_keyboard(open_page: OpenPage, browser: Browser) -> None:
    page = open_page("#/kana/speed", **PHONE)
    field = page.get_by_label("Type it in Latin letters")
    known = {word.kana: word for word in words()}
    for number in range(10):
        expect(page.get_by_text(f"{number + 1} of 10")).to_be_visible()
        word = known[page.locator(".kn-typed").inner_text().replace("\n", "")]
        if not number:
            field.press_sequentially("q")
            expect(page.get_by_text("Not that letter.")).to_be_visible()
            expect(field).to_have_value("")
            assert page.evaluate(CHECK_DESIGN) == []
        if "ん" in word.kana:
            field.fill(word.kana)  # With the keyboard of somebody who has a Japanese one.
        else:
            field.press_sequentially(word.romaji)
    expect(page.get_by_text("1 letter was wrong.")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    wait_for(lambda: state(browser)["speed"]["best"] > 0)
    press(page, "One more round")
    expect(page.get_by_text("1 of 10")).to_be_visible()


def test_the_weakest_stay_in_cards_after_each_round(open_page: OpenPage, browser: Browser) -> None:
    prefer(browser, length=10, keep=True)
    page = open_page("#/kana/practise/read")
    for _ in range(10):
        shown = SIGNS[page.locator(".kn-face").inner_text()]
        choices(page).filter(has_not_text=re.compile(f"^{shown.romaji}$")).first.click()
        page.locator(".kn-result").get_by_role("button", name=re.compile("Next|Finish")).click()
    expect(page.get_by_text("Your weakest characters are in Cards, too.")).to_be_visible()
    assert [deck["name"] for deck in browser.get("/api/addons/cards/overview").json["decks"]].count(
        "Kana::Weakest"
    ) == 1


def test_new_pages_with_a_gamepad(open_page: OpenPage, browser: Browser) -> None:
    all_known(browser)
    page = open_page("#/kana/training")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.get_by_role("heading", name="Words and sentences")).to_be_visible()
    pad = Pad(page)
    pad.walk_to("Read short sentences")
    pad.press("A")
    expect(page.get_by_role("heading", name="Read sentences")).to_be_visible()
    pad.walk_to("Not yet")
    pad.press("A")
    pad.press("B")
    expect(page.get_by_role("heading", name="Kana", exact=True)).to_be_visible()
    pad.walk_to("Type words in Latin letters")
    pad.press("A")
    field = page.get_by_label("Type it in Latin letters")
    expect(field).to_be_focused()
    word = page.locator(".kn-hint").inner_text()
    pad.press("A")
    pad.type(word[0])
    expect(field).to_have_value(word[0])
