# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The notes in the database. Two devices may change the same note, so every change says which version it is based on."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from datetime import date, timedelta
from typing import Any

from veil.addons.notes.attached import AttachedStore
from veil.addons.notes.texts import excerpt, line, searchable, tidy, without_files
from veil.core.database import Database, Migration
from veil.core.errors import Problem

MIGRATION: Migration = (
    "CREATE TABLE notes_notes (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, body TEXT NOT NULL,"
    " folder TEXT NOT NULL, tags TEXT NOT NULL, pinned INTEGER NOT NULL, created REAL NOT NULL, changed REAL NOT NULL,"
    " version INTEGER NOT NULL, words TEXT NOT NULL)",
    "CREATE INDEX notes_by_change ON notes_notes (pinned, changed)",
    "CREATE TABLE notes_clips (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, pinned INTEGER NOT NULL,"
    " created REAL NOT NULL, expires REAL)",
)
MAX_NOTES = 10_000
MAX_BODY = 400_000  # Characters.
MAX_ALL = 200_000_000
MAX_TITLE, MAX_FOLDER, MAX_TAG, MAX_TAGS = 200, 60, 40, 20
MAX_WORDS = 10
PAGE = 60


class NoteStore:
    """All methods may be called by any thread."""

    def __init__(self, database: Database, changed: Callable[[], None], attached: Sequence[AttachedStore]) -> None:  # fmt: skip
        self._database = database
        self._attached = attached  # Pictures and sounds.
        self._changed = changed
        self._lock = threading.RLock()

    def find(self, search: str, folder: str, tag: str, start: int, limit: int = PAGE) -> dict[str, Any]:
        """Return notes without their whole text. Every word must be somewhere in the note."""
        where, values = ["1"], []
        for word in searchable(search).split()[:MAX_WORDS]:
            where.append("instr(words, ?) > 0")
            values.append(word)
        if folder:
            where.append("folder = ?")
            values.append(folder)
        if tag:
            where.append("EXISTS (SELECT 1 FROM json_each(tags) WHERE value = ?)")
            values.append(tag)
        chosen = " AND ".join(where)
        rows = self._database.read(
            "SELECT id, title, substr(body, 1, 800) AS start, length(CAST(body AS BLOB)) AS size, folder, tags, pinned, changed, version"  # noqa: S608 - fixed texts
            f" FROM notes_notes WHERE {chosen} ORDER BY pinned DESC, changed DESC, id DESC LIMIT ? OFFSET ?",
            *values, limit, max(0, start),
        )  # fmt: skip
        total = self._database.read(f"SELECT COUNT(*) AS n FROM notes_notes WHERE {chosen}", *values)[0]["n"]  # noqa: S608 - fixed texts
        notes = [
            {"id": row["id"], "title": row["title"], "excerpt": excerpt(row["start"]), "size": row["size"],
             "folder": row["folder"], "tags": json.loads(row["tags"]), "pinned": bool(row["pinned"]),
             "changed": row["changed"], "version": row["version"]}
            for row in rows
        ]  # fmt: skip
        return {"notes": notes, "total": total}

    def groups(self) -> dict[str, Any]:
        """The folders and tags in use, with the number of notes."""
        folders = self._database.read(
            "SELECT folder AS name, COUNT(*) AS count FROM notes_notes WHERE folder != '' GROUP BY folder ORDER BY folder COLLATE NOCASE"
        )
        tags = self._database.read(
            "SELECT value AS name, COUNT(*) AS count FROM notes_notes, json_each(tags) GROUP BY value ORDER BY value COLLATE NOCASE LIMIT 500"
        )
        return {"folders": [dict(row) for row in folders], "tags": [dict(row) for row in tags]}

    def with_days(self, first: date, last: date) -> Iterator[dict[str, Any]]:
        """Notes in which a day between two days may be written, one after the other."""
        months = {(first + timedelta(days=days)).isoformat()[:8] for days in range((last - first).days + 1)}
        looks = " OR ".join(["instr(title, ?) OR instr(body, ?)"] * len(months))
        for row in self._database.read(
            f"SELECT id FROM notes_notes WHERE {looks} ORDER BY id", *(month for month in sorted(months) for _ in range(2))  # noqa: S608 - only question marks
        ):  # fmt: skip
            for note in self._database.read("SELECT id, title, body FROM notes_notes WHERE id = ?", row["id"]):  # fmt: skip
                yield dict(note)

    def get(self, note_id: int) -> dict[str, Any]:
        rows = self._database.read("SELECT * FROM notes_notes WHERE id = ?", note_id)
        if not rows:
            raise Problem("This note no longer exists.", status=404, code="gone")
        row = rows[0]
        return {
            "id": row["id"], "title": row["title"], "body": row["body"], "folder": row["folder"], "tags": json.loads(row["tags"]),
            "pinned": bool(row["pinned"]), "created": row["created"], "changed": row["changed"], "version": row["version"],
        }  # fmt: skip

    def save(self, data: dict[str, Any]) -> dict[str, Any]:
        """Make a note, or change the parts of one that are given."""
        note_id = data.get("id")
        with self._lock, self._database.transaction():
            now = time.time()
            if note_id is None:
                if self._database.read("SELECT COUNT(*) AS n FROM notes_notes")[0]["n"] >= MAX_NOTES:
                    raise Problem(
                        f"Notes holds up to {MAX_NOTES:,} notes. Delete some of them first.", status=507
                    )
                old: dict[str, Any] = {"title": "", "body": "", "folder": "", "tags": [], "pinned": False}
                old |= {"created": now, "changed": now, "version": 0}
            else:
                if not isinstance(note_id, int) or isinstance(note_id, bool):
                    raise Problem("This note no longer exists.", status=404, code="gone")
                old = self.get(note_id)
                if data.get("version") != old["version"]:
                    raise Problem("This note was changed on another device.", status=409, code="changed")
            new = {**old, **_checked(data)}
            self._check_room(len(new["body"]) - len(old["body"]))
            # Pinning is no change of the note, so its date stays.
            written = any(new[name] != old[name] for name in ("title", "body", "folder", "tags"))
            values = (
                new["title"], new["body"], new["folder"], json.dumps(new["tags"], ensure_ascii=False), new["pinned"], old["created"],
                now if written else old["changed"], old["version"] + 1,
                searchable(new["title"], without_files(new["body"]), new["folder"], *new["tags"]),
            )  # fmt: skip
            if note_id is None:
                rows = self._database.read(
                    "INSERT INTO notes_notes (title, body, folder, tags, pinned, created, changed, version, words)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
                    *values,
                )
                note_id = rows[0]["id"]
            else:
                self._database.write(
                    "UPDATE notes_notes SET title = ?, body = ?, folder = ?, tags = ?, pinned = ?, created = ?, changed = ?,"
                    " version = ?, words = ? WHERE id = ?",
                    *values, note_id,
                )  # fmt: skip
            for store in self._attached:
                store.note_saved(note_id, new["body"])
        self._changed()
        return self.get(note_id)

    def _check_room(self, more: int) -> None:
        if more <= 0:
            return
        used = self._database.read("SELECT COALESCE(SUM(length(body)), 0) AS n FROM notes_notes")[0]["n"]
        if used + more > MAX_ALL:
            raise Problem("There is no more room for notes. Delete some of them first.", status=507)

    def remove(self, ids: Sequence[object]) -> None:
        gone: list[str] = []
        with self._database.transaction():
            for note_id in ids:
                if isinstance(note_id, int) and not isinstance(note_id, bool):
                    gone += [name for store in self._attached for name in store.of_note(note_id)]
                    self._database.write("DELETE FROM notes_notes WHERE id = ?", note_id)
        for store in self._attached:
            store.released(gone)
        self._changed()


def _checked(data: dict[str, Any]) -> dict[str, Any]:
    """Return the given parts of a note in the form in which they are stored."""
    new: dict[str, Any] = {}
    for name, most in (("title", MAX_TITLE), ("folder", MAX_FOLDER)):
        if name in data:
            if not isinstance(data[name], str):
                raise Problem("Veil could not read this request.")
            new[name] = line(data[name], most)
    if "body" in data:
        body = data["body"]
        if not isinstance(body, str):
            raise Problem("Veil could not read this request.")
        if len(body) > MAX_BODY:
            raise Problem(f"A note can have up to {MAX_BODY:,} characters.", status=413)
        new["body"] = tidy(body, MAX_BODY)
    if "tags" in data:
        tags = data["tags"]
        if (
            not isinstance(tags, list)
            or len(tags) > MAX_TAGS
            or not all(isinstance(tag, str) for tag in tags)
        ):
            raise Problem(f"A note can have up to {MAX_TAGS} tags.")
        new["tags"] = list(dict.fromkeys(tag for tag in (line(tag, MAX_TAG).lower() for tag in tags) if tag))
    if "pinned" in data:
        new["pinned"] = data["pinned"] is True
    return new
