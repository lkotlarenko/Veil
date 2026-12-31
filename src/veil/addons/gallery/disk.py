# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Compares the folders on the disk with the list in the database. Most of the time, hardly anything is read.

A folder gets a new time of change when something in it is added, renamed or removed. So a quick look only asks for this
time, and reads the folders where it is a different one. A program that writes into a file without replacing it does not
change the folder. A complete look finds that as well.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Iterator, Mapping, Sequence, Set
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from veil.addons.gallery.choice import type_here
from veil.addons.gallery.places import MAX_PLACES, Places, is_below, parent_of
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import number_text, t
from veil.core.naming import natural

MAX_FILES = 200_000
BATCH = 500
SETTLED = 2.0  # Seconds. Some disks count time so roughly that a second change could look like the first.
INSERT = (
    "INSERT OR IGNORE INTO gallery_media (folder, relative, directory, sort_name, search, mime, size, modified)"
    " VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
)


def row_of(folder: int, root: Path, relative: str, size: int, modified: float) -> tuple[Any, ...]:
    directory, _, name = relative.rpartition("/")
    search = f"{root.name}/{relative}".casefold()
    return folder, relative, directory, natural(name), search, type_here(name), size, modified


@dataclass(frozen=True)
class Place:
    """One folder on the disk. ``files`` is None if it was not read: it is the ``same`` as before, or cannot be opened."""

    directory: str
    stamp: str = ""
    files: dict[str, tuple[int, float]] | None = None
    same: bool = False


class Disk:
    def __init__(self, database: Database, places: Places) -> None:
        self._database = database
        self._places = places

    def compare(
        self, folders: Mapping[int, Path], check: Callable[[], None], progress: Callable[[int], None],
        *, quick: bool, start: str,
    ) -> dict[str, int]:  # fmt: skip
        """Write down what is different, and return how much that was."""
        seen = changed = moved = 0
        for folder_id, root in folders.items():
            began = time.time()
            stamps: dict[str, str] = {}
            with_files, unreadable = [], []
            newest = self._places.newest()
            known = self._places.stamps(folder_id) if quick else {}
            counts = self._counts(folder_id) if known else {}
            skipped = False
            for place in _walk(root, _nearest(root, start), known):
                check()
                if place.files is None and not place.same:
                    unreadable.append(place.directory)
                    continue
                stamps[place.directory] = place.stamp
                count = counts.get(place.directory, 0) if place.files is None else len(place.files)
                if seen + count > MAX_FILES:
                    raise Problem(
                        t(
                            "The Gallery can show up to {most} files. Choose smaller folders.",
                            most=number_text(MAX_FILES),
                        )
                    )
                if place.files is not None:
                    changed += self._update(folder_id, root, place.directory, place.files)
                skipped = skipped or place.same
                if count:
                    with_files.append(place.directory)
                seen += count
                progress(seen)
            within = _nearest(root, start)
            changed += self._remove_gone(folder_id, stamps.keys(), unreadable, newest, within)
            moved += self._places.compare(folder_id, stamps.keys(), with_files, unreadable, newest, within)
            # With too many folders, not all are known. Then a quick look has to read them all.
            self._places.remember(
                folder_id, stamps if len(stamps) <= MAX_PLACES else dict.fromkeys(stamps, "")
            )
            if not skipped and not within and not unreadable:
                self._database.write("UPDATE gallery_folders SET complete = ? WHERE id = ?", began, folder_id)
        return {"files": seen, "changed": changed, "folders": moved}

    def _counts(self, folder: int) -> dict[str, int]:
        rows = self._database.read(
            "SELECT directory, COUNT(*) AS n FROM gallery_media WHERE folder = ? GROUP BY directory", folder
        )
        return {row["directory"]: row["n"] for row in rows}

    def _update(self, folder: int, root: Path, directory: str, entries: dict[str, tuple[int, float]]) -> int:
        """Write the differences of one directory."""
        known = {
            row["relative"]: (row["id"], row["size"], row["modified"])
            for row in self._database.read(
                "SELECT id, relative, size, modified FROM gallery_media WHERE folder = ? AND directory = ?",
                folder, directory,
            )
        }  # fmt: skip
        work: list[tuple[str, tuple[Any, ...]]] = []
        for relative, (size, modified) in entries.items():
            old = known.pop(relative, None)
            if old is None:
                work.append((INSERT, row_of(folder, root, relative, size, modified)))
            elif old[1:] != (size, modified):
                work.append((
                    "UPDATE gallery_media SET size = ?, modified = ?, broken = 0, looked = 0, moving = 0, drawn = 0, seconds = NULL,"
                    " width = 0, height = 0 WHERE id = ?",
                    (size, modified, old[0]),
                ))  # fmt: skip
        work += [
            ("DELETE FROM gallery_media WHERE id = ?", (old[0],))
            for relative, old in known.items()
            if not (root / relative).exists()  # It may have been added after the directory was read.
        ]
        for start in range(0, len(work), BATCH):  # Short transactions, so that nobody has to wait.
            with self._database.transaction():
                for sql, values in work[start : start + BATCH]:
                    self._database.write(sql, *values)
        return len(work)

    def _remove_gone(
        self, folder: int, visited: Set[str], unreadable: Sequence[str], newest: int, within: str
    ) -> int:
        """Remove files of deleted directories. Unreadable ones may come back.

        A folder after ``newest`` was made while the search ran, so it may have missed it.
        """
        removed = 0
        rows = self._database.read(
            "SELECT DISTINCT m.directory FROM gallery_media m LEFT JOIN gallery_places p"
            " ON p.folder = m.folder AND p.directory = m.directory WHERE m.folder = ? AND IFNULL(p.id, 0) <= ?",
            folder, newest,
        )  # fmt: skip
        for row in rows:
            directory = row["directory"]
            if (
                directory not in visited
                and is_below(directory, [within])
                and not is_below(directory, unreadable)
            ):
                removed += self._database.write(
                    "DELETE FROM gallery_media WHERE folder = ? AND directory = ?", folder, directory
                )
        return removed


def _nearest(root: Path, directory: str) -> str:
    """Return this place, or the closest one around it that is still there."""
    while directory and not (root / directory).is_dir():
        directory = parent_of(directory)
    return directory


def _stamp(path: Path) -> str:
    """Return a text that changes with the content of a folder, or nothing if it changed only just now."""
    info = path.stat()
    return f"{info.st_mtime_ns}-{info.st_ino}" if info.st_mtime < time.time() - SETTLED else ""


def _walk(root: Path, start: str, known: Mapping[str, str]) -> Iterator[Place]:
    """Yield every folder from ``start`` on. Links are skipped, so the walk cannot leave ``root``.

    A folder that has the stamp of ``known`` is not read. What is inside of it is known then, too.
    """
    around: dict[str, list[str]] = {}
    for directory in known:
        if directory:
            around.setdefault(parent_of(directory), []).append(directory)
    stack = [start]
    while stack:
        directory = stack.pop()
        try:
            stamp = _stamp(root / directory)
            if stamp and known.get(directory) == stamp:
                inside = around.get(directory, [])
                yield Place(directory, stamp, same=True)
            else:
                files, inside = _read(root / directory, directory)
                yield Place(directory, stamp, files)
        except OSError:
            yield Place(directory)
            continue
        stack += sorted(inside, reverse=True)


def _read(folder: Path, directory: str) -> tuple[dict[str, tuple[int, float]], list[str]]:
    """Return the media files of one folder, and the folders in it."""
    files: dict[str, tuple[int, float]] = {}
    inside = []
    with os.scandir(folder) as entries:
        for entry in entries:
            try:
                name = f"{directory}/{entry.name}" if directory else entry.name
                if entry.is_dir(follow_symlinks=False):
                    name.encode()  # Names that are not valid text cannot be stored.
                    if not entry.name.startswith("."):
                        inside.append(name)
                elif type_here(entry.name) and entry.is_file(follow_symlinks=False):
                    info = entry.stat(follow_symlinks=False)
                    name.encode()
                    files[name] = (info.st_size, info.st_mtime)
            except (OSError, UnicodeError):
                continue
    return files, inside
