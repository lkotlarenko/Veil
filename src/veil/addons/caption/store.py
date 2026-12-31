# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The pictures on the page of Caption. Only a small copy of each one is kept, so that people recognise it."""

from __future__ import annotations

import secrets
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.security.files import private_folder

MIGRATIONS: tuple[Migration, ...] = (
    (
        "CREATE TABLE caption_pictures (id INTEGER PRIMARY KEY AUTOINCREMENT, print TEXT NOT NULL UNIQUE, name TEXT NOT NULL,"
        " size INTEGER NOT NULL, added REAL NOT NULL)",
    ),
    ("ALTER TABLE caption_pictures ADD COLUMN film TEXT NOT NULL DEFAULT ''",),
)
MAX_PICTURES = 2000


class CaptionPictures:
    def __init__(
        self, database: Database, folder: Path, changed: Callable[[], None], clock: Callable[[], float] = time.time
    ) -> None:  # fmt: skip
        self._database = database
        self._folder = folder
        self._changed = changed
        self._clock = clock

    def file(self, number: int) -> Path:
        return self._folder / "pictures" / f"{number}.jpg"

    def get(self, number: int) -> Any:
        rows = self._database.read("SELECT * FROM caption_pictures WHERE id = ?", number)
        if not rows or not self.file(number).is_file():
            raise Problem("This picture is no longer here.", status=404)
        return rows[0]

    def known(self, print_: str) -> int:
        """Return the number of a picture that is here already, or 0."""
        rows = self._database.read("SELECT id FROM caption_pictures WHERE print = ?", print_)
        return int(rows[0]["id"]) if rows and self.file(rows[0]["id"]).is_file() else 0

    def again(self, number: int, name: str, film: str) -> None:
        """Somebody brought the same picture once more, so it is the newest."""
        self._database.write("UPDATE caption_pictures SET added = ?, name = ?, film = ? WHERE id = ?", self._clock(), name, film, number)  # fmt: skip
        self._changed()

    def add(self, print_: str, name: str, small: bytes, film: str) -> int:
        """Keep a small copy of a new picture. ``film`` is where a video is, because only one picture of it is kept."""
        folder = private_folder(self._folder / "pictures")
        with self._database.transaction():
            self._database.write(
                "DELETE FROM caption_pictures WHERE print = ?", print_
            )  # Its copy is missing.
            if self._database.read("SELECT COUNT(*) AS n FROM caption_pictures")[0]["n"] >= MAX_PICTURES:
                raise Problem(t("Caption keeps up to {most} pictures. Remove some first.", most=MAX_PICTURES), status=507)  # fmt: skip
            self._database.write(
                "INSERT INTO caption_pictures (print, name, size, added, film) VALUES (?, ?, ?, ?, ?)",
                print_, name[:255], len(small), self._clock(), film,
            )  # fmt: skip
            number = int(
                self._database.read("SELECT id FROM caption_pictures WHERE print = ?", print_)[0]["id"]
            )
            new = folder / f".{secrets.token_hex(8)}"
            try:
                new.write_bytes(small)
                new.replace(self.file(number))
            finally:
                new.unlink(missing_ok=True)
        self._changed()
        return number

    def remove(self, numbers: Sequence[int]) -> None:
        for number in numbers:
            self._database.write("DELETE FROM caption_pictures WHERE id = ?", number)
            self.file(number).unlink(missing_ok=True)
        self._changed()

    def list(self, words: Sequence[str], told: Callable[[str], Sequence[str]], start: int, limit: int) -> tuple[list[Any], int]:  # fmt: skip
        """Return the newest pictures whose name or texts have all of the words, and how many there are."""
        rows = self._database.read("SELECT * FROM caption_pictures ORDER BY added DESC, id DESC")
        for word in words:
            fitting = set(told(word))
            rows = [row for row in rows if word in row["name"].casefold() or str(row["id"]) in fitting]
        return rows[start : start + limit], len(rows)
