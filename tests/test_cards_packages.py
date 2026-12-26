# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Packages of Anki: in, out, and hostile ones."""

from __future__ import annotations

import io
import json
import sqlite3
import struct
import sys
import zipfile
from pathlib import Path
from typing import Any

import pytest

from tests.cards import NOON, OWN, cards_of, png, wav, write_collection, write_package
from tests.helpers import finish
from veil.addons.cards import importing, reader
from veil.addons.cards.addon import CardsAddon
from veil.addons.cards.importing import PROBLEMS
from veil.addons.cards.schedule import REVIEW, day_of, start_of
from veil.app import Application
from veil.core.inputs import OfferedFile
from veil.core.jobs import FAILED, SUCCEEDED, Job

NOTES: list[dict[str, Any]] = [
    {"fields": ["<b>casa</b> [sound:hello.wav]", 'house<br><img src="sun%20picture.png">'], "tags": " nouns easy::first "},
    {"fields": ["gato", "cat"]},
    {"fields": ["perro", "dog", "<i>El perro</i>"], "model": 12},
]  # fmt: skip
MEDIA = {"hello.wav": wav(), "sun picture.png": png()}


class Source:
    """Offers the packages of a test like another addon would."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def find_files(self, *_: Any) -> Any:
        raise NotImplementedError

    def locate_file(self, item_id: str) -> OfferedFile | None:
        path = self.folder / item_id
        return OfferedFile(path, item_id) if path.is_file() else None

    def add_beside(self, *_: Any) -> str:
        raise NotImplementedError

    def keep_file(self, name: str, path: Path) -> str:
        (self.folder / name).write_bytes(path.read_bytes())
        return name

    keep_to_share = keep_file


@pytest.fixture
def cards(veil: Application, tmp_path: Path) -> CardsAddon:
    source = Source(tmp_path)
    cards = cards_of(veil)
    cards.context.inputs.offer("test", "Test", source, ("deck",))
    cards.context.inputs.take("test", "Test", source)
    return cards


def take(cards: CardsAddon, path: Path, *, progress: bool = False) -> Job:
    job = cards.context.submit("import", {"ref": f"test:{path.name}", "progress": progress}, title="Import")
    return finish(cards.context._jobs, job.id)


def give(
    cards: CardsAddon, *, deck: int = 0, progress: bool = False, media: bool = True, to: str = ""
) -> Job:
    job = cards.context.submit(
        "export", {"deck": deck, "progress": progress, "media": media, "to": to}, title="Export"
    )
    return finish(cards.context._jobs, job.id)


def rows(cards: CardsAddon, sql: str) -> list[tuple[Any, ...]]:
    return [tuple(row) for row in cards.context.database.read(sql)]


def nothing_happened(cards: CardsAddon) -> bool:
    tables = ("cards_notes", "cards_cards", "cards_decks", "cards_media", "cards_uses", "cards_reviews")
    empty = all(not rows(cards, f"SELECT 1 FROM {name}") for name in tables)  # noqa: S608
    return empty and not list(cards.context.storage.iterdir())


# --- In ---


def test_an_older_package(cards: CardsAddon, tmp_path: Path) -> None:
    job = take(cards, write_package(tmp_path / "a.apkg", NOTES, MEDIA))
    assert job.state == SUCCEEDED, job.error
    result = job.result
    assert (result["added"], result["cards"], result["media"], result["skipped"], result["left_out"]) == (
        3,
        3,
        2,
        0,
        0,
    )
    assert [deck.name for deck in cards.decks.all()] == ["Language", "Language::Words"]
    found = cards.browser.find({"search": "casa"}, 0)["items"][0]
    assert found["tags"] == ["easy::first", "nouns"] and found["state"] == "new"
    shown = cards.notes.show(cards.notes.sides_of(found["id"]))
    sound, picture = shown["front"][2], shown["back"][-1]
    assert sound[0] == "sound" and cards.media.path(sound[1]["media"])[1] == "audio/wav"
    assert picture[0] == "img" and cards.media.path(picture[1]["media"])[0].read_bytes() == png()
    # Files lie under names that say nothing about them.
    assert all(len(path.name) == 32 for path in cards.context.storage.iterdir())
    # The usual kind of note became the one that Veil has. The other one was added.
    assert rows(cards, "SELECT model, COUNT(*) FROM cards_notes GROUP BY model") == [(1, 2), (5, 1)]
    assert not list(cards.context.cache.parent.rglob("package.db"))


def test_a_script_in_a_template_does_nothing(cards: CardsAddon, tmp_path: Path) -> None:
    take(cards, write_package(tmp_path / "a.apkg", NOTES))
    card = cards.browser.find({"search": "perro"}, 0)["items"][0]["id"]
    shown = cards.notes.show(cards.notes.sides_of(card))
    assert shown["front"] == [["div", {}, ["dog"]]] and "x()" not in json.dumps(shown)


def test_the_same_package_twice_changes_nothing(cards: CardsAddon, tmp_path: Path) -> None:
    path = write_package(tmp_path / "a.apkg", NOTES, MEDIA)
    take(cards, path)
    before = (
        rows(cards, "SELECT * FROM cards_notes"),
        rows(cards, "SELECT * FROM cards_cards"),
        rows(cards, "SELECT * FROM cards_media"),
    )
    result = take(cards, path).result
    assert (result["added"], result["updated"], result["same"]) == (0, 0, 3)
    after = (
        rows(cards, "SELECT * FROM cards_notes"),
        rows(cards, "SELECT * FROM cards_cards"),
        rows(cards, "SELECT * FROM cards_media"),
    )
    assert before == after


def test_a_newer_note_updates_the_text_but_not_what_was_learned(cards: CardsAddon, tmp_path: Path) -> None:
    take(cards, write_package(tmp_path / "a.apkg", NOTES))
    deck = next(deck.id for deck in cards.decks.all() if deck.name == "Language::Words")
    card = cards.study.next(deck)["card"]
    cards.study.answer(card["id"], card["revision"], 4, 0)
    learned = rows(cards, "SELECT id, state, due, stability FROM cards_cards")
    changed = [
        {**note, "mod": 2000, "fields": [note["fields"][0], "new text", *note["fields"][2:]]}
        for note in NOTES
    ]
    result = take(cards, write_package(tmp_path / "b.apkg", changed)).result
    assert (result["added"], result["updated"]) == (0, 3)
    assert rows(cards, "SELECT id, state, due, stability FROM cards_cards") == learned
    assert cards.browser.find({"search": "new text"}, 0)["total"] == 3


def test_two_files_with_the_same_name(cards: CardsAddon, tmp_path: Path) -> None:
    """The second package has another picture under a name that is taken. Both cards keep theirs."""
    for number, color in enumerate((b"\xff\0\0", b"\0\0\xff")):
        note = {"guid": f"n{number}", "fields": [f"card{number}", '<img src="sun.png">']}
        take(cards, write_package(tmp_path / f"{number}.apkg", [note], {"sun.png": png(color)}))
    for number, color in enumerate((b"\xff\0\0", b"\0\0\xff")):
        card = cards.browser.find({"search": f"card{number}"}, 0)["items"][0]["id"]
        picture = cards.notes.show(cards.notes.sides_of(card))["back"][-1]
        assert cards.media.path(picture[1]["media"])[0].read_bytes() == png(color)


def test_learned_cards_go_on_where_they_were(cards: CardsAddon, tmp_path: Path) -> None:
    moment = int((NOON - 5 * 86400) * 1000)
    known = {"type": 2, "queue": 2, "due": 105, "ivl": 10, "factor": 2500, "reps": 7, "lapses": 1, "flags": 3,
             "log": [(moment, 3, 10, 4, 5000, 1)]}  # fmt: skip
    fsrs = {**known, "data": json.dumps({"s": 33.5, "d": 4.5, "lrt": moment // 1000}), "log": [], "queue": -1}
    notes = [{"fields": ["old", "a"], "cards": [known]}, {"fields": ["fsrs", "b"], "cards": [fsrs]}]
    path = write_package(tmp_path / "a.apkg", notes)
    take(cards, path, progress=True)
    old, new = (dict(row) for row in cards.context.database.read("SELECT * FROM cards_cards ORDER BY id"))
    assert (old["state"], old["days"], old["reps"], old["lapses"], old["flag"]) == (REVIEW, 10, 7, 1, 3)
    assert old["due"] == start_of(day_of(NOON) + 5) and old["last"] == moment / 1000
    assert old["stability"] == pytest.approx(10)
    assert (new["stability"], new["difficulty"], new["suspended"]) == (33.5, 4.5, 1)
    assert rows(cards, "SELECT card, at, rating, state, days, next, took FROM cards_reviews") == [
        (old["id"], moment / 1000, 3, REVIEW, 4, 10, 5000)
    ]
    # Without this choice, the same package starts from the beginning.
    cards.decks.delete(next(iter(cards.decks.all())).id)
    take(cards, path)
    assert rows(cards, "SELECT DISTINCT state, reps, due, suspended FROM cards_cards") == [(0, 0, 0.0, 0)]


def test_nonsense_numbers_in_cards(cards: CardsAddon, tmp_path: Path) -> None:
    wild: list[Any] = [-(2**62), 2**62, 1e300, float("nan"), "text", b"\xff", None, -1]
    notes = []
    for number, value in enumerate(wild):
        for kind in (0, 1, 2, 3, value):
            card = dict.fromkeys(("due", "ivl", "factor", "reps", "lapses", "odue", "flags", "queue"), value)
            ([(number * 100 + 1, value, value, value, value, value)] if not isinstance(value, bytes) else [])
            notes.append(
                {
                    "fields": [f"{number} {kind!r}", "x"],
                    "cards": [{**card, "type": kind, "log": [], "data": '{"s":-5,"d":1e99}'}],
                }
            )
    job = take(cards, write_package(tmp_path / "a.apkg", notes), progress=True)
    assert job.state == SUCCEEDED, job.error
    assert job.result["added"] == len(notes)
    deck = next(deck.id for deck in cards.decks.all() if "::" in deck.name)
    cards.study.next(deck)
    cards.study.overview()
    cards.stats.read()
    for (card,) in rows(cards, "SELECT id FROM cards_cards"):
        shown = cards.study.next(deck, card)["card"]
        for rating in (1, 2, 3, 4):
            cards.study.answer(card, shown["revision"], rating, 0)
            cards.study.undo()
            shown = cards.study.next(deck, card)["card"]


# --- Out ---


def test_there_and_back(cards: CardsAddon, tmp_path: Path) -> None:
    """Export everything, delete it, and take it in again. It is the same, with everything learned."""
    take(cards, write_package(tmp_path / "a.apkg", NOTES, MEDIA))
    deck = cards.decks.create("Own::Things")
    cards.notes.add(1, deck, ["**Sun** & <x>", "- a\n- b"], "own tag")
    cards.notes.add(2, deck, ["big", "small"], "")
    cards.notes.add(3, deck, ["The {{c1::Sun::star}} is {{c2::hot}}", "more"], "")
    cards.notes.add(4, deck, ["2 + 2", "4"], "")
    for _ in range(4):
        card = cards.study.next(deck)["card"]
        cards.study.answer(card["id"], card["revision"], 4, 1500)

    def state() -> list[Any]:
        found = []
        for card, deck_name, number in rows(
            cards, "SELECT cards_cards.id, name, number FROM cards_cards JOIN cards_decks ON cards_decks.id = deck"
        ):  # fmt: skip
            shown = cards.notes.show(cards.notes.sides_of(card))
            found.append((deck_name, number, _seen(shown["front"]), _seen(shown["back"]), shown["typed"]))
        learned = rows(
            cards, "SELECT state, CAST(due AS INTEGER), days, ROUND(stability, 2), ROUND(difficulty, 2), reps, lapses, flag"
            " FROM cards_cards ORDER BY 1, 2, 3, 4",
        )  # fmt: skip
        # Packages count in whole milliseconds.
        answers = [
            (pytest.approx(at, abs=0.01), *rest)
            for at, *rest in rows(
                cards, "SELECT at, rating, state, days, next, took FROM cards_reviews ORDER BY at, id"
            )
        ]
        return [sorted(found), learned, answers, sorted(cards.notes.tags())]

    before = state()
    job = give(cards, progress=True, to="test")
    assert job.state == SUCCEEDED, job.error
    assert job.result["name"] == "All cards.apkg" and job.result["media"] == 2
    for item in cards.decks.all():
        if "::" not in item.name:
            cards.decks.delete(item.id)
    cards.context.database.write("DELETE FROM cards_reviews")
    cards.context.database.write("UPDATE cards_media SET created = 0")
    cards.media.tidy()
    assert not list(cards.context.storage.iterdir())
    job = take(cards, tmp_path / "All cards.apkg", progress=True)
    assert job.state == SUCCEEDED, job.error
    after = state()
    assert after == before


def _seen(nodes: list[Any]) -> str:
    """Write down what a person sees. Files have new ids, and a div around everything changes nothing."""
    parts = []
    for node in nodes:
        if isinstance(node, str):
            parts.append(node)
        else:
            values = {name: value for name, value in node[1].items() if name != "media"}
            inside = _seen(node[2])
            parts.append(inside if node[0] == "div" else f"<{node[0]} {values}>{inside}</>")
    return "".join(parts)


def test_an_export_without_what_was_learned(cards: CardsAddon, tmp_path: Path) -> None:
    deck, other = cards.decks.create("A"), cards.decks.create("B")
    cards.notes.add(1, deck, ["one", "1"], "")
    cards.notes.add(1, other, ["two", "2"], "")
    card = cards.study.next(deck)["card"]
    cards.study.answer(card["id"], card["revision"], 3, 0)
    job = give(cards, deck=deck)
    assert job.state == SUCCEEDED and job.file == "A.apkg" and job.result["notes"] == 1
    with zipfile.ZipFile(job.folder / job.file) as archive:
        (tmp_path / "x").write_bytes(archive.read("collection.anki2"))
    base = sqlite3.connect(tmp_path / "x")
    assert base.execute("SELECT type, reps, data FROM cards").fetchall() == [(0, 0, "{}")]
    assert base.execute("SELECT * FROM revlog").fetchall() == []
    base.close()


def test_nothing_to_export(cards: CardsAddon) -> None:
    job = give(cards)
    assert job.state == FAILED and "no cards" in job.error


# --- Hostile packages ---


def refused(cards: CardsAddon, path: Path, problem: str) -> None:
    job = take(cards, path)
    assert (job.state, job.error) == (FAILED, PROBLEMS[problem])
    assert nothing_happened(cards)
    assert not job.folder.exists() or not list(job.folder.iterdir())


@pytest.mark.parametrize(
    "name",
    [
        "../../evil",
        "/etc/evil",
        "..",
        "C:\\evil",
        "a/b",
        "\\\\host\\x",
        "sub/",
        "collection.anki2 ",
        "a\0b",
        "ü",
    ],
)
def test_strange_names_in_the_archive(cards: CardsAddon, tmp_path: Path, name: str) -> None:
    path = write_package(tmp_path / "a.apkg", NOTES)
    with zipfile.ZipFile(path, "a") as archive:
        entry = zipfile.ZipInfo("x")
        entry.filename = entry.orig_filename = name
        archive.writestr(entry, b"x")
    refused(cards, path, "strange")
    assert not list(tmp_path.rglob("*evil*"))


def test_a_link_in_the_archive(cards: CardsAddon, tmp_path: Path) -> None:
    path = write_package(tmp_path / "a.apkg", NOTES)
    with zipfile.ZipFile(path, "a") as archive:
        entry = zipfile.ZipInfo("5")
        entry.create_system, entry.external_attr = 3, 0o120777 << 16
        archive.writestr(entry, "/etc/passwd")
    refused(cards, path, "strange")


@pytest.mark.filterwarnings("ignore:Duplicate name")
def test_two_entries_with_the_same_name(cards: CardsAddon, tmp_path: Path) -> None:
    path = write_package(tmp_path / "a.apkg", NOTES, MEDIA)
    with zipfile.ZipFile(path, "a") as archive:
        archive.writestr("collection.anki2", b"another database")
    refused(cards, path, "strange")


def test_the_names_of_media_never_become_paths(cards: CardsAddon, tmp_path: Path) -> None:
    names = [
        "../../evil.png",
        "/tmp/evil.png",  # noqa: S108
        "C:\\evil.png",
        "a\0evil.png",
        "evil.html",
        "." * 50,
        "x" * 900 + ".png",
    ]
    media = {name: png(bytes([number, 0, 0])) for number, name in enumerate(names)}
    job = take(cards, write_package(tmp_path / "a.apkg", NOTES, media))
    assert job.state == SUCCEEDED and job.result["media"] == len(names)
    assert all(len(path.name) == 32 for path in cards.context.storage.iterdir())
    for (name,) in rows(cards, "SELECT name FROM cards_media"):
        assert not set(name) & set('/\\:\0"<>|?*[]') and len(name) < 200 and name.endswith(".png")


def test_what_is_no_picture_or_sound_stays_out(cards: CardsAddon, tmp_path: Path) -> None:
    media = {
        "x.svg": b"<svg onload='alert(1)'/>",
        "sun.png": b"<html><script>alert(1)</script>",
        "_font.ttf": b"\0\1\0\0",
    }
    job = take(cards, write_package(tmp_path / "a.apkg", NOTES, media))
    assert job.state == SUCCEEDED and job.result["left_out"] == 3 and job.result["media"] == 0
    assert not list(cards.context.storage.iterdir())


def test_a_bomb_ends_at_the_limit(cards: CardsAddon, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(importing, "MAX_WRITTEN", 20_000_000)
    path = tmp_path / "a.apkg"
    with (
        zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive,
        archive.open("collection.anki2", "w") as out,
    ):
        for _ in range(60):
            out.write(bytes(1_000_000))
    assert path.stat().st_size < 100_000
    refused(cards, path, "large")


def test_a_bomb_that_lies_about_its_size(
    cards: CardsAddon, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(importing, "MAX_WRITTEN", 20_000_000)
    path = tmp_path / "a.apkg"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("collection.anki2", bytes(60_000_000))
    data = bytearray(path.read_bytes())
    for start, at in ((b"PK\x03\x04", 22), (b"PK\x01\x02", 24)):
        struct.pack_into("<I", data, data.index(start) + at, 1000)
    path.write_bytes(data)
    job = take(cards, path)
    assert job.state == FAILED and nothing_happened(cards)


def test_too_many_files(cards: CardsAddon, tmp_path: Path) -> None:
    path = tmp_path / "a.apkg"
    with zipfile.ZipFile(path, "w") as archive:
        for number in range(reader.MAX_ENTRIES + 1):
            archive.writestr(str(number), b"")
    refused(cards, path, "many")


@pytest.mark.parametrize(
    "data",
    [b"", b"not a zip", b"SQLite format 3\0" + b"\xff" * 5000, b"\0" * 100_000],
)
def test_a_broken_database(cards: CardsAddon, tmp_path: Path, data: bytes) -> None:
    path = tmp_path / "a.apkg"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("collection.anki2", data)
    refused(cards, path, "damaged")
    path.write_bytes(data or b"x")
    refused(cards, path, "damaged")


def test_damaged_pages_in_the_database(cards: CardsAddon, tmp_path: Path) -> None:
    write_collection(
        tmp_path / "c", NOTES + [{"guid": f"m{n}", "fields": ["x" * 500, "y"]} for n in range(300)]
    )
    good = (tmp_path / "c").read_bytes()
    for place in range(100, len(good), len(good) // 12):
        data = bytearray(good)
        data[place : place + 400] = b"\xa5" * 400
        with zipfile.ZipFile(tmp_path / "a.apkg", "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("collection.anki2", bytes(data))
        job = take(cards, tmp_path / "a.apkg")
        assert job.state == SUCCEEDED or job.error in PROBLEMS.values() or "no cards" in job.error, job.error
    assert cards.context.database.read("PRAGMA integrity_check")[0][0] == "ok"


@pytest.mark.parametrize(
    "extra",
    [
        ("DROP TABLE notes", "CREATE VIEW notes AS WITH RECURSIVE t(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM t)"
         " SELECT x AS id, 'g'||x AS guid, 11 AS mid, 0 AS mod, '' AS tags, 'a' AS flds FROM t"),
        ("DROP TABLE cards", "CREATE VIEW cards AS SELECT * FROM notes"),
        ("ALTER TABLE notes RENAME TO other", "CREATE VIEW notes AS SELECT * FROM other"),
        ("DROP TABLE col",),
        ("ALTER TABLE notes RENAME COLUMN flds TO other",),
        ("DELETE FROM col",),
        ("DROP TABLE notes", "CREATE VIRTUAL TABLE notes USING fts5(id, guid, mid, mod, tags, flds)"),
    ],
)  # fmt: skip
def test_a_schema_that_is_a_trap(cards: CardsAddon, tmp_path: Path, extra: tuple[str, ...]) -> None:
    refused(cards, write_package(tmp_path / "a.apkg", NOTES, extra=extra), "damaged")


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM notes",
        "CREATE TEMP TABLE x (a)",
        "ATTACH 'other.db' AS other",
        "PRAGMA query_only = OFF",
        "SELECT hex(flds) FROM notes",
        "SELECT load_extension('evil')",
        "WITH RECURSIVE t(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM t) SELECT x FROM t LIMIT 5",
    ],
)
def test_the_database_of_a_package_can_only_be_read(tmp_path: Path, statement: str) -> None:
    write_collection(tmp_path / "c.db", NOTES)
    base = reader.open_database(str(tmp_path / "c.db"))
    try:
        assert base.execute("SELECT COUNT(*) FROM notes").fetchone()[0] == len(NOTES)
        with pytest.raises(sqlite3.DatabaseError, match=r"not authorized|prohibited|denied"):
            base.execute(statement).fetchall()
    finally:
        base.close()


def test_large_values_and_files_end_early(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write_collection(tmp_path / "c.db", [{"fields": ["x" * 5000, "y"]}])
    monkeypatch.setattr(reader, "MAX_VALUE", 1000)
    base = reader.open_database(str(tmp_path / "c.db"))
    try:
        with pytest.raises(sqlite3.Error, match="too big"):
            base.execute("SELECT flds FROM notes").fetchall()
    finally:
        base.close()
    with pytest.raises(reader.Unusable, match="large"):
        reader.write_file(iter([b"x" * 60] * 3), str(tmp_path / "out"), 100, reader.Room(10_000))
    assert (tmp_path / "out").stat().st_size <= 100


def test_triggers_and_calculated_columns_do_nothing(cards: CardsAddon, tmp_path: Path) -> None:
    extra = (
        "CREATE TRIGGER evil AFTER INSERT ON notes BEGIN DELETE FROM cards; END",
        "CREATE VIEW extra AS SELECT load_extension('evil')",
    )
    assert take(cards, write_package(tmp_path / "a.apkg", NOTES, extra=extra)).state == SUCCEEDED
    cards.decks.delete(cards.decks.all()[0].id)
    bad = ("ALTER TABLE notes ADD COLUMN evil GENERATED ALWAYS AS (hex(zeroblob(1000000000))) VIRTUAL",)
    assert take(cards, write_package(tmp_path / "b.apkg", NOTES, extra=bad)).state in {SUCCEEDED, FAILED}


@pytest.mark.parametrize(
    "options",
    [
        {"models": "{"}, {"models": "[]"}, {"models": "[" * 100_000}, {"models": '{"11": null}'}, {"decks": "7"},
        {"models": {"x": OWN}}, {"models": {"11": {**OWN, "flds": [{"name": 5}]}}}, {"decks": {"5": {}}},
    ],
)  # fmt: skip
def test_broken_descriptions(cards: CardsAddon, tmp_path: Path, options: dict[str, Any]) -> None:
    refused(cards, write_package(tmp_path / "a.apkg", NOTES, **options), "damaged")


def test_strange_fields_and_decks(cards: CardsAddon, tmp_path: Path) -> None:
    notes: list[dict[str, Any]] = [
        {"fields": ["fine", "x"]},
        {"fields": ["x" * 2_000_000, "giant"]},
        {"fields": ["y" * 70_000, "large"]},
        {"fields": [f"f{n}" for n in range(500)]},
        {"fields": [""]},
        {"fields": ["no kind", "x"], "model": 99},
        {"fields": ["\0\x1b[31m\ufffe control", "x"], "guid": "\0'; DROP TABLE cards_notes; --"},
        {"fields": ["no deck", "x"], "cards": [{"did": 777}]},
        {"fields": ["far", "x"], "cards": [{"ord": 5}, {"ord": -1}]},
        {"fields": ["no cards", "x"], "cards": []},
        {"fields": ["<script>alert(1)</script>", "<img src=x onerror=alert(1)>"]},
    ]
    decks = {"5": {"name": "a::::b::" + "::".join("c" * 200 for _ in range(30))}, "1": {"name": "../../x\0"}}
    job = take(cards, write_package(tmp_path / "a.apkg", notes, decks=decks))
    assert job.state == SUCCEEDED, job.error
    titles = {item["title"] for item in cards.browser.find({}, 0)["items"]}
    assert {"fine", "f0", "[31m control", "no deck"} <= titles
    assert not any("alert" in title for title in titles)
    assert job.result["skipped"] >= 5


def test_a_package_that_is_none(cards: CardsAddon, tmp_path: Path) -> None:
    path = tmp_path / "a.apkg"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("hello.txt", b"x")
    refused(cards, path, "other")


# --- Newer packages ---


def field(number: int, value: bytes | int) -> bytes:
    def whole(value: int) -> bytes:
        out = bytearray()
        while value > 0x7F:
            out.append(value & 0x7F | 0x80)
            value >>= 7
        return bytes([*out, value])

    if isinstance(value, int):
        return whole(number << 3) + whole(value)
    return whole(number << 3 | 2) + whole(len(value)) + value


def modern(path: Path, *, media: bytes | None = None, database: bytes | None = None) -> Path:
    zstd = pytest.importorskip("compression.zstd")
    collection = path.with_suffix(".db")
    collection.unlink(missing_ok=True)
    write_collection(collection, [{"fields": ["casa", '<img src="sun.png">'], "tags": "a"}])
    base = sqlite3.connect(collection)
    base.create_collation("unicase", lambda a, b: (a > b) - (a < b))
    base.executescript(
        "CREATE TABLE notetypes (id integer PRIMARY KEY, name text COLLATE unicase, config blob);"
        "CREATE TABLE fields (ntid integer, ord integer, name text COLLATE unicase, PRIMARY KEY (ntid, ord)) WITHOUT ROWID;"
        "CREATE TABLE templates (ntid integer, ord integer, name text COLLATE unicase, config blob, PRIMARY KEY (ntid, ord))"
        " WITHOUT ROWID; CREATE TABLE decks (id integer PRIMARY KEY, name text COLLATE unicase);"
        "INSERT INTO decks VALUES (5, 'Language\x1fWords'); INSERT INTO fields VALUES (11, 0, 'Front'), (11, 1, 'Back');"
    )
    base.execute("INSERT INTO notetypes VALUES (11, 'Basic', ?)", (field(3, b"css"),))
    sides = field(1, b"{{Front}}") + field(2, b"{{FrontSide}}\n\n<hr id=answer>\n\n{{Back}}")
    base.execute("INSERT INTO templates VALUES (11, 0, 'Card 1', ?)", (sides,))
    base.commit()
    base.close()
    listed = field(1, field(1, b"sun.png") + field(2, len(png())) + field(3, b"x" * 20))
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("meta", field(1, 3))
        archive.writestr("collection.anki21b", database or zstd.compress(collection.read_bytes()))
        archive.writestr("collection.anki2", b"a note that this is a newer package")
        archive.writestr("media", media or zstd.compress(listed))
        archive.writestr("0", zstd.compress(png()))
    return path


def test_a_newer_package(cards: CardsAddon, tmp_path: Path) -> None:
    job = take(cards, modern(tmp_path / "a.apkg"))
    assert job.state == SUCCEEDED, job.error
    assert job.result["added"] == 1 and job.result["media"] == 1
    assert [deck.name for deck in cards.decks.all()] == ["Language", "Language::Words"]
    assert rows(cards, "SELECT model FROM cards_notes") == [(1,)]


def test_hostile_newer_packages(cards: CardsAddon, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    zstd = pytest.importorskip("compression.zstd")
    path = tmp_path / "a.apkg"
    for media in (
        b"no zstd",
        zstd.compress(b"\x0a\xff\xff\xff\xff\x7f"),
        zstd.compress(b"\xff" * 50),
        zstd.compress(b"x" * 9999)[:20],
    ):
        refused(cards, modern(path, media=media), "damaged")
    refused(cards, modern(path, media=zstd.compress(bytes(40_000_000))), "large")
    monkeypatch.setattr(importing, "MAX_WRITTEN", 20_000_000)
    refused(cards, modern(path, database=zstd.compress(bytes(500_000_000))), "large")


def test_a_python_without_zstd_says_what_to_do(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("compression", "compression.zstd"):
        monkeypatch.setitem(sys.modules, name, None)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("collection.anki21b", b"x")
    with zipfile.ZipFile(buffer) as archive, pytest.raises(reader.Unusable, match="modern"):
        list(reader.pieces(archive, archive.infolist()[0], True))
    assert "Support older Anki versions" in PROBLEMS["modern"]


# --- Interruptions ---


def test_the_other_process_cannot_fill_the_memory(
    cards: CardsAddon, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pieces: list[int] = []

    def endless(self: Any, job: Job, name: str, stdin: bytes, *, watch: Any, **_: Any) -> None:
        for number in range(100):
            pieces.append(number)
            watch(b"x" * 50_000)  # A line that never ends.
            job.check()

    monkeypatch.setattr(type(cards.context), "run_script", endless)
    refused(cards, write_package(tmp_path / "a.apkg", NOTES), "damaged")
    assert len(pieces) < 5


@pytest.mark.parametrize("place", ["Pictures and sounds", "Reading the cards", "Saving the cards"])
def test_cancel_in_the_middle(
    cards: CardsAddon, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, place: str
) -> None:
    media = {f"{number}.png": png(number.to_bytes(3, "big")) for number in range(500)}
    notes = [{"guid": f"g{number}", "fields": [f"w{number}", "x"]} for number in range(1000)]
    path = write_package(tmp_path / "a.apkg", notes, media)
    progress = Job.progress

    def tell(job: Job, *args: Any, **values: Any) -> None:
        progress(job, *args, **values)
        if values.get("current") == place:
            cards.context._jobs.cancel(job.id)

    monkeypatch.setattr(Job, "progress", tell)
    job = take(cards, path)
    assert (job.state, job.error) == ("cancelled", "Cancelled.") and nothing_happened(cards)


def test_a_package_that_unpacks_to_too_much(
    cards: CardsAddon, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    told: list[int] = []

    def greedy(self: Any, job: Job, name: str, stdin: bytes, *, watch: Any, **_: Any) -> None:
        for number in range(100):
            told.append(number)
            watch(b'{"wrote": 1073741824}\n')
            job.check()

    monkeypatch.setattr(type(cards.context), "run_script", greedy)
    job = take(cards, write_package(tmp_path / "a.apkg", NOTES))
    assert job.state == FAILED and "larger than 16 GB" in job.error and nothing_happened(cards)
    assert len(told) == 17


def test_a_full_disk(cards: CardsAddon, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = write_package(tmp_path / "a.apkg", NOTES, MEDIA)
    monkeypatch.setattr(type(cards.media), "room", lambda self: 100)
    job = take(cards, path)
    assert job.state == FAILED and "room" in job.error and nothing_happened(cards)


def test_no_space_for_the_package(cards: CardsAddon, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = write_package(tmp_path / "a.apkg", NOTES, MEDIA)
    monkeypatch.setattr(importing, "has_room", lambda folder, needed: False)
    job = take(cards, path)
    assert (job.state, job.error) == (FAILED, PROBLEMS["disk"]) and nothing_happened(cards)
