# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The learning path of Kana: its content, how lessons open, points, reviews and checkpoints."""

from __future__ import annotations

import re
import time
from datetime import date
from typing import Any

import pytest

from tests.helpers import Browser
from veil.addons.kana import conjugation, grammar, path, vocabulary
from veil.addons.kana.addon import KanaAddon
from veil.app import Application
from veil.core.finding import Query

API = "/api/addons/kana"
READINGS = re.compile(r"^[ぁ-ゖァ-ヺー]+$")
BARE = re.compile(r"[一-龯々](?![一-龯々]*\[)")


@pytest.fixture
def kana(veil: Application) -> KanaAddon:
    addon = veil.addons.addons["kana"]
    assert isinstance(addon, KanaAddon)
    return addon


def walk(browser: Browser) -> dict[str, Any]:
    found = browser.get(f"{API}/state").json["walk"]
    assert isinstance(found, dict)
    return found


def finish(browser: Browser, lesson: str, *things: str, right: bool = True, wrong: int = 0) -> Any:
    answers = [{"id": thing, "right": right and at >= wrong} for at, thing in enumerate(things)]
    return browser.post(f"{API}/lesson", {"lesson": lesson, "answers": answers, "kana": []})


def learn(browser: Browser, lesson: str, *, right: bool = True) -> Any:
    signs = path.lessons()[lesson].items
    return browser.post(f"{API}/lesson", {"lesson": lesson, "answers": [], "kana": [{"id": sign, "skill": "read", "right": right} for sign in signs]})  # fmt: skip


# --- Content ---


def test_every_level_has_kanji_and_a_word_for_each() -> None:
    for level in vocabulary.LEVELS:
        kanji, words = vocabulary.kanji_of(level), vocabulary.words_of(level)
        assert len(kanji) == len(words) == 40
        for one, word in zip(kanji, words, strict=True):
            assert one.sign in word.text and (one.on or one.kun) and one.radical_name, one.sign
            assert all(READINGS.match(reading) for reading in (*one.on, *one.kun)), one.sign
    assert len(vocabulary.all_kanji()) == 200, "nothing is taught twice"


def test_all_words_can_be_read_aloud() -> None:
    for word in vocabulary.entries().values():
        assert not BARE.search(word.ruby), word.ruby
        assert READINGS.match(word.reading) and READINGS.match(word.sound) and word.romaji.isascii(), word


def test_all_sentences_can_be_read_aloud_and_have_one_answer() -> None:
    for sentence in grammar.sentences().values():
        assert not any(BARE.search(piece) for piece in (*sentence.pieces, *sentence.wrong)), sentence.text
        assert READINGS.match(sentence.sound) and sentence.romaji.isascii(), sentence.text
        assert len(sentence.pieces) >= 2
        if sentence.wrong:
            assert len(sentence.wrong) == 3 == len(set(sentence.wrong)), sentence.text
            assert sentence.pieces[sentence.gap] not in sentence.wrong, sentence.text
    assert all(grammar.sentences()[one].gap >= 0 for point in grammar.points() for one in point.sentences)


def test_particles_are_said_as_they_are_spoken() -> None:
    found = grammar.sentences()["s:今日は暑いです"]
    assert found.sound == "きょうわあついです" and found.romaji == "kyou wa atsui desu"


@pytest.mark.parametrize(
    ("word", "form", "wanted"),
    [("書く", "te", "かいて"), ("行く", "te", "いって"), ("行く", "past", "いった"), ("泳ぐ", "past", "およいだ"), ("話す", "can", "はなせる"),
     ("待つ", "not", "またない"), ("飲む", "te", "のんで"), ("買う", "not", "かわない"), ("買う", "let", "かおう"), ("帰る", "te", "かえって"),
     ("食べる", "can", "たべられる"), ("見る", "let", "みよう"), ("する", "can", "できる"), ("する", "make", "させる"), ("来る", "not", "こない"),
     ("来る", "polite", "きます"), ("来る", "if", "くれば"), ("高い", "not", "たかくない"), ("いい", "past", "よかった"), ("静か", "not-past", "しずかじゃなかった")],
)  # fmt: skip
def test_words_change_by_the_rules(word: str, form: str, wanted: str) -> None:
    found = next(one for one in conjugation.table() if one["id"] == word)
    assert found["forms"][form]["reading"] == wanted


def test_the_path_is_complete() -> None:
    assert [unit.id for unit in path.units()] == ["hiragana", "rhythm", "katakana", "daily", "grammar", "n5", "n4", "n3", "n2", "n1"]  # fmt: skip
    assert len(path.lessons()) == sum(len(unit.lessons) for unit in path.units()), (
        "every lesson has a name of its own"
    )
    taught = {item for lesson in path.lessons().values() for item in lesson.items}
    assert taught >= {*vocabulary.entries(), *vocabulary.all_kanji(), *(point.id for point in grammar.points()), *(text.id for text in grammar.texts())}  # fmt: skip
    for unit in path.units():
        assert unit.lessons[-1].kind == path.CHECK
        assert all(len(lesson.items) <= 15 for lesson in unit.lessons[:-1]), "a lesson takes a few minutes"


# --- Lessons ---


def test_one_lesson_opens_the_next(browser: Browser) -> None:
    first, second = list(path.lessons())[:2]
    assert (walk(browser)["lessons"][first], walk(browser)["lessons"][second]) == ("open", "locked")
    reply = learn(browser, first)
    assert reply.json["result"] == {"points": 5 + 5 + 5, "passed": True, "share": 1.0}
    found = reply.json["walk"]
    assert (found["lessons"][first], found["lessons"][second]) == ("done", "open")
    assert (found["today"], found["points"], found["streak"], found["practised"]) == (15, 15, 1, True)
    assert learn(browser, first).json["walk"]["lessons"][first] == "mastered", "twice without a slip"
    assert learn(browser, second, right=False).json["result"] == {"points": 5, "passed": True, "share": 0.0}


def test_known_characters_need_no_lesson(browser: Browser) -> None:
    signs = [{"id": one, "skill": "read", "right": True} for one in path.lessons()["h-a"].items] * 2
    assert browser.post(f"{API}/answer", {"answers": signs}).status == 200
    assert walk(browser)["lessons"]["h-a"] == "done" and walk(browser)["lessons"]["h-ka"] == "open"


def test_a_checkpoint_has_to_be_passed(browser: Browser) -> None:
    things = [word.id for word in vocabulary.entries().values()][:10]
    assert finish(browser, "daily-check", *things, wrong=3).json["result"]["passed"] is False
    assert walk(browser)["lessons"]["daily-check"] == "locked"
    assert finish(browser, "daily-check", *things[:5]).json["result"]["passed"] is False, (
        "five questions say too little"
    )
    assert finish(browser, "daily-check", *things, wrong=2).json["result"]["passed"] is True
    found = walk(browser)["lessons"]
    assert (
        found["daily-check"] == "done" and found["h-a"] == "skipped" and found["grammar-grammar-1"] == "open"
    )


def test_a_unit_can_be_opened_without_a_test(browser: Browser) -> None:
    learn(browser, "h-a")
    assert browser.post(f"{API}/open", {"unit": "n3"}).status == 200
    found = walk(browser)
    assert found["lessons"]["h-a"] == "done", "what was done stays done"
    assert found["lessons"]["n4-check"] == "skipped" and found["lessons"]["n3-kanji-1"] == "open"
    assert found["points"] == 15, "nobody gets points for skipping"
    assert browser.post(f"{API}/open", {"unit": "n9"}).status == 400


def test_what_was_learned_comes_back(
    kana: KanaAddon, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = [time.time()]
    monkeypatch.setattr(kana.progress, "now", lambda: now[0])
    finish(browser, "n5-words-1", "w:一人", "w:二月", "x:カメラ", wrong=1)
    assert walk(browser)["due"] == []
    now[0] += 11 * 60
    assert walk(browser)["due"] == ["w:一人"], "what was wrong comes back after ten minutes"
    now[0] += 24 * 3600
    assert set(walk(browser)["due"]) == {"w:一人", "w:二月", "x:カメラ"}
    finish(browser, "review", "w:一人", "w:二月", "x:カメラ")
    assert walk(browser)["due"] == []
    now[0] += 2 * 24 * 3600
    assert walk(browser)["due"] == ["w:一人"], "the others wait for three days"


@pytest.mark.parametrize(
    "data",
    [{"lesson": "none"}, {"lesson": 5}, {"lesson": None}, {"answers": None}, {"answers": []}, {"answers": ["w:一人"]}, {"kana": None},
     {"answers": [{"id": "w:nothing", "right": True}]}, {"answers": [{"id": "w:一人", "right": 1}]}, {"answers": [{"id": 5, "right": True}]},
     {"answers": [{"id": "w:一人", "right": True}] * 51}, {"kana": [{"id": "h-zz", "skill": "read", "right": True}]}],
)  # fmt: skip
def test_strange_lessons_are_refused_as_a_whole(browser: Browser, data: dict[str, Any]) -> None:
    good = {"lesson": "n5-words-1", "answers": [{"id": "w:一人", "right": True}], "kana": []}
    before = walk(browser)
    assert browser.post(f"{API}/lesson", {**good, **data}).status == 400
    assert walk(browser) == before


def test_starting_over_forgets_the_path(browser: Browser) -> None:
    learn(browser, "h-a")
    assert browser.post(f"{API}/reset", {}).status == 200
    found = walk(browser)
    assert found["lessons"]["h-a"] == "open" and found["points"] == found["today"] == 0 and found["due"] == []


def test_points_are_counted_for_the_statistics(kana: KanaAddon, browser: Browser) -> None:
    learn(browser, "h-a")
    assert kana.measured("points", date.today(), date.today()) == {date.today(): 15}


def test_words_and_kanji_are_found(kana: KanaAddon) -> None:
    def find(text: str) -> list[str]:
        return [found.path for found in kana.find_items(Query(words=(text,), text=text, limit=50))]

    assert (
        "library/会社" in find("company") and "library/会社" in find("kaisha") and "library/会" in find("会")
    )


def test_the_path_gives_cards_to_cards(veil: Application, browser: Browser) -> None:
    def add(*things: Any) -> Any:
        return browser.post(f"{API}/cards", {"to": "cards", "set": "path", "words": list(things)})

    assert add("w:会社", "j:会", "s:今日は暑いです").json["added"] == 3
    assert add("w:会社").json["same"] == 1
    rows = veil.database.read("SELECT fields, name FROM cards_notes JOIN cards_cards ON note = cards_notes.id JOIN cards_decks ON deck = cards_decks.id")  # fmt: skip
    assert {row["name"] for row in rows} == {"Kana::N4 Words", "Kana::N4 Kanji", "Kana::N5 Sentences"}
    assert any("かいしゃ" in row["fields"] and "company" in row["fields"] for row in rows)
    assert add("w:nothing").status == add().status == add(*["w:会社"] * 41).status == 400
