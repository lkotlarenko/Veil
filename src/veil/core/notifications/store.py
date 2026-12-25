# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Notifications in the database: the list, what is planned, and what the owner wants to hear about."""

from __future__ import annotations

import json
import secrets
import sqlite3
from collections.abc import Collection
from dataclasses import dataclass
from typing import Any

from veil.core.database import Database, Migration
from veil.core.notifications.notes import Action, Note, Reminder

MIGRATIONS: tuple[Migration, ...] = (
    # ``due`` is when it was meant to appear, and ``returns`` when it comes back after "later".
    ("CREATE TABLE notifications (id TEXT PRIMARY KEY, owner TEXT NOT NULL, key TEXT NOT NULL, topic TEXT NOT NULL,"
     " title TEXT NOT NULL, text TEXT NOT NULL, private TEXT NOT NULL, path TEXT NOT NULL, actions TEXT NOT NULL,"
     " more INTEGER NOT NULL, created REAL NOT NULL, due REAL NOT NULL, seen INTEGER NOT NULL, returns REAL,"
     " UNIQUE (owner, key))",
     "CREATE INDEX notifications_by_return ON notifications (returns) WHERE returns IS NOT NULL",
     "CREATE TABLE notification_plans (owner TEXT NOT NULL, key TEXT NOT NULL, topic TEXT NOT NULL, at REAL NOT NULL,"
     " title TEXT NOT NULL, text TEXT NOT NULL, private TEXT NOT NULL, path TEXT NOT NULL, actions TEXT NOT NULL,"
     " PRIMARY KEY (owner, key)) WITHOUT ROWID",
     "CREATE INDEX notification_plans_by_time ON notification_plans (at)",
     # Without a topic, a row is about everything that this owner says.
     "CREATE TABLE notification_choices (owner TEXT NOT NULL, topic TEXT NOT NULL, enabled INTEGER NOT NULL,"
     " PRIMARY KEY (owner, topic)) WITHOUT ROWID"),
    # For whom the plans are up to date. ``stamp`` says with which version and in which time zone they were made.
    ("CREATE TABLE notification_stamps (owner TEXT PRIMARY KEY, stamp TEXT NOT NULL, made REAL NOT NULL) WITHOUT ROWID",),
    # What only goes to the list, and never pops up.
    ("CREATE TABLE notification_calm (owner TEXT NOT NULL, topic TEXT NOT NULL, PRIMARY KEY (owner, topic)) WITHOUT ROWID",),
)  # fmt: skip
MAX_LISTED = 200
MAX_LISTED_OF_ONE = 50
MAX_AGE = 30 * 86400.0
MAX_PLANS = 2000  # Of one addon.
BATCH = 100
CLOCK_CHANGED = 120.0
MORE = "+more"  # The note that stands for all others. No addon can use this key.


@dataclass(frozen=True)
class Kept:
    """A notification in the list. ``more`` is how many others it stands for."""

    id: str
    owner: str
    key: str
    topic: str
    title: str
    text: str
    private: str
    path: str
    actions: tuple[Action, ...]
    more: int
    created: float
    due: float
    seen: bool
    returns: float | None


def _texts(note: Note) -> tuple[str, ...]:
    actions = json.dumps([[item.id, item.label] for item in note.actions])
    return note.title, note.text, note.private, note.path, actions


def _actions(text: str) -> tuple[Action, ...]:
    return tuple(Action(action, label) for action, label in json.loads(text))


def _kept(row: sqlite3.Row) -> Kept:
    return Kept(
        row["id"], row["owner"], row["key"], row["topic"], row["title"], row["text"], row["private"], row["path"],
        _actions(row["actions"]), row["more"], row["created"], row["due"], bool(row["seen"]), row["returns"],
    )  # fmt: skip


class Store:
    def __init__(self, database: Database) -> None:
        self._database = database

    # --- The list ---

    def all(self) -> list[Kept]:
        """The newest first. Those that come back later stand at the end."""
        rows = self._database.read(
            "SELECT * FROM notifications ORDER BY returns IS NOT NULL, returns, created DESC, id LIMIT ?", MAX_LISTED
        )  # fmt: skip
        return [_kept(row) for row in rows]

    def find(self, owner: str, key: str) -> Kept | None:
        rows = self._database.read("SELECT * FROM notifications WHERE owner = ? AND key = ?", owner, key)
        return _kept(rows[0]) if rows else None

    def get(self, note_id: str) -> Kept | None:
        rows = self._database.read("SELECT * FROM notifications WHERE id = ?", note_id)
        return _kept(rows[0]) if rows else None

    def put(self, owner: str, note: Note, now: float, *, due: float, more: int = 0) -> Kept:
        """Keep a note. One with the same key makes room for it, and a silent one does not wake up a sleeping one."""
        note_id = secrets.token_hex(8)
        key = note.key or note_id
        with self._database.transaction():
            old = self.find(owner, key)
            returns = old.returns if old and note.silent else None
            self._database.write("DELETE FROM notifications WHERE owner = ? AND key = ?", owner, key)
            self._database.write(
                "INSERT INTO notifications VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)",
                note_id, owner, key, note.topic, *_texts(note), more, now, due, returns,
            )  # fmt: skip
            self._database.write(
                "DELETE FROM notifications WHERE id IN (SELECT id FROM notifications WHERE owner = ?"
                " ORDER BY id = ? DESC, returns IS NOT NULL DESC, created DESC LIMIT -1 OFFSET ?)",
                owner, note_id, MAX_LISTED_OF_ONE,
            )  # fmt: skip
            self._database.write(
                "DELETE FROM notifications WHERE id IN (SELECT id FROM notifications"
                " ORDER BY id = ? DESC, returns IS NOT NULL DESC, created DESC LIMIT -1 OFFSET ?)", note_id, MAX_LISTED,
            )  # fmt: skip
        found = self.get(note_id)
        assert found is not None  # noqa: S101 - the newest one is never the first to go
        return found

    def put_back(self, kept: Kept) -> None:
        """Undo ``take``, unless there is a newer one with the same key."""
        self._database.write(
            "INSERT OR IGNORE INTO notifications VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            kept.id, kept.owner, kept.key, kept.topic, kept.title, kept.text, kept.private, kept.path,
            json.dumps([[item.id, item.label] for item in kept.actions]), kept.more, kept.created, kept.due, kept.seen, kept.returns,
        )  # fmt: skip

    def take(self, note_id: str) -> Kept | None:
        """Remove a note and return it, but only to the first who asks."""
        kept = self.get(note_id)
        return (
            kept if kept and self._database.write("DELETE FROM notifications WHERE id = ?", note_id) else None
        )

    def remove(self, owner: str, key: str) -> bool:
        return self._database.write("DELETE FROM notifications WHERE owner = ? AND key = ?", owner, key) > 0

    def clear(self) -> None:
        self._database.write("DELETE FROM notifications")

    def see_all(self) -> bool:
        return self._database.write("UPDATE notifications SET seen = 1 WHERE seen = 0") > 0

    def sleep(self, note_id: str, until: float) -> bool:
        return (
            self._database.write(
                "UPDATE notifications SET returns = ?, seen = 1 WHERE id = ?", until, note_id
            )
            > 0
        )

    def returning(self, now: float) -> list[Kept]:
        """Bring back what slept long enough."""
        with self._database.transaction():
            rows = self._database.read(
                "SELECT id FROM notifications WHERE returns <= ? ORDER BY returns LIMIT ?", now, BATCH
            )
            for row in rows:
                self._database.write(
                    "UPDATE notifications SET returns = NULL, seen = 0, created = ? WHERE id = ?",
                    now,
                    row["id"],
                )
            return [kept for row in rows if (kept := self.get(row["id"]))]

    def tidy(self, now: float) -> None:
        """Forget what is old. A note from the future comes from a clock that was wrong."""
        self._database.write(
            "DELETE FROM notifications WHERE created NOT BETWEEN ? AND ? AND returns IS NULL",
            now - MAX_AGE, now + 86400,
        )  # fmt: skip

    # --- What is planned ---

    def plan(self, owner: str, reminder: Reminder) -> bool:
        """Remember a reminder. Return whether there was room."""
        with self._database.transaction():
            count = self._database.read(
                "SELECT COUNT(*) AS n FROM notification_plans WHERE owner = ? AND key <> ?", owner, reminder.key
            )[0]["n"]  # fmt: skip
            if count >= MAX_PLANS:
                return False
            self._database.write(
                "INSERT OR REPLACE INTO notification_plans VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                owner, reminder.key, reminder.topic, reminder.at, *_texts(reminder),
            )  # fmt: skip
        return True

    def due(self, now: float) -> list[tuple[str, Reminder]]:
        rows = self._database.read(
            "SELECT * FROM notification_plans WHERE at <= ? ORDER BY at, owner, key LIMIT ?", now, BATCH
        )
        return [
            (
                row["owner"],
                Reminder(
                    row["topic"], row["title"], row["text"], row["private"], row["path"], row["key"],
                    _actions(row["actions"]), at=row["at"],
                ),
            )
            for row in rows
        ]  # fmt: skip

    def drop_plan(self, owner: str, key: str, at: float | None = None) -> None:
        """Forget a reminder. With ``at``, only if nobody planned it for another moment since."""
        self._database.write(
            "DELETE FROM notification_plans WHERE owner = ? AND key = ? AND at = COALESCE(?, at)", owner, key, at
        )  # fmt: skip

    def drop_plans(self, owner: str, topic: str = "") -> None:
        self._database.write(
            "DELETE FROM notification_plans WHERE owner = ? AND ? IN ('', topic)", owner, topic
        )

    def keep_plans_of(self, owners: Collection[str]) -> None:
        """Forget what addons planned that are switched off or gone."""
        rows = self._database.read(
            "SELECT owner FROM notification_plans UNION SELECT owner FROM notification_stamps"
        )
        for row in rows:
            if row["owner"] not in owners:
                self.drop_plans(row["owner"])
                self._database.write("DELETE FROM notification_stamps WHERE owner = ?", row["owner"])

    def planned_as(self, stamp: str, now: float) -> set[str]:
        """Whose plans were made just like now. If the clock shows less than at that time, one of both was wrong."""
        return {
            row["owner"]
            for row in self._database.read(
                "SELECT owner FROM notification_stamps WHERE stamp = ? AND made <= ?",
                stamp,
                now + CLOCK_CHANGED,
            )
        }

    def stamp(self, owner: str, stamp: str, now: float) -> None:
        self._database.write("INSERT OR REPLACE INTO notification_stamps VALUES (?, ?, ?)", owner, stamp, now)

    def forget_stamps(self) -> None:
        self._database.write("DELETE FROM notification_stamps")

    def rest(self) -> None:
        """Nothing is planned any more."""
        with self._database.transaction():
            self._database.write("DELETE FROM notification_plans")
            self.forget_stamps()
            self._database.write(
                "UPDATE notifications SET returns = NULL, seen = 0 WHERE returns IS NOT NULL"
            )

    def next_time(self) -> float | None:
        rows = self._database.read(
            "SELECT MIN(at) AS at FROM (SELECT MIN(at) AS at FROM notification_plans"
            " UNION ALL SELECT MIN(returns) FROM notifications WHERE returns IS NOT NULL)"
        )
        return None if rows[0]["at"] is None else float(rows[0]["at"])

    # --- What the owner wants ---

    def choices(self) -> dict[tuple[str, str], bool]:
        return {
            (row["owner"], row["topic"]): bool(row["enabled"])
            for row in self._database.read("SELECT * FROM notification_choices")
        }

    def calm(self) -> set[tuple[str, str]]:
        """The topics that never pop up."""
        return {
            (row["owner"], row["topic"]) for row in self._database.read("SELECT * FROM notification_calm")
        }

    def make_calm(self, owner: str, topic: str, calm: bool) -> None:
        if calm:
            self._database.write("INSERT OR IGNORE INTO notification_calm VALUES (?, ?)", owner, topic)
        else:
            self._database.write("DELETE FROM notification_calm WHERE owner = ? AND topic = ?", owner, topic)

    def choose(self, owner: str, topic: str, enabled: bool) -> None:
        self._database.write(
            "INSERT OR REPLACE INTO notification_choices VALUES (?, ?, ?)", owner, topic, enabled
        )


def described(kept: Kept) -> dict[str, Any]:
    """What a page gets to know about a note. The owner adds the rest."""
    return {
        "id": kept.id, "title": kept.title, "text": kept.text, "private": kept.private, "more": kept.more,
        "created": kept.created, "due": kept.due, "seen": kept.seen, "returns": kept.returns or 0,
        "actions": [{"id": item.id, "label": item.label} for item in kept.actions],
    }  # fmt: skip
