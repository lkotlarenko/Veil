# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The learning path of Kana in a real browser: whole lessons of every kind, jumping ahead, and the pages to look things up."""

from __future__ import annotations

import os
import re
from collections import defaultdict
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad
from tests.helpers import Browser
from tests.looks import CHECK_STRUCTURE
from tests.test_ui_gallery import DESKTOP, PHONE, dialog, expect, press
from tests.test_ui_kana import speaking
from veil.addons.kana import grammar, material, path, vocabulary
from veil.addons.kana.content import KANA, romaji
from veil.app import Application

API = "/api/addons/kana"


def look(page: Any, name: str) -> None:
    if folder := os.environ.get("VEIL_SCREENS"):
        page.wait_for_timeout(300)
        page.screenshot(path=Path(folder) / f"{name}.png", full_page=True)
    assert page.evaluate(CHECK_DESIGN) == [], name
    assert page.evaluate(CHECK_STRUCTURE) == [], name


def with_readings(ruby: str) -> str:
    """What a page holds: each kanji with its reading right behind it."""
    return re.sub(r"\[(.*?)\]", r"\1", ruby)


@cache
def answers() -> dict[str, set[str]]:
    """What is right for everything that a question can show."""
    found: dict[str, set[str]] = defaultdict(set)
    for kana in KANA.values():
        found[kana.sign].add(kana.romaji)
        found[kana.romaji].add(kana.sign)
    for word in vocabulary.entries().values():
        found[with_readings(word.ruby)] |= {word.meaning, romaji(word.reading)}
        found[word.meaning].add(with_readings(word.ruby))
        found[word.text].add(word.reading)
    for one in vocabulary.all_kanji().values():
        found[one.sign].add(one.meaning)
        found[one.meaning].add(one.sign)
    for sentence in grammar.sentences().values():
        found[with_readings("".join(sentence.pieces))].add(sentence.meaning)
        found[sentence.meaning].add(with_readings(sentence.pieces[sentence.gap]))
    for sound in (*material.loanwords(), *(word for pair in material.contrasts() for word in pair)):
        found[sound.kana] |= {sound.meaning, sound.romaji}
        found[sound.meaning].add(sound.kana)
    return found


@cache
def typed() -> dict[str, str]:
    """How everything is written in Latin letters."""
    words = {word.text: romaji(word.reading) for word in vocabulary.entries().values()}
    sounds = (*material.loanwords(), *(word for pair in material.contrasts() for word in pair))
    return {kana.sign: kana.romaji for kana in KANA.values()} | {word.kana: word.romaji for word in sounds} | words  # fmt: skip


def solve(page: Any) -> str:
    """Do what one step asks for, and return which kind it was."""
    place = page.locator(".kn-question")
    expect(
        place.locator(".kn-ask, .kn-board").or_(place.get_by_role("button", name="Got it")).first
    ).to_be_visible()
    if place.get_by_role("button", name="Got it").count():
        press(page, "Got it")
        return "new"
    if place.get_by_role("button", name="I cannot listen now").count():
        press(page, "I cannot listen now")
    if place.locator(".kn-board").count():
        press(page, "Show me")
        kind = "draw"
    elif place.locator(".kn-tile-piece").count():
        meaning = place.locator(".kn-hint").inner_text()
        sentence = next(one for one in grammar.sentences().values() if one.meaning == meaning)
        for piece in sentence.pieces:
            place.get_by_role("group", name="Pieces that are left").locator("button").filter(has_text=re.compile(f"^{re.escape(with_readings(piece))}$")).first.click()  # fmt: skip
        press(page, "Check")
        kind = "order"
    else:
        face = place.locator(".kn-face").first.text_content().strip()
        kind = "gap" if "＿" in face else "choose"
        right = answers()[place.locator(".kn-ask > p").first.inner_text() if kind == "gap" else face]
        if place.locator("input").count():
            place.locator("input").fill(typed()[face])
            page.keyboard.press("Enter")
            kind = "type"
        else:
            options = place.get_by_role("group", name="Answers").locator("button")
            shown = options.all_text_contents()
            at = next((at for at, text in enumerate(shown) if text in right), -1)
            assert at >= 0, (face, right, shown)
            page.keyboard.press(str(at + 1))
    expect(place.locator(".kn-result")).to_contain_text("Not quite" if kind == "draw" else "Right")
    return kind


def forward(page: Any) -> None:
    go = page.locator(".kn-result").get_by_role("button", name=re.compile("Next|Finish"))
    last = go.inner_text() == "Finish"
    go.click()
    if last:
        expect(page.locator(".kn-question h2")).to_be_visible()


def open_all(browser: Browser) -> None:
    assert browser.post(f"{API}/open", {"unit": "n1"}).status == 200


@pytest.mark.parametrize(("size", "name"), [(DESKTOP, "desktop"), (PHONE, "phone")], ids=["desktop", "phone"])
def test_the_first_lesson(open_page: OpenPage, browser: Browser, size: Any, name: str) -> None:
    page = open_page("#/kana", **size)
    expect(page.get_by_role("heading", name="あ to お")).to_be_visible()
    look(page, f"kana-path-{name}")
    press(page, "Start here")
    expect(page.get_by_role("heading", name="あ to お")).to_be_visible()
    look(page, f"kana-new-{name}")
    kinds = []
    while not page.get_by_role("heading", name="Well done").count():
        kinds.append(solve(page))
        if kinds[-1] != "new":
            if kinds.count(kinds[-1]) == 1:
                look(page, f"kana-{kinds[-1]}-{name}")
            forward(page)
        assert len(kinds) < 40
    assert kinds.count("new") == 5 and {"choose", "draw", "type"} <= set(kinds)
    expect(page.get_by_role("button", name="Next: か to こ")).to_be_focused()
    look(page, f"kana-end-{name}")
    press(page, "Back to the path")
    expect(page.get_by_role("button", name="あ to お. Completed")).to_be_visible()
    expect(page.get_by_role("button", name="か to こ. Available")).to_be_visible()
    expect(page.get_by_text("One day in a row")).to_be_visible()
    page.get_by_role("button", name="さ to そ. Locked").click()
    expect(page.get_by_text("This lesson opens after the ones before it")).to_be_visible()


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
@pytest.mark.parametrize(
    ("lesson", "kinds"),
    [("rhythm-pairs-1", {"choose"}), ("daily-words-1", {"choose", "type"}), ("katakana-loan-1", {"choose", "type"}), ("daily-phrases-2", {"choose", "order"}),
     ("grammar-grammar-2", {"gap", "order"}), ("n5-kanji-3", {"choose"}), ("n1-kanji-1", {"choose"}), ("n1-words-5", {"choose", "type"}), ("n1-grammar-2", {"gap", "order"}),
     ("n4-text-umbrella", {"choose", "order"}), ("n1-text-silence", {"choose", "order"})],
)  # fmt: skip
def test_every_kind_of_lesson(
    open_page: OpenPage, browser: Browser, lesson: str, kinds: set[str], size: Any
) -> None:
    open_all(browser)
    page = open_page(f"#/kana/lesson/{lesson}", **size)
    done: list[str] = []
    while not page.get_by_role("heading", name="Well done").count():
        done.append(solve(page))
        if done.count(done[-1]) == 1:
            look(page, f"kana-{lesson}-{done[-1]}-{'phone' if size is PHONE else 'desktop'}")
        if done[-1] != "new":
            forward(page)
        assert len(done) < 60
    assert set(done) - {"new"} == kinds
    expect(page.locator(".kn-question")).to_contain_text("100 % right at the first try")
    assert browser.get(f"{API}/state").json["walk"]["lessons"][lesson] == "done"


def test_a_wrong_answer_comes_back(open_page: OpenPage, browser: Browser) -> None:
    open_all(browser)
    page = open_page("#/kana/lesson/grammar-grammar-1", **DESKTOP)
    press(page, "Got it")
    meaning = page.locator(".kn-ask > p").first.inner_text()
    right = answers()[meaning]
    options = page.get_by_role("group", name="Answers").locator("button")
    options.nth(next(at for at, text in enumerate(options.all_text_contents()) if text not in right)).click()
    expect(page.locator(".kn-result.wrong")).to_contain_text(meaning)
    forward(page)
    last = ""
    while not page.get_by_role("heading", name="Well done").count():
        if page.locator(".kn-ask > p").count():
            last = page.locator(".kn-ask > p").first.inner_text()
        if solve(page) != "new":
            forward(page)
    assert last == meaning
    expect(page.locator(".kn-question")).to_contain_text("% right at the first try")
    assert "100 %" not in page.locator(".kn-question").inner_text()


def test_lessons_can_be_heard(open_page: OpenPage, browser: Browser) -> None:
    open_all(browser)
    page = open_page("#/kana")
    page.context.add_init_script(speaking(local=True))
    page.goto(re.sub("#.*", "#/kana/lesson/rhythm-pairs-1", page.url))
    page.reload()
    words = path.lessons()["rhythm-pairs-1"].items[:4]
    for word in words:
        expect(page.locator(".kn-face")).to_have_text(word)
        assert page.evaluate("() => said.at(-1)") == ["Voice", word]
        press(page, "Got it")
    expect(page.get_by_text("What do you hear?")).to_be_visible()
    page.get_by_role("group", name="Answers").get_by_role("button", name=page.evaluate("() => said.at(-1)[1]"), exact=True).click()  # fmt: skip
    expect(page.locator(".kn-result")).to_contain_text("Right")


def test_somebody_who_knows_more_jumps_ahead(open_page: OpenPage, browser: Browser) -> None:
    page = open_page("#/kana", **PHONE)
    page.get_by_role("button", name=re.compile("Dakuten, Yōon and Rhythm")).click()
    press(page, "Jump ahead to this unit")
    look(page, "kana-jump")
    dialog(page).get_by_role("button", name="Take a short test").click()
    expect(page.get_by_text("1 of 15")).to_be_visible()
    for at in range(15):
        if at in {0, 1}:  # Two slips are allowed.
            if page.get_by_role("button", name="Show me").count():
                press(page, "Show me")
            elif page.locator(".kn-question input").count():
                page.locator(".kn-question input").fill("zzz")
                page.keyboard.press("Enter")
            else:
                page.get_by_role("group", name="Answers").locator("button").first.click()
        elif page.locator(".kn-board").count():
            page.goto(re.sub("#.*", "#/kana", page.url))
            return  # Nobody draws in this test. The other rounds of it go on.
        else:
            solve(page)
        forward(page)
    expect(page.get_by_role("heading", name=re.compile("Checkpoint passed|Not there yet"))).to_be_visible()
    look(page, "kana-checkpoint")


def test_a_unit_opens_without_a_test(open_page: OpenPage, browser: Browser) -> None:
    page = open_page("#/kana", **DESKTOP)
    page.get_by_role("button", name=re.compile("Kanji and Reading: N4")).click()
    page.get_by_role("button", name="Jump ahead to this unit").last.click()
    dialog(page).get_by_role("button", name="Open it without a test").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(page.get_by_text("Unit 7: Kanji and Reading: N4")).to_be_visible()
    expect(page.get_by_role("button", name="Start here")).to_be_focused()
    look(page, "kana-path-n4")


def test_news_from_elsewhere_do_not_take_the_focus_away(open_page: OpenPage, browser: Browser) -> None:
    page = open_page("#/kana", **DESKTOP)
    for name in ("Start here", re.compile("Kanji and Reading: N4")):
        place = page.get_by_role("button", name=name)
        place.focus()
        place.evaluate("element => { element.dataset.old = '1'; }")
        assert (
            browser.post(f"{API}/prefs", {"prefs": {"goal": 60 if name == "Start here" else 15}}).status
            == 200
        )
        expect(page.locator("[data-old]")).to_have_count(0)  # The page was drawn again.
        expect(place).to_be_focused()


def test_a_review_of_the_path(open_page: OpenPage, browser: Browser, veil: Application) -> None:
    things = [{"id": one, "right": True} for one in ("w:会社", "j:会", "s:今日は暑いです", "x:カメラ")]
    assert browser.post(f"{API}/lesson", {"lesson": "review", "answers": things, "kana": []}).status == 200
    veil.database.write("UPDATE kana_things SET due = 0")
    page = open_page("#/kana", **DESKTOP)
    expect(page.get_by_text("4 things wait.")).to_be_visible()
    press(page, "Begin the review")
    for _ in things:
        solve(page)
        forward(page)
    expect(page.get_by_role("heading", name="Well done")).to_be_visible()
    assert browser.get(f"{API}/state").json["walk"]["due"] == []


def test_a_lesson_with_a_gamepad(open_page: OpenPage, browser: Browser) -> None:
    open_all(browser)
    page = open_page("#/kana")
    page.context.add_init_script(FAKE_PAD)
    page.goto(re.sub("#.*", "#/kana/lesson/grammar-grammar-2", page.url))
    page.reload()
    pad = Pad(page)
    expect(page.get_by_role("button", name="Got it")).to_be_focused()
    pad.press("A")
    for _ in range(2):
        right = answers()[page.locator(".kn-ask > p").first.inner_text()]
        options = page.get_by_role("group", name="Answers").locator("button").all_text_contents()
        pad.walk_to(next(text for text in options if text in right))
        pad.press("A")
        expect(page.locator(".kn-result")).to_contain_text("Right")
        pad.press("A")
    pad.press("B")
    expect(page.get_by_role("group", name="Parts of Kana")).to_be_visible()


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_words_and_kanji_are_looked_up(open_page: OpenPage, size: Any) -> None:
    name = "phone" if size is PHONE else "desktop"
    page = open_page("#/kana/library", **size)
    expect(page.get_by_text("112 words")).to_be_visible()
    look(page, f"kana-library-{name}")
    page.get_by_role("group", name="Level").get_by_role("button", name="N4").click()
    page.get_by_role("group", name="What to show").get_by_role("button", name="Kanji").click()
    expect(page.get_by_text("40 kanji")).to_be_visible()
    look(page, f"kana-kanji-{name}")
    page.get_by_role("button", name=re.compile("^会")).click()
    expect(dialog(page)).to_contain_text("カイ")
    look(page, f"kana-kanji-open-{name}")
    dialog(page).locator("button.kn-chip").first.click()
    expect(dialog(page)).to_contain_text("company")
    look(page, f"kana-word-open-{name}")
    page.keyboard.press("Escape")
    page.get_by_role("searchbox").fill("tradition")
    page.get_by_role("group", name="What to show").get_by_role("button", name="Words").click()
    expect(page.locator(".kn-entry")).to_have_count(1)
    press(page, "Add to Cards")
    expect(page.get_by_text("1 new card in Cards.")).to_be_visible()
    page.get_by_role("group", name="What to show").get_by_role("button", name="Sentences").click()
    look(page, f"kana-sentences-{name}")


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_grammar_can_be_tried_out(open_page: OpenPage, browser: Browser, size: Any) -> None:
    name = "phone" if size is PHONE else "desktop"
    page = open_page("#/kana/grammar", **size)
    page.get_by_text("は: what it is about").click()
    expect(page.get_by_text("It is hot today.")).to_be_visible()
    page.get_by_role("group", name="Choose a word").get_by_role("button", name="飲む").click()
    expect(page.locator(".kn-forms")).to_contain_text("nonde")
    look(page, f"kana-grammar-{name}")
    page.get_by_role("group", name="Answers").locator("button").first.click()
    expect(page.locator(".kn-result")).to_be_visible()
    press(page, "Next")
    expect(page.locator(".kn-result")).to_have_count(0)
    press(page, "Practise the rules of N5")
    solve(page)
    forward(page)
    expect(page.get_by_text("2 of 15")).to_be_visible()
    press(page, "Back")
    expect(page.get_by_text("は: what it is about")).to_be_visible()


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_texts_hide_what_is_not_needed(open_page: OpenPage, browser: Browser, size: Any) -> None:
    name = "phone" if size is PHONE else "desktop"
    page = open_page("#/kana/texts", **size)
    expect(page.get_by_role("button", name=re.compile("My morning"))).to_be_visible()
    look(page, f"kana-texts-{name}")
    page.get_by_role("button", name=re.compile("My morning")).click()
    expect(page.locator("rt").first).to_be_visible()
    look(page, f"kana-text-{name}")
    for label, part in (("Show the readings", "rt"), ("Show the Latin letters", ".kn-latin"), ("Show the translation", ".kn-translation")):  # fmt: skip
        page.get_by_role("switch", name=label).click()
        expect(page.locator(part).first).to_be_hidden()
    look(page, f"kana-text-bare-{name}")
    assert browser.get(f"{API}/state").json["prefs"]["furigana"] is False
    press(page, "Back")
    expect(page.get_by_role("button", name=re.compile("My morning"))).to_be_visible()
