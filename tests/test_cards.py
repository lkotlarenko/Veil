# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Decks, notes, pictures and sound, and finding cards. Learning and packages have their own files."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest

from tests.cards import API, Clock, cards_of, png, wav, write_package
from tests.helpers import Browser, finish
from veil.addons.cards.addon import CardsAddon
from veil.addons.cards.media import type_of
from veil.addons.cards.notes import MAX_FIELD, clean_tags
from veil.app import Application
from veil.core import snapshot
from veil.core.errors import Problem
from veil.core.folders import Folders
from veil.desktop import uninstall


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def cards(veil: Application, clock: Clock) -> CardsAddon:
    return cards_of(veil, clock)


@pytest.fixture
def deck(cards: CardsAddon) -> int:
    return cards.decks.create("Words")


def names(cards: CardsAddon) -> list[str]:
    return [deck.name for deck in cards.decks.all()]


def count(cards: CardsAddon, table: str) -> int:
    return int(cards.context.database.read(f"SELECT COUNT(*) AS n FROM cards_{table}")[0]["n"])  # noqa: S608


# --- Decks ---


def test_decks_lie_in_each_other(cards: CardsAddon) -> None:
    cards.decks.create("Language::Verbs::Past")
    cards.decks.create("Zoo")
    cards.decks.create(" language :: Nouns ")  # Large and small letters mean the same deck.
    cards.decks.create("Language-2")
    assert names(cards) == [
        "Language", "Language::Nouns", "Language::Verbs", "Language::Verbs::Past", "Language-2", "Zoo",
    ]  # fmt: skip
    with pytest.raises(Problem):
        cards.decks.create("LANGUAGE::verbs")


@pytest.mark.parametrize("name", ["", "  ", "::", ":: ::", "\0", "a::" * 11 + "b"])
def test_names_that_are_none(cards: CardsAddon, name: str) -> None:
    with pytest.raises(Problem):
        cards.decks.create(name)
    assert names(cards) == []


def test_renaming_takes_everything_along(cards: CardsAddon) -> None:
    verbs = cards.decks.create("Language::Verbs")
    cards.decks.create("Language::Verbs::Past")
    cards.decks.rename(verbs, "Spanish::Grammar::Verbs")
    assert names(cards) == [
        "Language", "Spanish", "Spanish::Grammar", "Spanish::Grammar::Verbs", "Spanish::Grammar::Verbs::Past",
    ]  # fmt: skip
    cards.decks.rename(verbs, "Spanish::Grammar::verbs")  # Only the letters change.
    for name in ("Language", "Spanish::Grammar::verbs::Past::x"):
        with pytest.raises(Problem):
            cards.decks.rename(verbs, name)
    assert len(names(cards)) == 5


def test_deleting_a_deck_deletes_what_is_in_it(cards: CardsAddon) -> None:
    outer, inner, other = (cards.decks.create(name) for name in ("A", "A::B", "AB"))
    cards.notes.add(1, inner, ["one", "1"], "")
    both = cards.notes.add(2, inner, ["two", "2"], "")["id"]
    cards.notes.add(1, other, ["three", "3"], "")
    moved = cards.context.database.read("SELECT id FROM cards_cards WHERE note = ? AND number = 2", both)[0][
        "id"
    ]
    cards.browser.change("move", {"ids": [moved], "deck": other})
    assert cards.decks.delete(outer) == 2
    assert names(cards) == ["AB"]
    assert count(cards, "notes") == 2 and count(cards, "cards") == 2  # One card of "two" is still in use.
    assert cards.decks.create("New") > other  # No number is given out twice.


def test_a_deck_uses_the_options_around_it(cards: CardsAddon) -> None:
    outer, inner = cards.decks.create("A"), cards.decks.create("A::B")
    cards.decks.set_options(outer, {"new": 7})
    assert cards.decks.options_of(inner)["options"]["new"] == 7 and not cards.decks.options_of(inner)["own"]
    cards.decks.set_options(inner, {"new": 3})
    assert cards.decks.options_of(inner)["options"]["new"] == 3
    cards.decks.set_options(inner, None)
    assert cards.decks.options_of(inner)["options"]["new"] == 7


# --- Notes ---


@pytest.mark.parametrize(
    ("kind", "fields", "made"),
    [(1, ["a", "b"], 1), (1, ["a", ""], 1), (2, ["a", "b"], 2), (2, ["a", ""], 1), (4, ["a", "b"], 1),
     (3, ["{{c1::a}} {{c3::b}} {{c1::c}}", ""], 2)],
)  # fmt: skip
def test_which_cards_a_note_makes(
    cards: CardsAddon, deck: int, kind: int, fields: list[str], made: int
) -> None:
    assert cards.notes.add(kind, deck, fields, "")["cards"] == made == count(cards, "cards")
    assert len(cards.notes.preview(kind, fields)) == made


@pytest.mark.parametrize(
    ("kind", "fields"),
    [(1, ["", "b"]), (1, [" \n", "b"]), (3, ["no gap", ""]), (1, ["a"]), (1, ["a", "b", "c"]), (99, ["a", "b"]),
     (1, ["x" * (MAX_FIELD + 1), ""])],
)  # fmt: skip
def test_notes_that_make_no_card(cards: CardsAddon, deck: int, kind: int, fields: list[str]) -> None:
    with pytest.raises(Problem):
        cards.notes.add(kind, deck, fields, "")
    assert count(cards, "notes") == 0


def test_a_changed_note_keeps_what_was_learned(cards: CardsAddon, deck: int) -> None:
    note = cards.notes.add(3, deck, ["{{c1::a}} {{c2::b}}", ""], "x")["id"]
    card = cards.study.next(deck)["card"]
    cards.study.answer(card["id"], card["revision"], 4, 0)
    learned = [
        tuple(row) for row in cards.context.database.read("SELECT id, due FROM cards_cards ORDER BY id")
    ]
    with pytest.raises(Problem) as caught:
        cards.notes.change(note, ["{{c1::A}} b {{c5::new}}", ""], "x y", remove=False)
    assert caught.value.code == "removes" and "1 card has no content" in str(caught.value)
    assert cards.notes.for_editing(note)["fields"][0] == "{{c1::a}} {{c2::b}}"  # Nothing happened yet.
    done = cards.notes.change(note, ["{{c1::A}} b {{c5::new}}", ""], "x y", remove=True)
    assert (done["added"], done["removed"]) == (1, 1)
    after = [tuple(row) for row in cards.context.database.read("SELECT id, due FROM cards_cards ORDER BY id")]
    assert after[0] == learned[0]
    assert cards.notes.for_editing(note)["tags"] == ["x", "y"]


def test_tags() -> None:
    assert clean_tags(["two words", "x", "X", ""]) == " two_words x "
    assert clean_tags("") == ""
    with pytest.raises(Problem):
        clean_tags(" ".join(f"t{number}" for number in range(51)))


# --- Pictures and sound ---


def put(cards: CardsAddon, folder: Path, name: str, data: bytes) -> str:
    (folder / "source").write_bytes(data)
    return cards.media.add(folder / "source", name)[0]


def test_a_file_that_no_card_uses_goes_after_a_day(
    cards: CardsAddon, deck: int, clock: Clock, tmp_path: Path
) -> None:
    used, unused = put(cards, tmp_path, "a.png", png()), put(cards, tmp_path, "b.wav", wav())
    note = cards.notes.add(1, deck, [f"![]({used})", "x"], "")["id"]
    assert cards.media.tidy() == 0
    clock.tomorrow(2)
    assert cards.media.tidy() == 1
    assert cards.media.find(used, "image") and not cards.media.find(unused, "audio")
    cards.notes.delete([note])
    assert cards.media.tidy() == 1 and not list(cards.context.storage.iterdir())
    assert count(cards, "uses") == 0


def test_a_strange_file_in_the_folder_goes_too(cards: CardsAddon, clock: Clock) -> None:
    left = cards.context.storage / ("0" * 32)
    left.write_bytes(b"x")
    os.utime(left, (clock.now, clock.now))
    cards.media.tidy()
    assert left.exists()
    clock.tomorrow(2)
    cards.media.tidy()
    assert not left.exists()


def test_the_same_file_is_kept_once(cards: CardsAddon, tmp_path: Path) -> None:
    assert put(cards, tmp_path, "a.png", png()) == put(cards, tmp_path, "other.png", png()) == "a.png"
    assert put(cards, tmp_path, "A.PNG", png(b"\0\xff\0")) != "a.png"
    assert len(list(cards.context.storage.iterdir())) == 2


@pytest.mark.skipif(sys.platform == "win32", reason="Windows uses the rights of the folder")
def test_files_belong_to_the_owner_only(cards: CardsAddon, tmp_path: Path) -> None:
    put(cards, tmp_path, "a.png", png())
    (path,) = cards.context.storage.iterdir()
    assert path.stat().st_mode & 0o077 == 0 and path.parent.stat().st_mode & 0o077 == 0


@pytest.mark.parametrize(
    "data",
    [b"<svg xmlns='http://www.w3.org/2000/svg' onload='alert(1)'/>", b"<html>", b"GIF8", b"", b"%PDF-1.7",
     b"\0\0\0\x18ftypisom" + bytes(20), b"RIFF\0\0\0\0AVI "],
)  # fmt: skip
def test_only_pictures_and_sound(cards: CardsAddon, tmp_path: Path, data: bytes) -> None:
    assert type_of(data[:16]) == ""
    with pytest.raises(Problem):
        put(cards, tmp_path, "a.png", data)
    assert not list(cards.context.storage.iterdir())


def test_one_file_cannot_be_too_large(
    cards: CardsAddon, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("veil.addons.cards.media.MAX_FILE", 1000)
    path = tmp_path / "a.png"
    path.write_bytes(png() + b"x" * 1000)
    with pytest.raises(Problem, match="too large"):
        cards.media.add(path, "a.png")
    assert not list(cards.context.storage.iterdir())


def test_there_is_a_limit(cards: CardsAddon, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(type(cards.media), "room", lambda self: 10)
    with pytest.raises(Problem) as caught:
        put(cards, tmp_path, "a.png", png())
    assert caught.value.status == 507 and not list(cards.context.storage.iterdir())


def test_the_files_of_cards_and_the_data_of_veil(cards: CardsAddon, tmp_path: Path, folders: Folders) -> None:
    """They are not copied before each update, and "delete my data" takes them along."""
    put(cards, tmp_path, "a.png", png())
    top = cards.context.storage.relative_to(folders.data).parts[0]
    assert top in snapshot.LEFT_OUT and top in uninstall.OWN_FOLDERS


# --- Finding cards ---


@pytest.fixture
def many(cards: CardsAddon, deck: int) -> CardsAddon:
    inner = cards.decks.create("Words::Food")
    cards.notes.add(1, deck, ["Sun 100%", "x"], "sky grammar::verbs")
    cards.notes.add(1, inner, ["Bread_roll", "x"], "eat")
    cards.notes.add(2, inner, ["ÉCLAIR", "cake"], "eat sweet")
    return cards


@pytest.mark.parametrize(
    ("query", "titles"),
    [
        ({}, {"Sun 100%", "Bread_roll", "ÉCLAIR"}), ({"search": "éclair"}, {"ÉCLAIR"}), ({"search": "cake"}, {"ÉCLAIR"}),
        ({"search": "%"}, {"Sun 100%"}), ({"search": "_"}, {"Bread_roll"}), ({"search": "'; --"}, set()),
        ({"tag": "eat"}, {"Bread_roll", "ÉCLAIR"}), ({"tag": "GRAMMAR"}, {"Sun 100%"}), ({"tag": "gram"}, set()),
        ({"state": "new", "search": "sun"}, {"Sun 100%"}), ({"state": "due"}, set()), ({"state": "leech"}, set()),
    ],
)  # fmt: skip
def test_finding(many: CardsAddon, query: dict[str, Any], titles: set[str]) -> None:
    found = many.browser.find(query, 0)
    assert {item["title"] for item in found["items"]} == titles
    assert found["total"] == len(found["items"])


def test_a_deck_includes_those_inside(many: CardsAddon, deck: int) -> None:
    inner = next(item.id for item in many.decks.all() if item.name == "Words::Food")
    assert many.browser.find({"deck": deck}, 0)["total"] == 4
    assert many.browser.find({"deck": inner}, 0)["total"] == 3
    for order in ("newest", "oldest", "due", "text", "hard", "'; DROP TABLE cards_notes"):
        assert many.browser.find({"order": order}, 0)["total"] == 4


def test_changing_many_at_once(many: CardsAddon, deck: int, clock: Clock) -> None:
    def total(**query: Any) -> int:
        return int(many.browser.find(query, 0)["total"])

    ids = [item["id"] for item in many.browser.find({"tag": "eat"}, 0)["items"]]
    change = many.browser.change
    assert change("suspend", {"ids": ids}) == 3 and total(state="suspended") == 3
    assert many.study.next(deck)["counts"]["new"] == 1
    assert (
        change("resume", {"all": True, "query": {"state": "suspended"}}) == 3
        and total(state="suspended") == 0
    )
    change("flag", {"ids": ids, "flag": 2})
    assert total(state="flagged") == 3
    change("bury", {"ids": ids})
    assert total(state="buried") == 3
    clock.tomorrow()
    assert total(state="buried") == 0
    change("tag", {"ids": ids, "tags": "new_one two"})
    change("untag", {"ids": ids, "tags": "EAT"})
    assert total(tag="new_one") == 3 and total(tag="eat") == 0
    change("move", {"ids": ids, "deck": deck})
    assert total(deck=deck) == 4 and {row["deck"] for row in many.browser.find({}, 0)["items"]} == {"Words"}
    assert change("delete", {"ids": ids[:1]}) == 1
    for action, data in (
        ("suspend", {"ids": []}), ("suspend", {"ids": ["1"]}), ("suspend", {"ids": [999]}), ("suspend", {}),
        ("move", {"ids": ids, "deck": 999}), ("flag", {"ids": ids, "flag": 9}), ("explode", {"ids": ids}),
        ("suspend", {"all": True, "query": {"state": "x' OR 1"}}),
    ):  # fmt: skip
        with pytest.raises(Problem):
            change(action, data)


def test_an_answer_of_a_page_that_is_too_late(many: CardsAddon, deck: int) -> None:
    """Somebody suspends a card on the computer while the phone still shows it."""
    card = many.study.next(deck)["card"]
    many.browser.change("suspend", {"ids": [card["id"]]})
    with pytest.raises(Problem) as caught:
        many.study.answer(card["id"], card["revision"], 3, 0)
    assert caught.value.code == "changed"


# --- Through the web ---


def test_a_whole_round_through_the_web(browser: Browser) -> None:
    deck = browser.post(f"{API}/deck", {"name": "Words"}).json["id"]
    kinds = browser.get(f"{API}/kinds").json["kinds"]
    assert [kind["name"] for kind in kinds] == [
        "Basic",
        "Basic and reversed",
        "Fill in the gaps",
        "Type the answer",
    ]
    made = browser.post(f"{API}/add", {"kind": 4, "deck": deck, "fields": ["2+2", "4"], "tags": ["math"]})
    assert made.status == 200 and made.json["cards"] == 1
    card = browser.get(f"{API}/next/{deck}").json["card"]
    assert card["typed"] is True and "4" not in json.dumps(card["front"])
    assert browser.post(f"{API}/check", {"id": card["id"], "typed": "5"}).json["right"] is False
    answer = {"id": card["id"], "revision": card["revision"], "rating": 3, "took": 1200}
    assert browser.post(f"{API}/answer", answer).status == 200
    assert browser.post(f"{API}/answer", answer).status == 409
    assert browser.post(f"{API}/undo").json["card"] == card["id"]
    assert browser.get(f"{API}/stats").json["answers"] == 0
    assert browser.get(f"{API}/find?search=2%2B2&deck={deck}").json["total"] == 1
    assert browser.get(f"{API}/overview").json["decks"][0]["new"] == 1
    assert browser.post(f"{API}/delete", {"id": deck}).json["cards"] == 1


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "next/abc", None), ("GET", "next/99999999999999999999", None), ("GET", "note/-1", None),
        ("GET", "card/0", None), ("GET", "media/../../veil.db", None), ("GET", "media/" + "0" * 32, None),
        ("POST", "answer", {"id": "x", "rating": 3}), ("POST", "answer", {"id": True, "rating": 3}),
        ("POST", "add", {"kind": 1, "deck": 1, "fields": "x"}), ("POST", "add", {"kind": 1, "deck": 1, "fields": [1, 2]}),
        ("POST", "options", {"id": 1, "options": {"new": 1e9}}), ("POST", "media", {"files": ["../../x"]}),
        ("POST", "import", {"files": ["drop:x"]}), ("POST", "rename", {"id": {}, "name": 5}),
        ("POST", "chosen", {"action": "suspend", "ids": {"a": 1}}), ("POST", "undo", None),
        ("GET", "stats?deck=77", None), ("GET", "find?state=%27", None),
    ],
)  # fmt: skip
def test_strange_requests_get_a_calm_answer(browser: Browser, method: str, path: str, body: Any) -> None:
    reply = browser.get(f"{API}/{path}") if method == "GET" else browser.post(f"{API}/{path}", body)
    assert reply.status in {400, 404}, reply.status
    assert "Traceback" not in reply.body.decode() and "sqlite" not in reply.body.decode().lower()


def test_strangers_get_nothing(browser: Browser, veil: Application, tmp_path: Path) -> None:
    cards = cards_of(veil)
    put(cards, tmp_path, "a.png", png())
    media = cards.context.database.read("SELECT id FROM cards_media")[0]["id"]
    stranger = Browser(browser.port)
    for path in ("overview", "find", "stats", f"media/{media}"):
        assert stranger.get(f"{API}/{path}").status == 401
    assert stranger.post(f"{API}/deck", {"name": "x"}).status in {401, 403}
    browser.csrf = "wrong"
    assert browser.post(f"{API}/deck", {"name": "x"}).status == 403 and names(cards) == []


def test_sound_can_be_played_from_any_place(browser: Browser, veil: Application, tmp_path: Path) -> None:
    cards = cards_of(veil)
    put(cards, tmp_path, "<b>.html.wav", wav())
    media = cards.context.database.read("SELECT id FROM cards_media")[0]["id"]
    whole = browser.get(f"{API}/media/{media}")
    assert whole.status == 200 and whole.body == wav()
    assert (
        whole.headers["Content-Type"] == "audio/wav" and whole.headers["X-Content-Type-Options"] == "nosniff"
    )
    part = browser.get(f"{API}/media/{media}", Range="bytes=10-19")
    assert part.status == 206 and part.body == wav()[10:20]


def test_files_come_through_the_shared_picker(browser: Browser, veil: Application, tmp_path: Path) -> None:
    drop = veil.addons.addons["drop"]
    for name, data in (("Sun (1).png", png()), ("a.txt", b"x"), ("fake.png", b"<svg/>")):
        (tmp_path / "source").write_bytes(data)
        drop.keep_file(name, tmp_path / "source")
    refs = {item["name"]: item["ref"] for item in browser.get("/api/files?source=drop&limit=9").json["items"]}
    (file,) = browser.post(f"{API}/media", {"files": [refs["Sun (1).png"]]}).json["files"]
    assert file["kind"] == "image" and not set(file["name"]) & set("()[]")  # So that Markdown can name it.
    assert browser.post(f"{API}/media", {"files": [refs["a.txt"]]}).status == 400
    assert browser.post(f"{API}/media", {"files": [refs["fake.png"]]}).status == 415


def test_a_package_from_drop_and_an_export_into_it(
    browser: Browser, veil: Application, tmp_path: Path
) -> None:
    drop, cards = veil.addons.addons["drop"], cards_of(veil)
    drop.keep_file("Words.apkg", write_package(tmp_path / "a", [{"fields": ["a", "b"]}]))
    (item,) = browser.get("/api/files?source=drop&kinds=deck&limit=9").json["items"]
    assert item["kind"] == "deck"
    job = browser.post(f"{API}/import", {"files": [item["ref"]], "progress": False}).json["job"]
    assert finish(cards.context._jobs, job["id"]).result["added"] == 1
    job = browser.post(f"{API}/export", {"to": "drop"}).json["job"]
    assert finish(cards.context._jobs, job["id"]).result["name"] == "All cards.apkg"
    assert len(browser.get("/api/files?source=drop&kinds=deck&limit=9").json["items"]) == 2
