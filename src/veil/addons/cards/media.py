# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The pictures and sounds of cards.

On the disk, a file only has a random id. Its name is a text in the database, with which the cards
mention it. What it is comes from its first bytes, never from its name.
"""

from __future__ import annotations

import errno
import hashlib
import os
import re
import shutil
import threading
import time
import unicodedata
import uuid
from collections.abc import Callable, Iterable
from pathlib import Path

from veil.addons.cards.content import Media
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.jobs import DISK_RESERVE
from veil.core.zipping import safe_name, unique
from veil.security.files import replace
from veil.security.paths import new_file_flags, resolve_inside

MAX_FILES = 100_000
TIDY = 2000  # Files that are deleted at once. The rest goes the next time.
MAX_FILE = 100 * 1000**2
CHUNK = 1024 * 1024
UNUSED = 86400.0  # Seconds after which a file goes that no card uses, for example because nobody saved.
_ID = re.compile(r"[0-9a-f]{32}")
ENDINGS = {
    "image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp", "image/bmp": ".bmp",
    "image/avif": ".avif", "audio/mpeg": ".mp3", "audio/ogg": ".ogg", "audio/flac": ".flac",
    "audio/wav": ".wav", "audio/mp4": ".m4a", "audio/aac": ".aac",
}  # fmt: skip


def type_of(head: bytes) -> str:
    """Return the type that the first bytes show, or nothing. SVG is missing on purpose: it can hold scripts."""
    for start, name in (
        (b"\x89PNG\r\n\x1a\n", "image/png"),
        (b"\xff\xd8\xff", "image/jpeg"),
        (b"GIF87a", "image/gif"),
        (b"GIF89a", "image/gif"),
        (b"ID3", "audio/mpeg"),
        (b"OggS", "audio/ogg"),
        (b"fLaC", "audio/flac"),
    ):
        if head.startswith(start):
            return name
    if head[:4] == b"RIFF":
        return {b"WEBP": "image/webp", b"WAVE": "audio/wav"}.get(head[8:12], "")
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        return (
            "image/avif"
            if brand in {b"avif", b"avis"}
            else "audio/mp4"
            if brand in {b"M4A ", b"M4B "}
            else ""
        )
    if head[:2] == b"BM" and head[6:10] == b"\0\0\0\0":
        return "image/bmp"
    if len(head) > 2 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0:
        layer = head[1] >> 1 & 3
        return "audio/aac" if layer == 0 else "audio/mpeg"
    return ""


def key_of(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


def clean_media_name(name: str, media_type: str) -> str:
    """Return a name that cannot be mistaken for the text around it, with the ending of its real type."""
    stem = re.sub(r"[()\[\]&%#']+", "_", unicodedata.normalize("NFC", name).rpartition(".")[0] or name)
    return safe_name(f"{stem[:100].strip('. ') or 'file'}{ENDINGS[media_type]}", "file")


def _copy(path: Path, target: Path | None, size: int, check: Callable[[], None]) -> str:
    """Read a file to its end, copy it if there is a target, and return its checksum."""
    digest = hashlib.sha256()
    out = os.fdopen(os.open(target, new_file_flags(), 0o600), "wb") if target else None
    try:
        with path.open("rb") as file:
            left = size
            while left > 0 and (chunk := file.read(min(CHUNK, left))):
                check()
                left -= len(chunk)
                digest.update(chunk)
                if out:
                    out.write(chunk)
        if out:
            out.flush()
            os.fsync(out.fileno())
    finally:
        if out:
            out.close()
    return digest.hexdigest()


class MediaStore:
    """All methods may be called by any thread."""

    def __init__(
        self,
        database: Database,
        folder: Path,
        capacity: Callable[[], int],
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._database = database
        self._folder = folder
        self._capacity = capacity
        self._clock = clock
        self._lock = threading.RLock()

    # --- What is there ---

    def path(self, media_id: str) -> tuple[Path, str]:
        """Return a file and its type."""
        rows = self._database.read("SELECT type FROM cards_media WHERE id = ?", media_id)
        path = resolve_inside(self._folder, media_id) if rows and _ID.fullmatch(media_id) else None
        if path is None:
            raise Problem("This file no longer exists.", status=404)
        return path, rows[0]["type"]

    def find(self, name: str, kind: str) -> Media | None:
        rows = self._database.read("SELECT id, type FROM cards_media WHERE key = ?", key_of(name))
        if not rows or not rows[0]["type"].startswith(f"{kind}/"):
            return None
        return Media(rows[0]["id"], kind)

    def room(self) -> int:
        """Return how many bytes may still come."""
        used = self._database.read("SELECT COALESCE(SUM(size), 0) AS n FROM cards_media")[0]["n"]
        free = shutil.disk_usage(self._folder).free - DISK_RESERVE
        return max(0, min(self._capacity() - used, free))

    def used(self) -> dict[str, int]:
        row = self._database.read("SELECT COUNT(*) AS n, COALESCE(SUM(size), 0) AS size FROM cards_media")[0]
        return {"files": row["n"], "size": row["size"]}

    # --- Adding ---

    def add(
        self, path: Path, name: str, check: Callable[[], None] = lambda: None, *, move: bool = False
    ) -> tuple[str, bool]:
        """Keep a file. Return the name under which cards find it, and whether it is new.

        With ``move``, the file itself is taken. Otherwise it is only read.
        """
        size = path.stat().st_size
        with path.open("rb") as file:
            media_type = type_of(file.read(16))
        if not media_type:
            raise Problem(f"Cards can hold pictures and sound. “{name[:100]}” is something else.", status=415)
        if size > MAX_FILE:
            raise Problem(f"“{name[:100]}” is too large. A file of a card can have up to 100 MB.", status=413)
        media_id = uuid.uuid4().hex
        target = self._folder / f"{media_id}.part"
        with self._lock:
            if size > self.room():
                raise Problem("There is not enough room for this file. Delete something first.", status=507)
            try:
                if move:
                    sha = _copy(path, None, size, check)
                    shutil.move(path, target)
                else:
                    sha = _copy(path, target, size, check)
                return self._keep(target, media_id, name, media_type, size, sha)
            except OSError as exc:
                if exc.errno in {errno.ENOSPC, errno.EDQUOT}:
                    raise Problem("There is not enough free disk space.", status=507) from None
                raise
            finally:
                target.unlink(missing_ok=True)

    def _keep(
        self, target: Path, media_id: str, name: str, media_type: str, size: int, sha: str
    ) -> tuple[str, bool]:
        with self._database.transaction():
            same = self._database.read("SELECT name FROM cards_media WHERE sha = ? AND size = ?", sha, size)
            if same:
                return same[0]["name"], False
            if self._database.read("SELECT COUNT(*) AS n FROM cards_media")[0]["n"] >= MAX_FILES:
                raise Problem(f"Cards can hold up to {MAX_FILES:,} files.", status=507)
            chosen = self._free_name(clean_media_name(name, media_type))
            replace(target, self._folder / media_id)
            self._database.write(
                "INSERT INTO cards_media VALUES (?, ?, ?, ?, ?, ?, ?)",
                media_id, chosen, key_of(chosen), media_type, size, sha, self._clock(),
            )  # fmt: skip
        return chosen, True

    def _free_name(self, name: str) -> str:
        used: set[str] = set()
        while self._database.read("SELECT 1 FROM cards_media WHERE key = ?", key_of(name)):
            if not used:
                used.add(name.casefold())
            name = unique("", name, used)
        return name

    # --- Which notes use what ---

    def use(self, note: int, names: Iterable[str]) -> None:
        """Remember the files of a note. A file that nobody uses goes later."""
        self._database.write("DELETE FROM cards_uses WHERE note = ?", note)
        for name in names:
            self._database.write(
                "INSERT OR IGNORE INTO cards_uses SELECT ?, id FROM cards_media WHERE key = ?",
                note,
                key_of(name),
            )

    def tidy(self) -> int:
        """Delete files that no card uses, and those that nobody knows. Return how many."""
        old = self._clock() - UNUSED
        count = 0
        with self._lock:
            for row in self._database.read(
                "SELECT id FROM cards_media WHERE created < ?"
                " AND NOT EXISTS (SELECT 1 FROM cards_uses WHERE media = cards_media.id) LIMIT ?", old, TIDY
            ):  # fmt: skip
                count += self._forget(row["id"])
            known = {row["id"] for row in self._database.read("SELECT id FROM cards_media")}
            for entry in os.scandir(self._folder):
                name = entry.name.removesuffix(".part")
                if _ID.fullmatch(name) and entry.name not in known and entry.stat().st_mtime < old:
                    try:
                        Path(entry.path).unlink()
                    except OSError:
                        continue
        return count

    def forget(self, names: Iterable[str]) -> None:
        """Delete files that were just added, because the rest did not work."""
        with self._lock:
            for name in names:
                for row in self._database.read(
                    "SELECT id FROM cards_media WHERE key = ?"
                    " AND NOT EXISTS (SELECT 1 FROM cards_uses WHERE media = cards_media.id)", key_of(name)
                ):  # fmt: skip
                    self._forget(row["id"])

    def _forget(self, media_id: str) -> bool:
        try:
            (self._folder / media_id).unlink(missing_ok=True)
        except OSError:
            return False  # Windows keeps a file that is being played. It goes next time.
        self._database.write("DELETE FROM cards_media WHERE id = ?", media_id)
        return True
