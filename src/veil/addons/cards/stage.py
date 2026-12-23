# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Notes and cards on their way in.

They are gathered in a small database in the folder of the job. That can take its time. Then Veil's own
database takes everything over in a few large steps, completely or not at all, so that nobody else has to
wait for long.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from veil.addons.cards import fsrs
from veil.addons.cards.fsrs import Memory
from veil.addons.cards.media import key_of
from veil.addons.cards.notes import Written
from veil.addons.cards.schedule import (
    DAY,
    LEARNING,
    NEW,
    RELEARNING,
    REVIEW,
    STATE_COLUMNS,
    State,
    day_of,
    start_of,
)
from veil.core.database import Database

_STATE = ", ".join(STATE_COLUMNS)
_TABLES = f"""
CREATE TABLE notes (id INTEGER PRIMARY KEY, guid TEXT UNIQUE, model TEXT, fields TEXT, tags TEXT, title TEXT,
  search TEXT, created REAL, changed REAL, known INTEGER, newer INTEGER DEFAULT 0);
CREATE TABLE cards (id INTEGER PRIMARY KEY, note INTEGER, deck INTEGER, number INTEGER, flag INTEGER, {_STATE});
CREATE TABLE reviews (id INTEGER PRIMARY KEY, card INTEGER, deck INTEGER, at REAL, day INTEGER, rating INTEGER,
  state INTEGER, days INTEGER, next INTEGER, took INTEGER);
CREATE TABLE numbers (note INTEGER, number INTEGER, PRIMARY KEY (note, number)) WITHOUT ROWID;
CREATE TABLE uses (note INTEGER, key TEXT, PRIMARY KEY (note, key)) WITHOUT ROWID;
CREATE TABLE models (key TEXT PRIMARY KEY, id INTEGER) WITHOUT ROWID;
CREATE TABLE decks (key INTEGER PRIMARY KEY, id INTEGER, base INTEGER);
"""


@dataclass
class Taken:
    added: int
    updated: int
    same: int
    cards: int


class Stage:
    def __init__(self, path: Path, created: int, progress: bool, now: float) -> None:
        self._path = path
        self._created = created
        self._progress = progress
        self._now = now
        self._base = sqlite3.connect(path, isolation_level=None)
        self._base.executescript("PRAGMA journal_mode = OFF; PRAGMA synchronous = OFF;" + _TABLES + "BEGIN;")

    def close(self) -> None:
        self._base.close()

    def add(self, guid: str, model: str, changed: int, written: Written, cards: list[list[Any]]) -> bool:
        """Take one note. Return False if none of its cards can be shown, or if it is there already."""
        wanted = {card[1] + 1: card for card in cards if card[1] + 1 in written.cards}
        if not wanted:
            return False
        moment = min(self._now, changed) if changed > 0 else self._now
        done = self._base.execute(
            "INSERT OR IGNORE INTO notes (guid, model, fields, tags, title, search, created, changed)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (guid, model, json.dumps(written.fields, ensure_ascii=False), written.tags, written.title, written.search,
             moment, moment),
        )  # fmt: skip
        if not done.rowcount:
            return False
        note = done.lastrowid
        deck = 0
        for number in written.cards:
            card = wanted.get(number)
            # A card in a filtered deck belongs to its real deck. A missing card goes to the one before it.
            deck = (card[10] or card[0]) if card else deck or next(iter(wanted.values()))[0]
            self._add_card(note, deck, number, card)
        self._base.executemany(
            "INSERT INTO numbers VALUES (?, ?)", [(note, number) for number in written.cards]
        )
        self._base.executemany(
            "INSERT INTO uses VALUES (?, ?)", [(note, key) for key in {*map(key_of, written.media)}]
        )
        return True

    def _add_card(self, note: int | None, deck: int, number: int, card: list[Any] | None) -> None:
        state = learned(card, self._created, self._now) if card and self._progress else State()
        flag = card[11] & 7 if card else 0
        values = (note, deck, number, (flag - 1) % 4 + 1 if flag else 0, *state.row())
        marks = ", ".join("?" * len(values))
        done = self._base.execute(
            f"INSERT INTO cards (note, deck, number, flag, {_STATE}) VALUES ({marks})", values  # noqa: S608
        )  # fmt: skip
        if card and self._progress:
            self._base.executemany(
                "INSERT INTO reviews (card, deck, at, day, rating, state, days, next, took)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [(done.lastrowid, deck, *answer) for answer in self._answers(card[13])],
            )

    def _answers(self, answers: list[list[int]]) -> Iterator[tuple[Any, ...]]:
        first = True
        for at, rating, pause, before, took, kind in answers:
            moment = at / 1000
            if not 1 <= rating <= 4 or kind not in {0, 1, 2} or not 0 < moment <= self._now + DAY:
                continue
            was = NEW if first and kind == 0 else (LEARNING, REVIEW, RELEARNING)[kind]
            first = False
            yield moment, day_of(moment), rating, was, _days(before), _days(pause), max(0, min(took, 60_000))

    @contextmanager
    def _attached(self, database: Database) -> Iterator[None]:
        self._base.execute("COMMIT")
        self._base.close()
        database.write("ATTACH DATABASE ? AS stage", str(self._path))
        try:
            yield
        finally:
            database.write("DETACH DATABASE stage")

    def pour(self, database: Database, find_model: Callable[[str], int], find_deck: Callable[[int], int],
             check: Callable[[], None]) -> Taken:  # fmt: skip
        """Move everything into Veil's database in one transaction."""
        with self._attached(database), database.transaction():
            read, write = database.read, database.write
            for row in read("SELECT DISTINCT model FROM stage.notes"):
                write("INSERT INTO stage.models VALUES (?, ?)", row["model"], find_model(row["model"]))
            write("UPDATE stage.notes SET known = (SELECT id FROM cards_notes WHERE guid = stage.notes.guid)")
            check()
            updated = self._update(database)
            check()
            fresh = "stage.notes.known IS NULL"
            for row in read(
                f"SELECT DISTINCT deck FROM stage.cards JOIN stage.notes ON stage.notes.id = note WHERE {fresh}"  # noqa: S608
            ):  # fmt: skip
                deck = find_deck(row["deck"])
                base = read("SELECT COALESCE(MAX(position), 0) AS n FROM cards_cards WHERE deck = ?", deck)[
                    0
                ]["n"]
                write("INSERT INTO stage.decks VALUES (?, ?, ?)", row["deck"], deck, base)
            note, card = (self._last(database, name) for name in ("cards_notes", "cards_cards"))
            added = write(
                "INSERT INTO cards_notes (id, guid, model, fields, html, tags, title, search, created, changed)"  # noqa: S608
                " SELECT stage.notes.id + ?, guid, stage.models.id, fields, 1, tags, title, search, created, changed"
                f" FROM stage.notes JOIN stage.models ON key = model WHERE {fresh} ORDER BY stage.notes.id", note,
            )  # fmt: skip
            check()
            state = ", ".join(f"stage.cards.{name}" for name in STATE_COLUMNS)
            cards = write(
                f"INSERT INTO cards_cards (id, note, deck, number, position, flag, {_STATE})"  # noqa: S608
                f" SELECT stage.cards.id + ?, note + ?, stage.decks.id, number, base + stage.cards.id, flag, {state}"
                " FROM stage.cards JOIN stage.notes ON stage.notes.id = note JOIN stage.decks ON key = deck"
                f" WHERE {fresh} ORDER BY stage.cards.id", card, note,
            )  # fmt: skip
            check()
            write(
                "INSERT INTO cards_reviews (card, deck, at, day, rating, state, days, next, took)"  # noqa: S608
                " SELECT stage.reviews.card + ?, stage.decks.id, at, day, rating, stage.reviews.state,"
                " stage.reviews.days, next, took FROM stage.reviews JOIN stage.cards ON stage.cards.id = card"
                " JOIN stage.notes ON stage.notes.id = note JOIN stage.decks ON key = stage.cards.deck"
                f" WHERE {fresh} ORDER BY at", card,
            )  # fmt: skip
            write(
                "INSERT OR IGNORE INTO cards_uses SELECT stage.uses.note + ?, cards_media.id FROM stage.uses"  # noqa: S608
                " JOIN stage.notes ON stage.notes.id = note JOIN cards_media ON cards_media.key = stage.uses.key"
                f" WHERE {fresh}", note,
            )  # fmt: skip
            total = read("SELECT COUNT(*) AS n FROM stage.notes")[0]["n"]
            check()
        return Taken(added, updated, total - added - updated, cards)

    @staticmethod
    def _last(database: Database, table: str) -> int:
        """Return the highest number that a table ever gave out."""
        rows = database.read("SELECT seq FROM sqlite_sequence WHERE name = ?", table)
        return int(rows[0]["seq"]) if rows else 0

    @staticmethod
    def _update(database: Database) -> int:
        """Change the text of notes that are there already and older. What was learned stays."""
        write = database.write
        updated = write(
            "UPDATE stage.notes SET newer = 1 WHERE known IS NOT NULL AND EXISTS (SELECT 1 FROM cards_notes"
            " JOIN stage.models ON stage.models.id = cards_notes.model WHERE cards_notes.id = known"
            " AND stage.models.key = stage.notes.model AND stage.notes.changed > cards_notes.changed + 1)"
        )
        if not updated:
            return 0
        write(
            "UPDATE cards_notes SET (fields, html, tags, title, search, changed) ="
            " (SELECT fields, 1, tags, title, search, changed FROM stage.notes WHERE known = cards_notes.id)"
            " WHERE id IN (SELECT known FROM stage.notes WHERE newer = 1)"
        )
        write("DELETE FROM cards_uses WHERE note IN (SELECT known FROM stage.notes WHERE newer = 1)")
        write(
            "INSERT OR IGNORE INTO cards_uses SELECT known, cards_media.id FROM stage.uses"
            " JOIN stage.notes ON stage.notes.id = note JOIN cards_media ON cards_media.key = stage.uses.key"
            " WHERE newer = 1"
        )
        write(
            "INSERT OR IGNORE INTO cards_cards (note, deck, number, position)"
            " SELECT known, (SELECT deck FROM cards_cards WHERE note = known LIMIT 1), number, 0"
            " FROM stage.numbers JOIN stage.notes ON stage.notes.id = note WHERE newer = 1"
        )
        return updated


def _days(value: int) -> int:
    """Anki writes seconds as negative numbers."""
    return max(0, min(value, fsrs.MAX_INTERVAL))


def learned(card: list[Any], created: int, now: float) -> State:
    """Translate what Anki knows about a card. All numbers may be nonsense."""
    kind, queue, due, days, ease, reps, lapses, old_due = card[2:10]
    due = old_due or due
    days = _days(days)
    known = card[12] or [0.0, 0.0, 0.0]
    memory = Memory(min(max(known[0], fsrs.MIN_STABILITY), fsrs.MAX_STABILITY), min(max(known[1], 1.0), 10.0))
    base = State(reps=_days(reps), lapses=_days(lapses), suspended=queue == -1)
    if kind not in {LEARNING, REVIEW, RELEARNING}:
        return replace(base, reps=0, lapses=0)
    last = known[2] if 0 < known[2] <= now else card[13][-1][0] / 1000 if card[13] else 0.0
    last = min(last, now) if last > 0 else None
    if kind == REVIEW:
        day = min(max(day_of(created + 3600) + due, day_of(now) - 3650), day_of(now) + fsrs.MAX_INTERVAL)
        days = max(1, days)
        if not known[0]:
            memory = fsrs.from_old_schedule(days, ease / 1000 if ease else 2.5)
        return replace(
            base, state=REVIEW, days=days, due=start_of(day), memory=memory, last=last or start_of(day - days)
        )
    moment = float(due) if 10**9 < due < now + 30 * DAY else now
    if not known[0]:
        # Without a memory, the next answer starts one, except for a card that was known before.
        memory_or_none = (
            fsrs.from_old_schedule(max(1, days), ease / 1000 if ease else 2.5) if kind == RELEARNING else None
        )
    else:
        memory_or_none = memory
    return replace(base, state=kind, due=moment, memory=memory_or_none, last=last)
