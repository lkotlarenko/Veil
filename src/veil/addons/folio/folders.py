# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finds comics and books in the folders of the user, and keeps the library up to date with them.

A folder with files is a series. A folder with pictures is one chapter. Files that lie directly in a
chosen folder are put together by the names in front of their numbers.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from veil.addons.folio.library import Library
from veil.addons.folio.names import Name, parse
from veil.addons.folio.schema import MAX_CHAPTERS
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import number_text, t
from veil.core.media_types import is_page
from veil.security.paths import resolve_inside

KINDS = {".cbz": "zip", ".zip": "zip", ".pdf": "pdf"}
MAX_DEPTH = 16
BATCH = 500
SEVERAL = 3  # So many pictures next to other folders are a chapter. Fewer are a cover.


@dataclass(frozen=True)
class Found:
    """One chapter on the disk. ``work`` and ``key`` name it in the database."""

    work: str
    title: str
    key: str
    kind: str
    size: int
    modified: float
    name: Name

    @property
    def shape(self) -> tuple[str, int, float]:
        """A file that was moved or renamed keeps these."""
        return self.kind, self.size, self.modified


@dataclass
class Directory:
    path: str
    books: list[tuple[str, int, float]] = field(default_factory=list)
    pictures: int = 0
    inside: list[Path] = field(default_factory=list)
    modified: float = 0.0
    readable: bool = True


def walk(root: Path) -> Iterator[Directory]:
    """Yield every directory. Links are skipped, so the walk cannot leave ``root``."""
    stack = [(root, 0)]
    while stack:
        current, depth = stack.pop()
        found = Directory(current.relative_to(root).as_posix() if current != root else "")
        try:
            found.modified = current.stat().st_mtime
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        entry.name.encode()  # Names that are not valid text cannot be stored.
                        if entry.name.startswith((".", "__MACOSX")):
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            found.inside.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            if os.path.splitext(entry.name)[1].lower() in KINDS:  # noqa: PTH122 - much faster
                                info = entry.stat(follow_symlinks=False)
                                found.books.append((entry.name, info.st_size, info.st_mtime))
                            elif is_page(entry.name):
                                found.pictures += 1
                    except (OSError, UnicodeError):
                        continue
        except OSError:
            found.readable = False
            found.inside.clear()
        if depth < MAX_DEPTH:
            stack += [(path, depth + 1) for path in sorted(found.inside, reverse=True)]
        yield found


def _series_folder(folder: int, root: Path, path: str) -> tuple[str, str, Name | None]:
    """Return the key and title of the series that a folder belongs to.

    "Series/Volume 2" is part of "Series", and says which volume its files are.
    """
    if not path:
        return f"{folder}/.", root.name or t("Books"), None
    parent, _, name = path.rpartition("/")
    parts = parse(name)
    if parent and not parts.series:
        return f"{folder}/{parent}", parent.rpartition("/")[2], parts
    return f"{folder}/{path}", name, None


def chapters_in(folder: int, root: Path, directory: Directory) -> Iterator[Found]:
    path = directory.path
    for file, size, modified in directory.books:
        name = parse(os.path.splitext(file)[0])  # noqa: PTH122 - a name, not a path
        if path:
            work, title, part = _series_folder(folder, root, path)
            if part and name.volume is None:
                name = Name(name.series, part.volume or part.number, name.number, name.title)
        else:
            title = name.series or root.name or t("Books")
            work = f"{folder}/~{title.casefold()}"
        yield Found(
            work,
            title,
            f"{path}/{file}" if path else file,
            KINDS[Path(file).suffix.lower()],
            size,
            modified,
            name,
        )
    if not directory.books and directory.pictures and (not directory.inside or directory.pictures >= SEVERAL):
        parent, _, last = path.rpartition("/")
        name = parse(last)
        # "Series/Chapter 1" is a chapter of "Series". A folder right below the chosen one stands alone.
        work, title, part = _series_folder(folder, root, parent if parent else path)
        if part and name.volume is None:
            name = Name(name.series, part.volume or part.number, name.number, name.title)
        yield Found(work, title, path or ".", "images", directory.pictures, directory.modified, name)


class FolderScan:
    """Compares the folders with the database."""

    def __init__(self, database: Database, library: Library, folders: Callable[[], list[Path]]) -> None:
        self._database = database
        self._library = library
        self._folders = folders

    def folders(self) -> dict[int, Path]:
        """Return the chosen folders that can be read now."""
        found = {}
        for path in self._folders():
            self._database.write("INSERT OR IGNORE INTO folio_folders (path) VALUES (?)", str(path))
            found[self._database.read("SELECT id FROM folio_folders WHERE path = ?", str(path))[0]["id"]] = (
                path
            )
        return found

    def locate(self, work_key: str, key: str, kind: str) -> Path | None:
        """Find a chapter again. The keys come from the database, never from a browser."""
        number = work_key.partition("/")[0]
        root = self.folders().get(int(number)) if number.isdigit() else None
        return resolve_inside(root, key, folder=kind == "images") if root is not None else None

    def forget_except(self, chosen: Iterable[str]) -> None:
        """Hide works of folders that the user no longer wants. What was read in them is remembered."""
        keep = set(chosen)
        for row in self._database.read("SELECT id, path FROM folio_folders"):
            if row["path"] not in keep:
                self._leave([known["id"] for known in self._known(row["id"]).values() if not known["gone"]])
        self._library.tidy()

    def scan(self, check: Callable[[], None], progress: Callable[[int], None]) -> dict[str, int]:
        """Read all folders. Chapters that did not change cost no writing."""
        seen = changed = 0
        for folder, root in self.folders().items():
            found: dict[tuple[str, str], Found] = {}
            hidden: list[str] = []
            for directory in walk(root):
                check()
                if not directory.readable:
                    hidden.append(directory.path)
                    continue
                for item in chapters_in(folder, root, directory):
                    found[item.work, item.key] = item
                    seen += 1
                if seen > MAX_CHAPTERS:
                    raise Problem(
                        t(
                            "Folio can hold up to {most} chapters. Choose smaller folders.",
                            most=number_text(MAX_CHAPTERS),
                        )
                    )
                progress(seen)
            if "" not in hidden:
                changed += self._compare(folder, found, hidden, check)
        self._library.tidy()
        return {"chapters": seen, "changed": changed}

    def _known(self, folder: int) -> dict[tuple[str, str], Any]:
        start = f"{folder}/"
        rows = self._database.read(
            "SELECT c.id, c.work, c.key, c.kind, c.size, c.modified, c.gone, w.key AS work_key FROM folio_chapters c"
            " JOIN folio_works w ON w.id = c.work WHERE w.origin = 'folder' AND substr(w.key, 1, ?) = ?",
            len(start), start,
        )  # fmt: skip
        return {(row["work_key"], row["key"]): row for row in rows}

    def _compare(
        self, folder: int, found: dict[tuple[str, str], Found], hidden: list[str], check: Callable[[], None]
    ) -> int:
        known = self._known(folder)
        missing = {
            key: row
            for key, row in known.items()
            if key not in found
            and not any(key[1] == path or key[1].startswith(f"{path}/") for path in hidden)
        }
        moved = {(row["kind"], row["size"], row["modified"]): key for key, row in missing.items()}
        works: set[int] = set()
        changed = 0
        items = list(found.items())
        for start in range(0, len(items), BATCH):  # Short transactions, so that nobody has to wait.
            check()
            with self._database.transaction():
                for key, item in items[start : start + BATCH]:
                    row = known.get(key)
                    if (
                        row
                        and not row["gone"]
                        and (row["size"], row["modified"]) == (item.size, item.modified)
                    ):
                        continue
                    changed += 1
                    if row is None and (old := moved.pop(item.shape, None)):
                        row = missing.pop(old)
                        works.add(row["work"])
                    works.add(self._write(item, row))
        gone = [row["id"] for row in missing.values() if not row["gone"]]
        works |= {row["work"] for row in missing.values()}
        self._leave(gone)
        for work in works:
            self._library.put_in_order(work)
        return changed + len(gone)

    def _write(self, item: Found, row: Any) -> int:
        """Add a chapter, or change the one that ``row`` describes. Return its work."""
        now = time.time()
        work = self._library.work("folder", item.work, item.title, now)
        name = item.name
        values = (work, item.key, name.title, name.number, name.volume, item.kind, item.size, item.modified)
        if row:
            self._database.write(
                "UPDATE folio_chapters SET work = ?, key = ?, title = ?, number = ?, volume = ?, kind = ?, size = ?,"
                " modified = ?, gone = 0, known = 0, problem = '' WHERE id = ?",
                *values, row["id"],
            )  # fmt: skip
        else:
            self._database.write(
                "INSERT INTO folio_chapters (work, key, title, number, volume, kind, size, modified, added)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                *values, now,
            )  # fmt: skip
            self._database.write("UPDATE folio_works SET changed = ? WHERE id = ?", now, work)
        return work

    def _leave(self, chapters: list[int]) -> None:
        for start in range(0, len(chapters), BATCH):
            with self._database.transaction():
                for chapter in chapters[start : start + BATCH]:
                    self._library.leave(chapter)
