# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kana: the content, what somebody knows, and the cards that are made of it."""

from __future__ import annotations

import base64
import re
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from tests.cards import png
from tests.helpers import Browser, wait_for
from veil.addons.kana import content
from veil.addons.kana.about import STREAK
from veil.addons.kana.addon import KanaAddon
from veil.addons.kana.progress import MAX_WEAKEST
from veil.app import Application
from veil.core.notifications.notes import Reminder

API = "/api/addons/kana"
STROKES = Path(content.__file__).with_name("ui") / "strokes.js"
SIGNS = {kana.sign: kana for kana in content.KANA.values()}


@pytest.fixture
def kana(veil: Application) -> KanaAddon:
    addon = veil.addons.addons["kana"]
    assert isinstance(addon, KanaAddon)
    return addon


def answer(browser: Browser, *answers: tuple[Any, ...], skill: str = "read") -> dict[str, Any]:
    """Send answers such as ("h-a", True) or ("h-nu", False, "h-me")."""
    sent = [
        {"id": one[0], "skill": skill, "right": one[1], "other": one[2] if len(one) > 2 else None}
        for one in answers
    ]
    reply = browser.post(f"{API}/answer", {"answers": sent})
    assert reply.status == 200, reply.body
    return reply.json


# --- Content ---


def test_the_tables_are_complete() -> None:
    count = {
        (script, group): sum((kana.script, kana.group) == (script, group) for kana in content.KANA.values())
        for script in "hk"
        for group in content.GROUPS
    }
    assert count == {
        ("h", "basic"): 46, ("h", "voiced"): 25, ("h", "joined"): 33, ("h", "new"): 0,
        ("k", "basic"): 46, ("k", "voiced"): 25, ("k", "joined"): 33, ("k", "new"): 15,
    }  # fmt: skip
    assert len(SIGNS) == len(content.KANA)
    hiragana = "あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめもやゆよらりるれろわをん"
    assert {
        kana.sign for kana in content.KANA.values() if kana.group == "basic" and kana.script == "h"
    } == set(hiragana)


def test_both_scripts_belong_together() -> None:
    for kana in content.KANA.values():
        if kana.twin:
            twin = content.KANA[kana.twin]
            assert twin.twin == kana.id and twin.romaji == kana.romaji and twin.script != kana.script
    assert content.KANA["h-ka"].sign == "か" and content.KANA["k-ka"].sign == "カ"
    assert (
        content.KANA["k-pyo"].sign == "ピョ"
        and content.KANA["k-n"].sign == "ン"
        and content.KANA["k-wo"].sign == "ヲ"
    )


def test_every_character_can_be_learned() -> None:
    aids = [kana.aid for kana in content.KANA.values() if kana.group == "basic"]
    assert len(set(aids)) == 92, "each has a memory aid of its own"
    for kana in content.KANA.values():
        assert kana.aid.endswith((".", "”", "?", "!")) and kana.sound and kana.romaji in kana.answers, kana
    assert content.KANA["h-ga"].aid == "か ka with two small strokes becomes が ga."
    assert content.KANA["h-pa"].aid == "は ha with a small circle becomes ぱ pa."
    assert content.KANA["k-ji"].aid == "シ shi with two small strokes becomes ジ ji."
    assert "k as in “key”" in content.KANA["h-ka"].sound


@pytest.mark.parametrize(
    ("text", "wanted"),
    [("がっこう", "gakkou"), ("ちょっと", "chotto"), ("マッチ", "matchi"), ("ざっし", "zasshi"), ("ケーキ", "keeki"), ("ぎゅうにゅう", "gyuunyuu"),
     ("ディスク", "disuku"), ("つづく", "tsuzuku"), ("ろっぴゃく", "roppyaku"), ("パーティー", "paatii"), ("みずをのむ", "mizuonomu")],
)  # fmt: skip
def test_words_are_written_in_latin_letters(text: str, wanted: str) -> None:
    assert content.romaji(text) == wanted


def test_words_only_use_what_is_taught() -> None:
    words = content.words()
    assert len({word.kana for word in words}) == len(words) >= 300
    used = {part for word in words for part in word.parts}
    for word in words:
        assert word.meaning and "".join(content.split(word.kana)) == word.kana
        assert all(part in SIGNS or part in "っッー" for part in content.split(word.kana)), word
        assert re.fullmatch(r"[a-z]+", word.romaji), word
    rare = {"ヲ", "ヂ", "ヅ"}
    missing = {
        kana.sign
        for kana in content.KANA.values()
        if kana.group in {"basic", "voiced"} and kana.id not in used
    }
    assert missing == rare


def test_pairs_really_exist() -> None:
    for signs, text in content.PAIRS:
        members = [SIGNS[sign] for sign in signs.split()]
        assert len(members) > 1 and len({kana.script for kana in members}) == 1 and text
        assert len({kana.romaji for kana in members}) == len(members)
    assert {"シ ツ", "ソ ン", "ぬ め", "わ れ ね", "ろ る", "ク ケ タ ヌ"} <= {
        signs for signs, _text in content.PAIRS
    }


def test_the_strokes_are_those_that_are_taught_at_school() -> None:
    found = {
        sign: len(re.findall(r"'[^']+'", paths))
        for sign, paths in re.findall(r"^  (.): \[(.*)\],$", STROKES.read_text(encoding="utf-8"), re.M)
    }
    assert {part for kana in content.KANA.values() for part in kana.sign} <= set(found)
    school = {
        1: "くしそつてのひへるろん" "ノフヘレ", 2: "いうえこすちとぬねみめゆよらりれわ" "アイカクコスセソトナニヌハヒマムメヤユラリルワン",
        3: "あおかけさせにはまむもやを" "ウエオキケサシタチツテミモヨロヲ", 4: "きたなふほ" "ネホ",
    }  # fmt: skip
    basic = [kana.sign for kana in content.KANA.values() if kana.group == "basic"]
    assert sorted("".join(school.values())) == sorted(basic)
    assert {sign: found[sign] for sign in basic} == {
        sign: count for count, signs in school.items() for sign in signs
    }
    assert found["が"] == found["か"] + 2 and found["パ"] == found["ハ"] + 1 and found["ー"] == 1


# --- What somebody knows ---


def test_two_right_answers_make_a_character_known(browser: Browser) -> None:
    assert browser.get(f"{API}/state").json["progress"] == {}
    state = answer(browser, ("h-a", True))
    assert 0 < state["progress"]["h-a"]["score"] < 0.5
    state = answer(browser, ("h-a", True))
    assert 0.5 <= state["progress"]["h-a"]["score"] < 0.8
    before = state["progress"]["h-a"]["score"]
    known = answer(browser, ("h-a", False))["progress"]["h-a"]
    assert known["score"] < before and (known["seen"], known["correct"]) == (3, 2)
    known = answer(browser, ("h-a", True), skill="draw")["progress"]["h-a"]
    assert set(known["skills"]) == {"read", "draw"} and known["seen"] == 4


def test_the_weakest_come_first(browser: Browser) -> None:
    answer(browser, *[("h-a", True)] * 6, ("h-i", True), ("h-u", False), ("h-e", False), ("h-e", True))
    assert browser.get(f"{API}/state").json["weakest"] == ["h-u", "h-e", "h-i"]
    answer(browser, *[(name, False) for name in list(content.KANA)[:40]])
    assert len(browser.get(f"{API}/state").json["weakest"]) == MAX_WEAKEST


def test_mixed_up_characters_are_remembered_until_they_are_known(browser: Browser) -> None:
    state = answer(browser, ("h-nu", False, "h-me"), ("h-nu", False, "h-me"), ("h-ro", False, "h-ru"))
    assert state["mixups"] == [
        {"id": "h-nu", "other": "h-me", "times": 2},
        {"id": "h-ro", "other": "h-ru", "times": 1},
    ]
    assert answer(browser, ("h-ro", True), ("h-nu", True))["mixups"] == [
        {"id": "h-nu", "other": "h-me", "times": 1}
    ]


@pytest.mark.parametrize(
    "answers",
    [None, [], "x", [1], [{}], [{"id": "h-xx", "skill": "read", "right": True}], [{"id": "h-a", "skill": "x", "right": True}],
     [{"id": "h-a", "skill": "read", "right": 1}], [{"id": "h-a", "skill": "read", "right": False, "other": "zz"}],
     [{"id": ["h-a"], "skill": "read", "right": True}], [{"id": "h-a", "skill": ["read"], "right": True}],
     [{"id": "h-a", "skill": "read", "right": True}] * 51],
)  # fmt: skip
def test_strange_answers_are_refused_as_a_whole(browser: Browser, answers: Any) -> None:
    if isinstance(answers, list) and len(answers) == 1:
        answers = [{"id": "h-a", "skill": "read", "right": True}, *answers]
    assert browser.post(f"{API}/answer", {"answers": answers}).status == 400
    assert browser.get(f"{API}/state").json["progress"] == {}


def test_choices_stay_for_every_device(browser: Browser) -> None:
    prefs = browser.get(f"{API}/state").json["prefs"]
    assert prefs == {
        "path": "guided",
        "script": "h",
        "rows": ["h-a"],
        "length": 20,
        "outline": True,
        "typing": False,
    }
    changed = {"path": "free", "rows": ["k-ka", "h-a", "k-ka"], "length": 40}
    assert browser.post(f"{API}/prefs", {"prefs": changed}).status == 200
    assert browser.get(f"{API}/state").json["prefs"] == {
        **prefs,
        "path": "free",
        "rows": ["h-a", "k-ka"],
        "length": 40,
    }


@pytest.mark.parametrize(
    "prefs",
    [None, {}, [], {"path": "x"}, {"script": "kh"}, {"rows": ["h-zz"]}, {"rows": "h-a"}, {"rows": [["h-a"]]}, {"length": 15}, {"length": True},
     {"length": 10.0}, {"outline": 1}, {"typing": "yes"}, {"other": 1}, {"path": ["free"]}],
)  # fmt: skip
def test_strange_choices_are_refused(browser: Browser, prefs: Any) -> None:
    before = browser.get(f"{API}/state").json["prefs"]
    assert browser.post(f"{API}/prefs", {"prefs": prefs}).status == 400
    assert browser.get(f"{API}/state").json["prefs"] == before


def test_starting_over_forgets_answers_but_no_choices(browser: Browser) -> None:
    answer(browser, ("h-a", True), ("h-nu", False, "h-me"))
    browser.post(f"{API}/prefs", {"prefs": {"length": 10}})
    state = browser.post(f"{API}/reset", {}).json
    assert state["progress"] == {} and state["mixups"] == [] and state["prefs"]["length"] == 10


def test_nothing_is_open_to_strangers(server: Browser) -> None:
    for path in ("content", "state"):
        assert server.get(f"{API}/{path}").status == 401
    assert server.post(f"{API}/answer", {"answers": []}).status in {401, 403}


# --- Cards ---


def send(browser: Browser, *ids: str, **more: Any) -> Any:
    pictures = {
        name: base64.b64encode(png(bytes((number, 0, 0)))).decode() for number, name in enumerate(ids)
    }
    return browser.post(f"{API}/cards", {"to": "cards", "ids": list(ids), "pictures": pictures, **more})


def counted(reply: Any) -> list[int]:
    return [reply.json[name] for name in ("added", "changed", "same", "own")]


def notes(veil: Application) -> dict[str, tuple[str, str]]:
    """The fields of all cards, and the deck they are in."""
    rows = veil.database.read(
        "SELECT guid, fields, name FROM cards_notes JOIN cards_cards ON note = cards_notes.id JOIN cards_decks ON deck = cards_decks.id"
    )
    return {row["guid"]: (row["fields"], row["name"]) for row in rows}


def test_characters_become_cards(veil: Application, browser: Browser) -> None:
    assert browser.get(f"{API}/state").json["keepers"] == [{"id": "cards", "name": "Cards"}]
    reply = send(browser, "h-a", "k-shi", "h-di", writing=True)
    assert reply.status == 200 and counted(reply) == [6, 0, 0, 0]
    found = notes(veil)
    fields, deck = found["kana:h-a.read"]
    assert deck == "Kana::Hiragana" and "antenna" in fields and "love" in fields and "![](" in fields
    assert found["kana:k-shi.read"][1] == "Kana::Katakana"
    assert "Write **shi** in katakana" in found["kana:k-shi.write"][0]
    assert "typed “di”" in found["kana:h-di.write"][0], "じ and ぢ sound the same"
    assert send(browser, "h-a", "k-shi", "h-di", writing=True).json["same"] == 6
    assert len(notes(veil)) == 6


def test_the_weakest_get_a_deck_of_their_own_without_copies(veil: Application, browser: Browser) -> None:
    send(browser, "h-a", "h-i")
    assert counted(send(browser, "h-i", "h-u", weak=True)) == [1, 1, 0, 0]
    assert {guid: deck for guid, (_fields, deck) in notes(veil).items()} == {
        "kana:h-a.read": "Kana::Hiragana", "kana:h-i.read": "Kana::Weakest", "kana:h-u.read": "Kana::Weakest",
    }  # fmt: skip


@pytest.mark.parametrize(
    "data",
    [{"ids": []}, {"ids": "h-a"}, {"ids": ["h-zz"]}, {"ids": [5]}, {"ids": ["h-a"] * 41}, {"to": "text"}, {"to": ""}, {"pictures": []},
     {"pictures": {"h-a": "no base64!"}}, {"pictures": {"h-a": base64.b64encode(b"<svg/>").decode()}},
     {"pictures": {"h-a": base64.b64encode(png() + b"x" * 70_000).decode()}}, {"pictures": {"h-a": 5}}],
)  # fmt: skip
def test_strange_wishes_add_nothing(veil: Application, browser: Browser, data: dict[str, Any]) -> None:
    assert browser.post(f"{API}/cards", {"to": "cards", "ids": ["h-a"], **data}).status == 400
    assert notes(veil) == {}


def test_without_cards_nothing_is_offered(veil: Application, browser: Browser) -> None:
    veil.addons.switch("cards", False)
    assert browser.get(f"{API}/state").json["keepers"] == []
    assert send(browser, "h-a").status == 400


# --- The daily reminder ---


def test_days_in_a_row(kana: KanaAddon, monkeypatch: pytest.MonkeyPatch) -> None:
    now = [datetime(2026, 3, 25, 20, 0).timestamp()]
    monkeypatch.setattr(kana.progress, "_clock", lambda: now[0])
    monkeypatch.setattr(kana, "_clock", lambda: now[0])
    asked = Reminder(STREAK, "Time", "Five are enough", key=STREAK, at=now[0])
    one = [{"id": "h-a", "skill": "read", "right": True, "other": None}]

    def days(count: int) -> None:
        """Counted by the calendar, so that a change of the clock is no day less."""
        now[0] = (datetime.fromtimestamp(now[0]) + timedelta(days=count)).timestamp()

    assert kana.progress.streak() == (0, False) and kana.reminder_due(asked) == asked
    for _ in range(6):
        kana.progress.answer(one)
        assert kana.reminder_due(asked) is None, "nobody is asked twice on one day"
        days(1)
    assert kana.progress.streak() == (6, False), "today is not over yet"
    note = kana.reminder_due(asked)
    assert note is not None and "6 days in a row" in note.text
    kana.progress.answer(one)
    assert kana.progress.streak() == (7, True)
    days(2)
    assert kana.progress.streak() == (0, False)
    kana.progress.reset()
    assert kana.progress.streak() == (0, False)


def test_the_reminder_comes_only_if_somebody_wants_it(kana: KanaAddon, veil: Application, browser: Browser) -> None:  # fmt: skip
    def plans() -> list[str]:
        return [
            row["key"]
            for row in veil.database.read("SELECT key FROM notification_plans WHERE owner = 'kana'")
        ]

    veil.notifications.change({"on": True})
    kana.plan_reminders(time.time())
    assert plans() == []
    veil.notifications.choose("kana", "", True)
    wait_for(lambda: plans() == [STREAK])
    values = {"addon": "kana", "values": {"remind_at": "7 o'clock"}}
    assert browser.post("/api/settings", values).status == 400
    values["values"] = {"remind_at": "07:15"}
    assert browser.post("/api/settings", values).status == 200
    at = veil.database.read("SELECT at FROM notification_plans WHERE owner = 'kana'")[0]["at"]
    assert (datetime.fromtimestamp(at).hour, datetime.fromtimestamp(at).minute) == (7, 15)
