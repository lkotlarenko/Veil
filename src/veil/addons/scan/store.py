# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Documents and their pages. The database knows the order and how each page was made, a folder holds the pictures.

Every page has a folder of its own with the photo, and with the finished page as soon as there is one. A finished
page gets a new name with every change, so that a browser never shows an old one.
"""

from __future__ import annotations

import contextlib
import json
import re
import secrets
import shutil
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.security.files import private_folder, replace, write_private

MIGRATION: Migration = (
    "CREATE TABLE scan_documents (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, created REAL NOT NULL, changed REAL NOT NULL)",
    "CREATE TABLE scan_pages (id INTEGER PRIMARY KEY AUTOINCREMENT, document INTEGER NOT NULL, place INTEGER NOT NULL,"
    " version INTEGER NOT NULL, recipe TEXT NOT NULL, size INTEGER NOT NULL, created REAL NOT NULL)",
    "CREATE INDEX scan_by_document ON scan_pages (document, place)",
)
MAX_DOCUMENTS = 2000
MAX_PAGES = 200  # Of one document.
MAX_NAME = 120
_SPACES = re.compile(r"[\s\x00-\x1f\x7f]+")


@dataclass(frozen=True)
class Pictures:
    """One picture in full size and a small one of it."""

    full: bytes
    small: bytes


class ScanStore:
    """All methods may be called by any thread."""

    def __init__(self, database: Database, folder: Path, changed: Callable[[], None]) -> None:
        self._database = database
        self._folder = private_folder(folder / "pages")
        self._changed = changed
        self._lock = threading.RLock()
        self._tidy()

    def _tidy(self) -> None:
        """Remove what an interrupted change left behind."""
        known = {str(row["id"]) for row in self._database.read("SELECT id FROM scan_pages")}
        for entry in self._folder.iterdir():
            if entry.name not in known and entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry, ignore_errors=True)

    # --- Documents ---

    def documents(self, search: str = "") -> list[dict[str, Any]]:
        rows = self._database.read(
            "SELECT d.id, d.name, d.created, d.changed, COUNT(p.id) AS pages, COALESCE(SUM(p.size), 0) AS size,"
            " (SELECT id FROM scan_pages WHERE document = d.id ORDER BY place, id LIMIT 1) AS cover"
            " FROM scan_documents d LEFT JOIN scan_pages p ON p.document = d.id GROUP BY d.id ORDER BY d.changed DESC, d.id DESC"
        )
        words = search.casefold().split()
        return [dict(row) for row in rows if all(word in row["name"].casefold() for word in words)]

    def document(self, document: int) -> dict[str, Any]:
        rows = self._database.read(
            "SELECT id, name, created, changed FROM scan_documents WHERE id = ?", document
        )
        if not rows:
            raise Problem("This document no longer exists.", status=404, code="gone")
        return dict(rows[0])

    def create(self, name: str) -> dict[str, Any]:
        with self._lock:
            if self._database.read("SELECT COUNT(*) AS n FROM scan_documents")[0]["n"] >= MAX_DOCUMENTS:
                raise Problem(f"Scan holds up to {MAX_DOCUMENTS:,} documents. Delete some first.", status=507)
            now = time.time()
            made = self._database.read(
                "INSERT INTO scan_documents (name, created, changed) VALUES (?, ?, ?) RETURNING id",
                _name(name),
                now,
                now,
            )[0]["id"]
        self._changed()
        return self.document(made)

    def rename(self, document: int, name: str) -> dict[str, Any]:
        self.document(document)
        self._database.write("UPDATE scan_documents SET name = ? WHERE id = ?", _name(name), document)
        self._changed()
        return self.document(document)

    def remove(self, documents: Sequence[int]) -> None:
        with self._lock:
            for document in documents:
                pages = [page["id"] for page in self.pages(document)]
                with self._database.transaction():
                    self._database.write(
                        "DELETE FROM scan_texts WHERE page IN (SELECT id FROM scan_pages WHERE document = ?)",
                        document,
                    )
                    self._database.write("DELETE FROM scan_pages WHERE document = ?", document)
                    self._database.write("DELETE FROM scan_documents WHERE id = ?", document)
                for page in pages:
                    shutil.rmtree(self._folder / str(page), ignore_errors=True)
        self._changed()

    # --- Pages ---

    def pages(self, document: int) -> list[dict[str, Any]]:
        rows = self._database.read("SELECT * FROM scan_pages WHERE document = ? ORDER BY place, id", document)
        return [_page(row) for row in rows]

    def page(self, page: int) -> dict[str, Any]:
        rows = self._database.read("SELECT * FROM scan_pages WHERE id = ?", page)
        if not rows:
            raise Problem("This page no longer exists.", status=404, code="gone")
        return _page(rows[0])

    def check_room(self, document: int) -> None:
        self.document(document)
        if len(self.pages(document)) >= MAX_PAGES:
            raise Problem(f"A document can have up to {MAX_PAGES} pages. Start another one.", status=507)

    def add(self, document: int, photo: Pictures) -> dict[str, Any]:
        """Add a page at the end. At first it only has a photo."""
        with self._lock:
            self.check_room(document)
            now = time.time()
            fresh = private_folder(self._folder / f"new-{secrets.token_hex(8)}")
            try:
                self._write(fresh, "photo", photo)
                with self._database.transaction():
                    page = self._database.read(
                        "INSERT INTO scan_pages (document, place, version, recipe, size, created) VALUES"
                        " (?, (SELECT COALESCE(MAX(place), 0) + 1 FROM scan_pages WHERE document = ?), 0, '', ?, ?) RETURNING id",
                        document, document, len(photo.full), now,
                    )[0]["id"]  # fmt: skip
                    self._database.write("UPDATE scan_documents SET changed = ? WHERE id = ?", now, document)
                    replace(fresh, self._folder / str(page))
            finally:
                shutil.rmtree(fresh, ignore_errors=True)
        self._changed()
        return self.page(page)

    def finish(self, page: int, version: int, recipe: str, result: Pictures) -> dict[str, Any]:
        """Keep the result of a recipe, if nobody was faster."""
        with self._lock:
            old = self.page(page)
            if old["version"] != version:
                raise Problem("This page was changed on another device.", status=409, code="changed")
            now = time.time()
            folder = self._folder / str(page)
            self._write(folder, f"page-{version + 1}", result)
            size = (folder / "photo.jpg").stat().st_size + len(result.full)
            with self._database.transaction():
                self._database.write(
                    "UPDATE scan_pages SET version = ?, recipe = ?, size = ? WHERE id = ?",
                    version + 1,
                    recipe,
                    size,
                    page,
                )
                self._database.write(
                    "UPDATE scan_documents SET changed = ? WHERE id = ?", now, old["document"]
                )
            for ending in (".jpg", "-small.webp"):
                _discard(folder / f"page-{version}{ending}")
        self._changed()
        return self.page(page)

    def _write(self, folder: Path, name: str, pictures: Pictures) -> None:
        write_private(folder / f"{name}.jpg", pictures.full)
        write_private(folder / f"{name}-small.webp", pictures.small)

    def file(self, page: int, what: str) -> Path:
        """``what`` is photo, page or small. A page without a result shows its photo."""
        found = self.page(page)
        name = f"page-{found['version']}" if found["version"] and what != "photo" else "photo"
        path = self._folder / str(found["id"]) / f"{name}{'-small.webp' if what == 'small' else '.jpg'}"
        if not path.is_file():
            raise Problem("The picture of this page is missing.", status=404)
        return path

    def order(self, document: int, pages: object) -> None:
        with self._lock:
            known = [page["id"] for page in self.pages(document)]
            if not isinstance(pages, list) or not all(type(item) is int for item in pages):
                raise Problem("Veil could not read this request.")
            if sorted(pages) != sorted(known):
                raise Problem("The pages were changed on another device.", status=409, code="changed")
            with self._database.transaction():
                for at, page in enumerate(pages, 1):
                    self._database.write("UPDATE scan_pages SET place = ? WHERE id = ?", at, page)
        self._changed()

    def remove_page(self, page: int) -> None:
        with self._lock:
            found = self.page(page)
            with self._database.transaction():
                self._database.write("DELETE FROM scan_texts WHERE page = ?", found["id"])
                self._database.write("DELETE FROM scan_pages WHERE id = ?", found["id"])
            shutil.rmtree(self._folder / str(found["id"]), ignore_errors=True)
        self._changed()


def _discard(path: Path) -> None:
    """Windows refuses this while the picture is being sent. Then it goes together with the page."""
    with contextlib.suppress(OSError):
        path.unlink(missing_ok=True)


def _name(name: str) -> str:
    return _SPACES.sub(" ", name).strip()[:MAX_NAME] or time.strftime("Scan %Y-%m-%d")


def _page(row: Any) -> dict[str, Any]:
    return {**dict(row), "recipe": json.loads(row["recipe"]) if row["recipe"] else None}
