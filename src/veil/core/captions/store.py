# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Keeps descriptions. They belong to the content of a file, not to its name or its place."""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

from veil.core.captions.spoken import TABLE, SpeechStore
from veil.core.captions.words import MAX_TAG, MAX_TAGS, MAX_TEXT, NOTE, STYLES, TAGS, split_tags
from veil.core.database import Database, Migration
from veil.core.errors import Problem

MIGRATIONS: tuple[Migration, ...] = (
    (
        "CREATE TABLE captions (print TEXT NOT NULL, style TEXT NOT NULL, language TEXT NOT NULL, text TEXT NOT NULL,"
        " search TEXT NOT NULL, model TEXT NOT NULL, locked INTEGER NOT NULL, changed REAL NOT NULL,"
        " PRIMARY KEY (print, style, language)) WITHOUT ROWID",
        # Which files have this content. ``stamp`` tells whether the file is still the same.
        "CREATE TABLE caption_files (source TEXT NOT NULL, item TEXT NOT NULL, print TEXT NOT NULL, stamp TEXT NOT NULL,"
        " PRIMARY KEY (source, item)) WITHOUT ROWID",
        "CREATE INDEX caption_files_by_print ON caption_files (print)",
        "CREATE INDEX caption_files_by_stamp ON caption_files (stamp)",
    ),
    (TABLE,),
)
PIECE = 1024**2
WHOLE = 16 * PIECE  # Of larger files, only the beginning, the middle and the end are read.
MAX_CAPTIONS = 500_000


def stamp_of(size: int, modified: float) -> str:
    """What a file keeps when it is renamed. Two files of the same size from the same moment are hardly ever different."""
    return f"{size}:{modified:.3f}"


def fingerprint(path: Path) -> str:
    """Name the content of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as file:
        size = path.stat().st_size
        digest.update(f"{size}:".encode())
        if size <= WHOLE:
            while piece := file.read(PIECE):
                digest.update(piece)
        else:
            for start in (0, size // 2, size - PIECE):
                file.seek(start)
                digest.update(file.read(PIECE))
    return digest.hexdigest()


def _plain(text: str) -> str:
    return text.casefold()


class CaptionStore:
    """All methods may be called by any thread."""

    def __init__(self, database: Database, clock: Callable[[], float] = time.time) -> None:
        self._database = database
        self._clock = clock
        self.spoken = SpeechStore(database, clock)

    # --- Which file has which content ---

    def print_of(self, source: str, item: str, path: Path, *, keep: bool = True) -> str:
        """Return the name of the content of a file. It is only read again after the file changed."""
        info = path.stat()
        stamp = stamp_of(info.st_size, info.st_mtime)
        rows = self._database.read("SELECT print, stamp FROM caption_files WHERE source = ? AND item = ?", source, item)  # fmt: skip
        if rows and rows[0]["stamp"] == stamp:
            return str(rows[0]["print"])
        found = fingerprint(path)
        if rows or (keep and self.has_any(found)):
            self.remember(source, item, found, stamp)
        return found

    def remember(self, source: str, item: str, print_: str, stamp: str) -> None:
        self._database.write(
            "INSERT INTO caption_files VALUES (?, ?, ?, ?) ON CONFLICT DO UPDATE SET print = excluded.print, stamp = excluded.stamp",
            source, item, print_, stamp,
        )  # fmt: skip

    def carry_over(self, source: str, item: str, path: Path) -> None:
        """A file got a smaller version of itself as its new content. Its words belong to that one, too."""
        rows = self._database.read(
            "SELECT print FROM caption_files WHERE source = ? AND item = ?", source, item
        )
        if not rows or not self.has_any(old := str(rows[0]["print"])):
            return
        info, new = path.stat(), fingerprint(path)
        with self._database.transaction():
            self._database.write(
                "INSERT OR IGNORE INTO captions (print, style, language, text, search, model, locked, changed)"
                " SELECT ?, style, language, text, search, model, locked, changed FROM captions WHERE print = ?", new, old,
            )  # fmt: skip
            self._database.write(
                "INSERT OR IGNORE INTO caption_speech (print, track, language, lines, search, model, locked, changed)"
                " SELECT ?, track, language, lines, search, model, locked, changed FROM caption_speech WHERE print = ?", new, old,
            )  # fmt: skip
            self.remember(source, item, new, stamp_of(info.st_size, info.st_mtime))

    def recognise(self, source: str, files: Iterable[tuple[str, str]], find: Callable[[str], Path | None]) -> int:  # fmt: skip
        """Find out which of these new files are old ones with another name: ``files`` has their ids and stamps.

        So the words of a file are found after somebody renamed it with another program. Return how many there were.
        Two files can have the same stamp, so the content decides. ``find`` opens only those few that may fit.
        """
        prints: dict[str, set[str]] = {}
        known = set()
        for row in self._database.read("SELECT source, item, print, stamp FROM caption_files"):
            prints.setdefault(row["stamp"], set()).add(row["print"])
            if row["source"] == source:
                known.add(row["item"])
        count = 0
        for item, stamp in files:
            if item in known or stamp not in prints or (path := find(item)) is None:
                continue
            try:
                found = fingerprint(path)
            except OSError:
                continue
            self.remember(source, item, found, stamp)
            count += found in prints[stamp]
        return count

    def is_empty(self) -> bool:
        return not self._database.read("SELECT 1 FROM captions LIMIT 1") and self.spoken.is_empty()

    # --- The words ---

    def has_any(self, print_: str) -> bool:
        """Tell whether a description or subtitles belong to this content."""
        return bool(self._database.read("SELECT 1 FROM captions WHERE print = ? UNION ALL SELECT 1 FROM caption_speech WHERE print = ? LIMIT 1", print_, print_))  # fmt: skip

    def all(self, print_: str) -> list[dict[str, Any]]:
        """Return everything that is known about one content, the newest first."""
        rows = self._database.read(
            "SELECT style, language, text, model, locked, changed FROM captions WHERE print = ? ORDER BY changed DESC, style", print_
        )  # fmt: skip
        return [
            {"style": row["style"], "language": row["language"], "text": row["text"], "model": row["model"],
             "locked": bool(row["locked"]), "changed": int(row["changed"])}
            for row in rows
        ]  # fmt: skip

    def get(self, print_: str, style: str, language: str) -> dict[str, Any] | None:
        return next((one for one in self.all(print_) if one["style"] == style and one["language"] == language), None)  # fmt: skip

    def write(self, print_: str, style: str, language: str, text: str, model: str) -> bool:
        """Save what a model wrote. What a person wrote or locked always stays. Return whether it was saved."""
        with self._database.transaction():
            known = self.get(print_, style, language)
            if known is not None and known["locked"]:
                return False
            self._put(print_, style, language, text, model, locked=False)
        return True

    def edit(self, print_: str, style: object, language: object, text: object, locked: object) -> None:
        """Save what a person wrote. An empty text deletes it."""
        if not isinstance(style, str) or style not in {*STYLES, NOTE} or not isinstance(language, str) or len(language) > 10:  # fmt: skip
            raise Problem("Choose what kind of text it is.")
        if not isinstance(text, str) or len(text) > MAX_TEXT:
            raise Problem("This text is too long.")
        text = "\n".join(" ".join(line.split()) for line in text.strip().splitlines())
        if any(not sign.isprintable() and sign != "\n" for sign in text):
            raise Problem("This text has signs that cannot be saved.")
        if style == TAGS:
            if any(len(part.strip()) > MAX_TAG for part in text.replace("\n", ",").split(",")) or text.count(",") >= MAX_TAGS:  # fmt: skip
                raise Problem("Use up to 12 short words with commas between them.")
            text = ", ".join(split_tags(text))
        with self._database.transaction():
            if not text:
                self._database.write("DELETE FROM captions WHERE print = ? AND style = ? AND language = ?", print_, style, language)  # fmt: skip
                return
            known = self.get(print_, style, language)
            model = str(known["model"]) if known is not None and known["text"] == text else ""
            self._put(print_, style, language, text, model, locked=locked is not False or style == NOTE)

    def _put(self, print_: str, style: str, language: str, text: str, model: str, *, locked: bool) -> None:
        if not self.has_any(print_) and self._database.read("SELECT COUNT(*) AS n FROM captions")[0]["n"] >= MAX_CAPTIONS:  # fmt: skip
            raise Problem("Veil keeps no more descriptions than this. Delete some first.")
        self._database.write(
            "INSERT INTO captions VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO UPDATE SET text = excluded.text,"
            " search = excluded.search, model = excluded.model, locked = excluded.locked, changed = excluded.changed",
            print_, style, language, text, _plain(text), model, locked, self._clock(),
        )  # fmt: skip

    # --- Finding ---

    def matching(self, source: str, words: Sequence[str], limit: int = 100_000) -> dict[str, str]:
        """Return the files of an addon whose descriptions have all of these words, each with the best of its texts."""
        if not words:
            return {}
        # Every word may be in another text of the same picture.
        each = " AND ".join(
            "(EXISTS (SELECT 1 FROM captions AS c WHERE c.print = f.print AND instr(c.search, ?))"
            " OR EXISTS (SELECT 1 FROM caption_speech AS s WHERE s.print = f.print AND instr(s.search, ?)))" for _ in words
        )  # fmt: skip
        plain = [_plain(word) for word in words]
        rows = self._database.read(
            f"SELECT f.item AS item, f.print AS print, (SELECT text FROM captions AS c WHERE c.print = f.print ORDER BY instr(c.search, ?) = 0, c.style = '{TAGS}',"  # noqa: S608 - only question marks and a constant
            f" c.changed DESC LIMIT 1) AS text FROM caption_files AS f WHERE f.source = ? AND {each} LIMIT ?",
            plain[0], source, *(word for word in plain for _ in range(2)), limit,
        )  # fmt: skip
        return {
            str(row["item"]): str(row["text"] or self.spoken.line_with(row["print"], plain)) for row in rows
        }

    def items_with(self, source: str, word: str) -> list[str]:
        """Return the files of an addon with this word in one of their descriptions."""
        rows = self._database.read(
            "SELECT item FROM caption_files WHERE source = ? AND print IN (SELECT print FROM captions WHERE instr(search, ?) > 0"
            " UNION SELECT print FROM caption_speech WHERE instr(search, ?) > 0)",
            source, _plain(word), _plain(word),
        )  # fmt: skip
        return [str(row["item"]) for row in rows]

    def items_having(self, source: str, *, spoken: bool) -> list[str]:
        """Return the files of an addon that have a description, or subtitles."""
        rows = self._database.read(
            f"SELECT item FROM caption_files WHERE source = ? AND print IN (SELECT print FROM {'caption_speech' if spoken else 'captions'})",  # noqa: S608 - two constants
            source,
        )  # fmt: skip
        return [str(row["item"]) for row in rows]

    def described(self, source: str) -> int:
        return int(self._database.read("SELECT COUNT(*) AS n FROM caption_files WHERE source = ?", source)[0]["n"])  # fmt: skip

    def count(self) -> dict[str, int]:
        """How much there is in all, and how much of it was written or approved by a person."""
        row = self._database.read("SELECT COUNT(DISTINCT print) AS pictures, COUNT(*) AS texts, COALESCE(SUM(locked), 0) AS locked FROM captions")[0]  # fmt: skip
        return {"pictures": row["pictures"], "texts": row["texts"], "locked": row["locked"]}

    def written_on(self, first: float, last: float) -> list[Any]:
        return self._database.read(
            "SELECT date(changed, 'unixepoch', 'localtime') AS day, COUNT(*) AS n FROM captions WHERE changed BETWEEN ? AND ? GROUP BY day",
            first, last,
        )  # fmt: skip
