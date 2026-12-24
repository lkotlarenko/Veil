# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pictures in notes and in shared texts.

Nothing that a browser sends is kept as it is. A separate process reads every picture and writes it again, so that only
the picture itself is left. How long a picture stays is in ``attached.py``.
"""

from __future__ import annotations

import json
import secrets
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from veil.addons.notes.attached import AttachedStore, clean_name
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
_PROBLEMS = {b"?moving": "Notes keeps still pictures only. Pass on moving pictures with Drop."}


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


class ImageStore(AttachedStore):
    """Each picture has two files: in full size and small."""

    word = "image"
    table = "notes_images"
    links = "notes_shown"
    missing = "This picture no longer exists."

    def __init__(self, database: Database, folder: Path, workers: WorkerPool) -> None:
        super().__init__(database, folder)
        self._workers = workers

    # --- Reading ---

    def find(self, image_id: str) -> Image | None:
        rows = self._database.read(
            "SELECT id, name, ending, size, width, height FROM notes_images WHERE id = ?", image_id
        )
        return Image(**dict(rows[0])) if rows else None

    def get(self, image_id: str) -> Image:
        image = self.find(image_id)
        if image is None:
            raise Problem(self.missing, status=404, code="gone")
        return image

    def file(self, image: Image, small: bool = False) -> Path:
        return self._path(image.id, "small.webp" if small else f"full{image.ending}")

    def search(self, search: str, start: int, limit: int) -> tuple[list[Image], int]:
        """The newest first. Only pictures that a note or a shared text shows."""
        words = search.casefold().split()[:10]
        rows = self._database.read(
            f"SELECT id, name, ending, size, width, height FROM notes_images WHERE {self._used} ORDER BY created DESC, id"  # noqa: S608 - fixed text
        )
        found = [Image(**dict(row)) for row in rows if all(word in row["name"].casefold() for word in words)]
        return found[start : start + limit], len(found)

    # --- Adding ---

    def add(self, name: str, path: Path) -> Image:
        """Keep a new version of a picture. Until something shows it, it is loose."""
        with self._lock:
            self.tidy()
            count, size = self._used_room()
            if count >= MAX_IMAGES or size >= MAX_ALL:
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
            image = Image(image_id, clean_name(name, EXTENSIONS, "Picture"), f".{form}", size, width, height)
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
