# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What pictures and sounds in notes and in shared texts have in common.

A note names such a file by its id: ``![Name](image:0123…)``. A file that nothing shows any more is deleted: at once if
its last note or shared text was deleted, and after a day if somebody took it out of a note, because they may put it back.
"""

from __future__ import annotations

import re
import shutil
import threading
import time
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import ClassVar

from veil.addons.notes.texts import line
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.security.files import private_folder

GRACE = 86400.0
_ID = re.compile(r"[0-9a-f]{32}")


class AttachedStore:
    """All methods may be called by any thread. Each file has a folder of its own, with its id as the name.

    ``word`` is what notes call the file, and the name of its column. ``table`` has one row for each file, and
    ``links`` tells which note shows which one.
    """

    word: ClassVar[str]
    table: ClassVar[str]
    links: ClassVar[str]
    missing: ClassVar[str]
    most_in_note: ClassVar[int] = 0  # 0 is as many as fit into the text.

    def __init__(self, database: Database, folder: Path) -> None:
        self._database = database
        self._folder = private_folder(folder)
        self._lock = threading.RLock()
        self._written = re.compile(rf"\]\({self.word}:([0-9a-f]{{32}})\)")
        self._used = (
            f"(EXISTS (SELECT 1 FROM {self.links} WHERE {self.word} = {self.table}.id)"  # noqa: S608 - fixed names
            f" OR EXISTS (SELECT 1 FROM notes_clips WHERE {self.word} = {self.table}.id))"
        )
        self.tidy()
        known = {row["id"] for row in database.read(f"SELECT id FROM {self.table}")}  # noqa: S608 - fixed name
        for entry in self._folder.iterdir():  # What an interrupted change left behind.
            ours = _ID.fullmatch(entry.name) or entry.name.startswith("new-")
            if entry.name not in known and ours and not entry.is_symlink():
                shutil.rmtree(entry, ignore_errors=True)

    def shown_in(self, body: str) -> set[str]:
        """The ids of all such files that a text shows."""
        return set(self._written.findall(body))

    def _path(self, file_id: str, name: str) -> Path:
        path = self._folder / file_id / name
        if not path.is_file():
            raise Problem(self.missing, status=404, code="gone")
        return path

    def _exists(self, file_id: str) -> bool:
        return bool(self._database.read(f"SELECT 1 FROM {self.table} WHERE id = ?", file_id))  # noqa: S608 - fixed name

    def _used_room(self) -> tuple[int, int]:
        """How many files there are, and how many bytes."""
        row = self._database.read(
            f"SELECT COUNT(*) AS n, COALESCE(SUM(size), 0) AS size FROM {self.table}"  # noqa: S608 - fixed name
        )[0]
        return row["n"], row["size"]

    # --- What is shown ---

    def note_saved(self, note: int, body: str) -> None:
        """Remember what a note shows. Call this inside of the transaction that saves it."""
        now, before = self.shown_in(body), self.of_note(note)
        if self.most_in_note and len(now) > self.most_in_note and len(now) > len(before):
            raise Problem(
                t(
                    "A note can have up to {most_in_note} {word}s.",
                    most_in_note=self.most_in_note,
                    word=self.word,
                ),
                status=413,
            )
        for file_id in now - before:
            if self._exists(file_id):
                self._database.write(
                    f"INSERT INTO {self.links} (note, {self.word}) VALUES (?, ?)",  # noqa: S608 - fixed names
                    note, file_id,
                )  # fmt: skip
        for file_id in before - now:
            self._database.write(
                f"DELETE FROM {self.links} WHERE note = ? AND {self.word} = ?",  # noqa: S608 - fixed names
                note, file_id,
            )  # fmt: skip
        if now != before:
            self._mark_loose()

    def of_note(self, note: int) -> set[str]:
        rows = self._database.read(f"SELECT {self.word} AS id FROM {self.links} WHERE note = ?", note)  # noqa: S608 - fixed names
        return {row["id"] for row in rows}

    def _mark_loose(self) -> None:
        self._database.write(
            f"UPDATE {self.table} SET loose = NULL WHERE loose IS NOT NULL AND {self._used}"  # noqa: S608 - fixed names
        )
        self._database.write(
            f"UPDATE {self.table} SET loose = ? WHERE loose IS NULL AND NOT {self._used}",  # noqa: S608 - fixed names
            time.time(),
        )

    def released(self, files: Iterable[str]) -> None:
        """Something that showed these files was deleted. Delete those that nothing else shows."""
        for file_id in set(files) - {""}:
            self._delete(file_id)

    def tidy(self) -> None:
        """Delete what nothing has shown for a day."""
        self._mark_loose()
        for row in self._database.read(f"SELECT id FROM {self.table} WHERE loose < ?", time.time() - GRACE):  # noqa: S608 - fixed name
            self._delete(row["id"])

    def _delete(self, file_id: str) -> None:
        with self._lock:
            if self._database.write(f"DELETE FROM {self.table} WHERE id = ? AND NOT {self._used}", file_id):  # noqa: S608 - fixed names
                shutil.rmtree(self._folder / file_id, ignore_errors=True)


def clean_name(name: str, endings: Mapping[str, str], usual: str) -> str:
    """A name without an ending and without signs that mean something in a note or in a folder."""
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f\[\]()`!]', " ", name)
    stem, dot, ending = name.rpartition(".")
    if dot and f".{ending.lower()}" in endings:
        name = stem
    return line(name, 80).strip(" .") or usual
