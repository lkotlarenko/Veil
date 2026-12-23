# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The list of all pictures and videos, kept in the database. Real paths never leave this module."""

from __future__ import annotations

import os
import random
import re
from array import array
from collections.abc import Callable, Iterable, Iterator, Sequence
from pathlib import Path
from typing import Any

from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.media_types import local_type
from veil.core.naming import natural
from veil.security.paths import resolve_inside

MIGRATION: Migration = (
    "CREATE TABLE gallery_folders (id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE)",
    "CREATE TABLE gallery_media (id INTEGER PRIMARY KEY AUTOINCREMENT, folder INTEGER NOT NULL,"
    " relative TEXT NOT NULL, directory TEXT NOT NULL, sort_name TEXT NOT NULL, search TEXT NOT NULL,"
    " mime TEXT NOT NULL, size INTEGER NOT NULL, modified REAL NOT NULL, broken INTEGER NOT NULL DEFAULT 0,"
    " UNIQUE (folder, relative))",
    "CREATE INDEX gallery_by_directory ON gallery_media (folder, directory)",
    "CREATE INDEX gallery_by_time ON gallery_media (modified)",
    # Take over the one folder and the saved files of 0.12.0 and older.
    "INSERT INTO gallery_folders (path) SELECT json_extract(value, '$') FROM settings"
    " WHERE owner = 'gallery' AND name = 'folder' AND json_extract(value, '$') <> ''",
    "INSERT INTO settings SELECT 'gallery', 'folders', json_array(path) FROM gallery_folders",
    "DELETE FROM settings WHERE owner = 'gallery' AND name IN ('folder', 'name')",
    "ALTER TABLE gallery_saved RENAME TO gallery_saved_old",
    "CREATE TABLE gallery_saved (folder INTEGER NOT NULL, relative TEXT NOT NULL, created REAL NOT NULL,"
    " PRIMARY KEY (folder, relative)) WITHOUT ROWID",
    "INSERT INTO gallery_saved SELECT id, relative, created FROM gallery_saved_old, gallery_folders",
    "DROP TABLE gallery_saved_old",
)
MAX_FILES = 200_000
SHOWN = ("image", "video")  # Without sound, unless somebody asks for it.
MAX_WORDS = 10
BATCH = 500
SORTS = {
    "newest": "m.modified DESC, m.id DESC",
    "oldest": "m.modified, m.id",
    "name": "m.sort_name, m.id",
    "largest": "m.size DESC, m.id DESC",
    "random": "m.id",
}
INSERT = (
    "INSERT OR IGNORE INTO gallery_media (folder, relative, directory, sort_name, search, mime, size, modified)"
    " VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
)
_FROM = "FROM gallery_media m LEFT JOIN gallery_saved s ON s.folder = m.folder AND s.relative = m.relative"


def _row(folder: int, root: Path, relative: str, size: int, modified: float) -> tuple[Any, ...]:
    directory, _, name = relative.rpartition("/")
    search = f"{root.name}/{relative}".casefold()
    return folder, relative, directory, natural(name), search, local_type(name), size, modified


def _text(value: str) -> str:
    """Make names readable that are not valid text. They exist on Linux."""
    return value.encode("utf-8", "replace").decode()


class MediaIndex:
    def __init__(self, database: Database, folders: Callable[[], list[Path]]) -> None:
        self._database = database
        self._folders = folders

    # --- Folders ---

    def folders(self) -> dict[int, Path]:
        """Return the chosen folders that can be read now."""
        found = {}
        for path in self._folders():
            rows = self._database.read("SELECT id FROM gallery_folders WHERE path = ?", str(path))
            if not rows:
                self._database.write("INSERT OR IGNORE INTO gallery_folders (path) VALUES (?)", str(path))
                rows = self._database.read("SELECT id FROM gallery_folders WHERE path = ?", str(path))
            found[rows[0]["id"]] = path
        return found

    def forget_except(self, chosen: Iterable[str]) -> None:
        """Remove files of folders that the user no longer wants. Saved marks stay."""
        keep = set(chosen)
        for row in self._database.read("SELECT id, path FROM gallery_folders"):
            if row["path"] not in keep:
                self._database.write("DELETE FROM gallery_media WHERE folder = ?", row["id"])

    # --- Reading the disk ---

    def scan(self, check: Callable[[], None], progress: Callable[[int], None]) -> dict[str, int]:
        """Compare all folders with the database. Files that did not change cost no writing."""
        seen = changed = 0
        for folder_id, root in self.folders().items():
            visited, unreadable = set(), []
            for directory, entries in _walk(root):
                check()
                if entries is None:
                    unreadable.append(directory)
                    continue
                visited.add(directory)
                if seen + len(entries) > MAX_FILES:
                    raise Problem(f"The Gallery can show up to {MAX_FILES:,} files. Choose smaller folders.")
                changed += self._update(folder_id, root, directory, entries)
                seen += len(entries)
                progress(seen)
            changed += self._remove_gone(folder_id, visited, unreadable)
        return {"files": seen, "changed": changed}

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
                work.append((INSERT, _row(folder, root, relative, size, modified)))
            elif old[1:] != (size, modified):
                work.append((
                    "UPDATE gallery_media SET size = ?, modified = ?, broken = 0 WHERE id = ?",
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

    def add(self, root: Path, files: Iterable[Path]) -> None:
        """Take in new files at once, without looking through all folders."""
        folder = next((number for number, path in self.folders().items() if path == root), None)
        if folder is None or self.count() >= MAX_FILES:
            return
        for path in files:
            try:
                info, relative = path.lstat(), path.relative_to(root).as_posix()
                row = _row(folder, root, relative, info.st_size, info.st_mtime)
            except (OSError, ValueError):
                continue  # The next search for files decides.
            self._database.write(INSERT, *row)

    def _remove_gone(self, folder: int, visited: set[str], unreadable: Sequence[str]) -> int:
        """Remove files of deleted directories. Unreadable ones may come back."""
        removed = 0
        rows = self._database.read("SELECT DISTINCT directory FROM gallery_media WHERE folder = ?", folder)
        for row in rows:
            directory = row["directory"]
            hidden = any(
                directory == item or directory.startswith(f"{item}/") or not item for item in unreadable
            )
            if directory not in visited and not hidden:
                removed += self._database.write(
                    "DELETE FROM gallery_media WHERE folder = ? AND directory = ?", folder, directory
                )
        return removed

    # --- Finding ---

    def find(self, *, search: str = "", kinds: Sequence[str] = SHOWN, sort: str = "newest", near: int = 0,
             saved: bool = False) -> array[int]:  # fmt: skip
        """Return the ids of all files that match, in order. ``near`` limits it to the folder of a file."""
        folders = list(self.folders())
        if not folders:
            return array("q")
        where = [f"m.folder IN ({','.join('?' * len(folders))})"]
        values: list[Any] = [*folders]
        for word in search.casefold().replace("\\", "/").split()[:MAX_WORDS]:
            where.append("instr(m.search, ?) > 0")
            values.append(word)
        where.append(f"substr(m.mime, 1, 5) IN ({','.join('?' * len(kinds))})")
        values += kinds
        if near:
            place = self._database.read("SELECT folder, directory FROM gallery_media WHERE id = ?", near)
            if not place:
                raise Problem("The file no longer exists.", status=404)
            folder, directory = place[0]
            where.append("m.folder = ?")
            values.append(folder)
            if directory:
                where.append("(m.directory = ? OR substr(m.directory, 1, ?) = ?)")
                values += [directory, len(directory) + 1, f"{directory}/"]
        if saved:
            where.append("s.created IS NOT NULL")
        order = "s.created DESC" if saved and sort == "newest" else SORTS.get(sort, SORTS["newest"])
        rows = self._database.read(
            f"SELECT m.id {_FROM} WHERE {' AND '.join(where)} ORDER BY {order}",
            *values,
        )
        found = array("q", (row[0] for row in rows))
        if sort == "random":
            random.shuffle(found)
        return found

    def describe(self, ids: Sequence[int]) -> list[dict[str, Any] | None]:
        """Return what the page needs about files, in the same order. None is a file that has gone."""
        if not ids:
            return []
        marks = ",".join("?" * len(ids))
        sql = f"SELECT m.*, f.path, s.created AS saved {_FROM} JOIN gallery_folders f ON f.id = m.folder"
        rows = self._database.read(f"{sql} WHERE m.id IN ({marks})", *ids)  # only question marks
        found = {row["id"]: row for row in rows}
        return [_public(found[number]) if number in found else None for number in ids]

    def count(self) -> int:
        return int(self._database.read("SELECT COUNT(*) AS n FROM gallery_media")[0]["n"])

    # --- One file ---

    def locate(self, media_id: object) -> tuple[Path, str, str] | None:
        """Return the checked path, a key that changes with the content, and the type."""
        if not isinstance(media_id, int):
            media_id = (
                int(media_id) if isinstance(media_id, str) and re.fullmatch(r"\d{1,15}", media_id) else 0
            )
        rows = self._database.read("SELECT * FROM gallery_media WHERE id = ?", media_id)
        root = self.folders().get(rows[0]["folder"]) if rows else None
        path = resolve_inside(root, rows[0]["relative"]) if root is not None else None
        mime = local_type(path.name) if path is not None else None
        if path is None or mime is None:
            return None
        info = path.stat()
        return path, f"{path}\0{info.st_size}\0{info.st_mtime_ns}", mime

    def root_of(self, media_id: str) -> Path | None:
        rows = self._database.read("SELECT folder FROM gallery_media WHERE id = ?", int(media_id))
        return self.folders().get(rows[0]["folder"]) if rows else None

    def resolve(self, folder: int, relative: str) -> Path | None:
        """Find a file again for a job that may run later."""
        root = self.folders().get(folder)
        path = resolve_inside(root, relative) if root is not None else None
        return path if path is not None and local_type(path.name) else None

    def is_broken(self, media_id: int) -> bool:
        rows = self._database.read("SELECT broken FROM gallery_media WHERE id = ?", media_id)
        return bool(rows and rows[0]["broken"])

    def mark_broken(self, media_id: int) -> None:
        self._database.write("UPDATE gallery_media SET broken = 1 WHERE id = ?", media_id)

    def pictures(self) -> Iterator[int]:
        """Return all pictures that may need a preview, newest first."""
        rows = self._database.read(
            "SELECT id FROM gallery_media WHERE substr(mime, 1, 6) = 'image/' AND broken = 0"
            " ORDER BY modified DESC"
        )
        return iter([row["id"] for row in rows])


def _public(row: Any) -> dict[str, Any]:
    media_id, version = row["id"], int(row["modified"])
    base = "/api/addons/gallery/"
    picture = row["mime"].startswith("image/")
    root = Path(row["path"])
    return {
        "id": media_id,
        "name": _text(row["relative"].rpartition("/")[2]),
        "place": _text("/".join(part for part in (root.name or str(root), row["directory"]) if part)),
        "kind": row["mime"].partition("/")[0],
        "size": row["size"],
        "modified": version,
        "saved": row["saved"] is not None,
        "thumb": f"{base}tile/{media_id}?v={version}" if picture and not row["broken"] else "",
        # Only Safari can show HEIC itself.
        "url": f"{base}{'view' if row['mime'] == 'image/heic' else 'media'}/{media_id}?v={version}",
        "download_url": f"{base}download/{media_id}",
    }


def _walk(root: Path) -> Iterator[tuple[str, dict[str, tuple[int, float]] | None]]:
    """Yield every directory with its media files. Links are skipped, so the walk cannot leave ``root``."""
    stack = [root]
    while stack:
        current = stack.pop()
        directory = current.relative_to(root).as_posix() if current != root else ""
        files: dict[str, tuple[int, float]] = {}
        inside = []
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            entry.name.encode()
                            if not entry.name.startswith("."):
                                inside.append(Path(entry.path))
                        elif local_type(entry.name) and entry.is_file(follow_symlinks=False):
                            info = entry.stat(follow_symlinks=False)
                            name = f"{directory}/{entry.name}" if directory else entry.name
                            name.encode()  # Names that are not valid text cannot be stored.
                            files[name] = (info.st_size, info.st_mtime)
                    except (OSError, UnicodeError):
                        continue
        except OSError:
            yield directory, None
            continue
        stack += sorted(inside, reverse=True)
        yield directory, files
