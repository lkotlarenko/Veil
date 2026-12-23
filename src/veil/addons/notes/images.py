# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pictures in notes and in shared texts.

Nothing that a browser sends is kept as it is. A separate process reads every picture and writes it again, so that only
the picture itself is left. A note names a picture by its id: ``![Name](image:0123…)``. A picture that nothing shows any
more is deleted: at once if its last note or shared text was deleted, and after a day if somebody took it out of a note,
because they may put it back.
"""

from __future__ import annotations

import json
import re
import secrets
import shutil
import threading
import time
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from veil.addons.notes.texts import line
from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.filing import has_room
from veil.core.media.pictures import ask_for_picture
from veil.core.media_types import EXTENSIONS, picture_type
from veil.core.workers import WorkerPool
from veil.security.files import private_folder, write_private

MIGRATION: Migration = (
    "CREATE TABLE notes_images (id TEXT PRIMARY KEY, name TEXT NOT NULL, ending TEXT NOT NULL, size INTEGER NOT NULL,"
    " width INTEGER NOT NULL, height INTEGER NOT NULL, created REAL NOT NULL, loose REAL) WITHOUT ROWID",
    "CREATE TABLE notes_shown (note INTEGER NOT NULL REFERENCES notes_notes (id) ON DELETE CASCADE, image TEXT NOT NULL,"
    " PRIMARY KEY (note, image)) WITHOUT ROWID",
    "CREATE INDEX notes_shown_by_image ON notes_shown (image)",
    "ALTER TABLE notes_clips ADD COLUMN image TEXT NOT NULL DEFAULT ''",
)
MAX_IMAGES = 5000
MAX_ALL = 4 * 1024**3
MAX_KEPT = 30 * 1000**2  # A larger picture becomes a JPG.
EDGE = 5000  # The longest side. Phones could not open larger ones.
SMALL = 640
GRACE = 86400.0
_ID = re.compile(r"[0-9a-f]{32}")
_SHOWN = re.compile(r"\]\(image:([0-9a-f]{32})\)")
_PROBLEMS = {b"?moving": "Notes keeps still pictures only. Pass on moving pictures with Drop."}
_USED = "(EXISTS (SELECT 1 FROM notes_shown WHERE image = notes_images.id) OR EXISTS (SELECT 1 FROM notes_clips WHERE image = notes_images.id))"


@dataclass(frozen=True)
class Image:
    id: str
    name: str
    ending: str
    size: int
    width: int
    height: int

    @property
    def file_name(self) -> str:
        return f"{self.name}{self.ending}"


def shown_in(body: str) -> set[str]:
    """The ids of all pictures that a note shows."""
    return set(_SHOWN.findall(body))


class ImageStore:
    """All methods may be called by any thread. Each picture has a folder of its own with two files."""

    def __init__(self, database: Database, folder: Path, workers: WorkerPool) -> None:
        self._database = database
        self._folder = private_folder(folder)
        self._workers = workers
        self._lock = threading.RLock()
        self.tidy()
        known = {row["id"] for row in database.read("SELECT id FROM notes_images")}
        for entry in self._folder.iterdir():  # What an interrupted change left behind.
            if entry.name not in known and _ID.fullmatch(entry.name) and not entry.is_symlink():
                shutil.rmtree(entry, ignore_errors=True)

    # --- Reading ---

    def find(self, image_id: str) -> Image | None:
        rows = self._database.read(
            "SELECT id, name, ending, size, width, height FROM notes_images WHERE id = ?", image_id
        )
        return Image(**dict(rows[0])) if rows else None

    def get(self, image_id: str) -> Image:
        image = self.find(image_id)
        if image is None:
            raise Problem("This picture no longer exists.", status=404, code="gone")
        return image

    def file(self, image: Image, small: bool = False) -> Path:
        path = self._folder / image.id / ("small.webp" if small else f"full{image.ending}")
        if not path.is_file():
            raise Problem("This picture no longer exists.", status=404, code="gone")
        return path

    def search(self, search: str, start: int, limit: int) -> tuple[list[Image], int]:
        """The newest first. Only pictures that a note or a shared text shows."""
        words = search.casefold().split()[:10]
        rows = self._database.read(
            f"SELECT id, name, ending, size, width, height FROM notes_images WHERE {_USED} ORDER BY created DESC, id"  # noqa: S608 - fixed text
        )
        found = [Image(**dict(row)) for row in rows if all(word in row["name"].casefold() for word in words)]
        return found[start : start + limit], len(found)

    # --- Adding ---

    def add(self, name: str, path: Path) -> Image:
        """Keep a new version of a picture. Until something shows it, it is loose."""
        with self._lock:
            self.tidy()
            used = self._database.read(
                "SELECT COUNT(*) AS n, COALESCE(SUM(size), 0) AS size FROM notes_images"
            )[0]
            if used["n"] >= MAX_IMAGES or used["size"] >= MAX_ALL:
                raise Problem(
                    "There is no more room for pictures in Notes. Delete some of them first.", status=507
                )
        with path.open("rb") as file:
            kind = picture_type(file.read(64))
        # Screenshots stay sharp, see-through pictures stay see-through, and photos stay small.
        form = {"image/png": "png", "image/bmp": "png", "image/webp": "webp"}.get(kind, "jpg")
        full = self._write(path, form)
        if len(full) > MAX_KEPT and form != "jpg":
            form, full = "jpg", self._write(path, "jpg")
        small = ask_for_picture(self._workers, {"path": str(path), "edge": SMALL, "square": False})
        size = len(full) + len(small)
        if not has_room(self._folder, 2 * size):
            raise Problem("There is not enough free disk space.", status=507)
        image_id = secrets.token_hex(16)
        folder = private_folder(self._folder / image_id)
        try:
            write_private(folder / f"full.{form}", full)
            write_private(folder / "small.webp", small)
            found = json.loads(
                ask_for_picture(self._workers, {"do": "measure", "path": str(folder / f"full.{form}")})
            )
            width, height = int(found["width"]), int(found["height"])
            now = time.time()
            image = Image(image_id, _name(name), f".{form}", size, width, height)
            self._database.write(
                "INSERT INTO notes_images (id, name, ending, size, width, height, created, loose) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                image.id, image.name, image.ending, size, width, height, now, now,
            )  # fmt: skip
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        return image

    def _write(self, path: Path, form: str) -> bytes:
        task = {
            "do": "write",
            "path": str(path),
            "format": form,
            "quality": 90,
            "edge": EDGE,
            "limit": 0,
            "details": False,
        }
        return ask_for_picture(self._workers, task, problems=_PROBLEMS)

    # --- What is shown ---

    def note_saved(self, note: int, body: str) -> None:
        """Remember what a note shows. Call this inside of the transaction that saves it."""
        now = shown_in(body)
        before = {
            row["image"] for row in self._database.read("SELECT image FROM notes_shown WHERE note = ?", note)
        }
        for image in now - before:
            if self.find(image):
                self._database.write("INSERT INTO notes_shown (note, image) VALUES (?, ?)", note, image)
        for image in before - now:
            self._database.write("DELETE FROM notes_shown WHERE note = ? AND image = ?", note, image)
        if now != before:
            self._mark_loose()

    def _mark_loose(self) -> None:
        self._database.write(f"UPDATE notes_images SET loose = NULL WHERE loose IS NOT NULL AND {_USED}")  # noqa: S608 - fixed text
        self._database.write(
            f"UPDATE notes_images SET loose = ? WHERE loose IS NULL AND NOT {_USED}",  # noqa: S608 - fixed text
            time.time(),
        )

    def released(self, images: Iterable[str]) -> None:
        """Something that showed these pictures was deleted. Delete those that nothing else shows."""
        for image in set(images) - {""}:
            self._delete(image)

    def tidy(self) -> None:
        """Delete what nothing has shown for a day."""
        self._mark_loose()
        for row in self._database.read("SELECT id FROM notes_images WHERE loose < ?", time.time() - GRACE):
            self._delete(row["id"])

    def _delete(self, image: str) -> None:
        with self._lock:
            if self._database.write(f"DELETE FROM notes_images WHERE id = ? AND NOT {_USED}", image):  # noqa: S608 - fixed text
                shutil.rmtree(self._folder / image, ignore_errors=True)


def _name(name: str) -> str:
    """A name without an ending and without signs that mean something in a note or in a folder."""
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f\[\]()`!]', " ", name)
    stem, dot, ending = name.rpartition(".")
    if dot and f".{ending.lower()}" in EXTENSIONS:
        name = stem
    return line(name, 80).strip(" .") or "Picture"
