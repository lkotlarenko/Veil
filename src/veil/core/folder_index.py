# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Keeps a list of the files in the folders of a person, for addons that know more about each file.

A file keeps its row and its number when it moves, or when it is away for a while. So everything that somebody did with
it stays. Each addon has two tables: one with folders (``id``, ``path``), and one with files. The latter needs
the columns ``id``, ``folder``, ``relative``, ``directory``, ``size``, ``modified``, ``gone``, ``looked``, ``broken``, ``title``,
``sort``, ``search`` and ``added``, and may have more.
"""

from __future__ import annotations

import os
import re
import stat
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePath
from typing import Any

from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.finding import plain
from veil.core.job import Job
from veil.core.naming import natural
from veil.security.paths import resolve_inside

BATCH = 200
MAX_DEPTH = 40
_TABLE = re.compile(r"[a-z]+_[a-z]+")


@dataclass(frozen=True)
class Kept:
    """What an addon remembers about files. All texts here are fixed parts of SQL and never come from a person.

    ``free`` is true for a row ``{row}`` with which nobody did anything, so that it may be forgotten with its file.
    ``latest`` says which of the others stay if there are more than ``most_gone``.
    """

    folders: str
    files: str
    accepts: Callable[[str], bool]
    free: str
    latest: str
    most: int
    most_gone: int
    too_many: Callable[[], str]
    counted: Callable[[int], str]
    reading: Callable[[], str]

    def __post_init__(self) -> None:
        if not _TABLE.fullmatch(self.folders) or not _TABLE.fullmatch(self.files):
            raise ValueError("not a table")


def readable(value: str) -> str:
    """Make names readable that are not valid text. They exist on Linux."""
    return value.encode("utf-8", "replace").decode()


def number_in(value: object) -> int:
    """The number of a row, as pages send it. 0 is never one."""
    if type(value) is int:
        return value if 0 < value < 10**15 else 0
    return int(value) if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) < 16 else 0  # fmt: skip


def _entries(root: Path, accepts: Callable[[str], bool]) -> Iterator[tuple[str, dict[str, tuple[int, float]] | None]]:  # fmt: skip
    """Walk through a folder without following links. Yield each directory with its files, or None if it cannot be read."""
    waiting = [("", 0)]
    while waiting:
        directory, depth = waiting.pop()
        files: dict[str, tuple[int, float]] = {}
        try:
            with os.scandir(root / directory) as entries:
                # What comes together is numbered by name, not by the order of the disk.
                for entry in sorted(entries, key=lambda entry: entry.name):
                    relative = f"{directory}/{entry.name}" if directory else entry.name
                    if entry.name.startswith("."):
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        if depth < MAX_DEPTH:
                            waiting.append((relative, depth + 1))
                    elif accepts(entry.name):
                        info = entry.stat(follow_symlinks=False)
                        if stat.S_ISREG(info.st_mode):
                            files[relative] = (info.st_size, info.st_mtime)
        except OSError:
            yield directory, None
            continue
        yield directory, files


class FolderIndex:
    """``folders`` returns the chosen folders by the name under which they are remembered, which is mostly their path.

    ``read`` finds out what a file says about itself. It returns the columns to change, or nothing if the file is not there.
    """

    def __init__(
        self, database: Database, kept: Kept, folders: Callable[[], Mapping[str, Path]],
        read: Callable[[Any, Path, Path, Job | None], dict[str, Any]], clock: Callable[[], float] = time.time,
    ) -> None:  # fmt: skip
        self._database = database
        self._kept = kept
        self._chosen = folders
        self._read = read
        self._clock = clock

    # --- Folders ---

    def folders(self) -> dict[int, Path]:
        """Return the chosen folders that can be read now."""
        table, found = self._kept.folders, {}
        for name, path in self._chosen().items():
            rows = self._database.read(f"SELECT id FROM {table} WHERE path = ?", name)  # noqa: S608 - fixed name
            if not rows:
                self._database.write(f"INSERT OR IGNORE INTO {table} (path) VALUES (?)", name)  # noqa: S608 - fixed name
                rows = self._database.read(f"SELECT id FROM {table} WHERE path = ?", name)  # noqa: S608 - fixed name
            found[int(rows[0]["id"])] = path
        return found

    def here(self, row: str) -> tuple[str, list[int]]:
        """The condition for files that can be opened now. ``row`` is the name of the table in the question."""
        folders = list(self.folders())
        return f"{row}.gone = 0 AND {row}.folder IN ({','.join('?' * len(folders))})", folders

    def count(self) -> int:
        where, folders = self.here("s")
        return int(self._database.read(f"SELECT COUNT(*) AS n FROM {self._kept.files} s WHERE {where}", *folders)[0]["n"])  # noqa: S608 - question marks  # fmt: skip

    def leave_folders(self, chosen: Iterable[str]) -> None:
        """The person does not want some folders any more. What somebody did with their files comes back with the folder."""
        keep = set(chosen)
        for row in self._database.read(f"SELECT id, path FROM {self._kept.folders}"):  # noqa: S608 - fixed name
            if row["path"] not in keep:
                self._database.write(f"UPDATE {self._kept.files} SET gone = 1 WHERE folder = ?", row["id"])  # noqa: S608 - fixed name
        self._forget_untouched()

    # --- Reading the disk ---

    def scan(self, job: Job) -> tuple[int, int, int]:
        """Compare the folders with the list, and read new files. Return how many there are, have changed and were read."""
        seen = changed = 0
        for folder, root in self.folders().items():
            visited, unreadable = set(), []
            for directory, files in _entries(root, self._kept.accepts):
                job.check()
                if files is None:
                    unreadable.append(directory)
                    continue
                visited.add(directory)
                seen += len(files)
                if seen > self._kept.most:
                    raise Problem(self._kept.too_many())
                changed += self._compare(folder, root, directory, files)
                job.progress(current=self._kept.counted(seen))
            changed += self._leave(folder, visited, unreadable)
        self._find_moved()
        self._forget_untouched()
        return seen, changed, self._read_new(job)

    def _compare(self, folder: int, root: Path, directory: str, files: dict[str, tuple[int, float]]) -> int:
        """Write the differences of one directory."""
        table = self._kept.files
        rows = self._database.read(f"SELECT id, relative, size, modified, gone FROM {table} WHERE folder = ? AND directory = ?", folder, directory)  # noqa: S608 - fixed name  # fmt: skip
        known = {row["relative"]: row for row in rows}
        work: list[tuple[str, tuple[Any, ...]]] = []
        for relative, (size, modified) in files.items():
            old = known.pop(relative, None)
            if old is None:
                work.append(self._new(folder, relative, size, modified))
            elif (old["size"], old["modified"]) != (size, modified):
                work.append((f"UPDATE {table} SET size = ?, modified = ?, gone = 0, looked = 0, broken = 0 WHERE id = ?", (size, modified, old["id"])))  # noqa: S608 - fixed name  # fmt: skip
            elif old["gone"]:
                work.append((f"UPDATE {table} SET gone = 0 WHERE id = ?", (old["id"],)))  # noqa: S608 - fixed name
        # A file may have been added after the directory was read, so look once more.
        work += [(f"UPDATE {table} SET gone = 1 WHERE id = ?", (old["id"],)) for relative, old in known.items()  # noqa: S608 - fixed name
                 if not old["gone"] and not (root / relative).exists()]  # fmt: skip
        for start in range(0, len(work), BATCH):  # Short transactions, so that nobody has to wait.
            with self._database.transaction():
                for sql, values in work[start : start + BATCH]:
                    self._database.write(sql, *values)
        return len(work)

    def _new(self, folder: int, relative: str, size: int, modified: float) -> tuple[str, tuple[Any, ...]]:
        directory, _, name = relative.rpartition("/")
        title = readable(PurePath(name).stem)
        return (
            f"INSERT OR IGNORE INTO {self._kept.files} (folder, relative, directory, size, modified, title, sort, search, added)"  # noqa: S608 - fixed name
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (folder, relative, directory, size, modified, title, natural(title), plain(title), self._clock()),
        )

    def _leave(self, folder: int, visited: set[str], unreadable: Sequence[str]) -> int:
        """Files in deleted directories are gone. Those in unreadable ones may come back."""
        table, changed = self._kept.files, 0
        for row in self._database.read(f"SELECT DISTINCT directory FROM {table} WHERE folder = ? AND gone = 0", folder):  # noqa: S608 - fixed name  # fmt: skip
            directory = row["directory"]
            away = any(not top or directory == top or directory.startswith(f"{top}/") for top in unreadable)
            if directory not in visited and not away:
                changed += self._database.write(f"UPDATE {table} SET gone = 1 WHERE folder = ? AND directory = ?", folder, directory)  # noqa: S608 - fixed name  # fmt: skip
        return changed

    def _find_moved(self) -> None:
        """A new file that is exactly like one that has gone is the same file at another place."""
        table = self._kept.files
        rows = self._database.read(
            f"SELECT new.id AS new, old.id AS old, new.folder, new.relative, new.directory, new.modified FROM {table} old"  # noqa: S608 - fixed name
            f" JOIN {table} new ON new.size = old.size AND new.gone = 0 AND new.looked = 0 AND {self._kept.free.format(row='new')}"
            " AND (new.modified = old.modified OR substr(new.relative, length(new.directory) + 1) = substr(old.relative, length(old.directory) + 1))"
            " WHERE old.gone = 1 AND old.looked = 1 AND new.id <> old.id ORDER BY old.id, new.id"
        )  # fmt: skip
        used: set[int] = set()
        for row in rows:
            if row["new"] in used or row["old"] in used:
                continue
            used |= {row["new"], row["old"]}
            with self._database.transaction():
                self._database.write(f"DELETE FROM {table} WHERE id = ?", row["new"])  # noqa: S608 - fixed name
                self._database.write(f"UPDATE {table} SET folder = ?, relative = ?, directory = ?, modified = ?, gone = 0 WHERE id = ?",  # noqa: S608 - fixed name
                                     row["folder"], row["relative"], row["directory"], row["modified"], row["old"])  # fmt: skip

    def _forget_untouched(self) -> None:
        """Forget files that have gone, except those with which somebody did something."""
        table = self._kept.files
        self._database.write(
            f"DELETE FROM {table} WHERE gone = 1 AND (({self._kept.free.format(row=table)})"  # noqa: S608 - fixed texts
            f" OR id NOT IN (SELECT id FROM {table} WHERE gone = 1 ORDER BY {self._kept.latest} DESC, id DESC LIMIT ?))", self._kept.most_gone,
        )  # fmt: skip

    def _read_new(self, job: Job) -> int:
        """Read all files that are new or changed."""
        where, folders = self.here("s")
        ids = [row["id"] for row in self._database.read(f"SELECT s.id FROM {self._kept.files} s WHERE {where} AND s.looked = 0 ORDER BY s.relative", *folders)]  # noqa: S608 - question marks  # fmt: skip
        for start in range(0, len(ids), BATCH):
            found = []
            for number, file in enumerate(ids[start : start + BATCH], start=start + 1):
                job.check()
                found.append((file, self._read_one(file, job)))
                job.progress(done=number, total=len(ids), current=self._kept.reading())
            with self._database.transaction():
                for file, columns in found:
                    self._write(file, columns)
        return len(ids)

    def _read_one(self, file: int, job: Job | None) -> dict[str, Any]:
        rows = self._database.read(f"SELECT * FROM {self._kept.files} WHERE id = ?", file)  # noqa: S608 - fixed name
        root = self.folders().get(rows[0]["folder"]) if rows else None
        path = resolve_inside(root, rows[0]["relative"]) if root is not None else None
        return self._read(rows[0], root, path, job) if root is not None and path is not None else {}

    def _write(self, file: int, columns: Mapping[str, Any]) -> None:
        if columns:
            names = ", ".join(f"{name} = ?" for name in columns)
            self._database.write(f"UPDATE {self._kept.files} SET looked = 1, {names} WHERE id = ?", *columns.values(), file)  # noqa: S608 - names of columns, from the addon  # fmt: skip

    def look_again(self, file: int) -> None:
        """Read one file again, such as after its row was changed."""
        self._write(file, self._read_one(file, None))

    def add(self, root: Path, files: Iterable[Path]) -> int:
        """Take in new files at once, without looking through all folders."""
        folder = next((number for number, path in self.folders().items() if path == root), None)
        if folder is None or self.count() >= self._kept.most:
            return 0
        added = 0
        for path in files:
            if not self._kept.accepts(path.name):
                continue
            try:
                info, relative = path.lstat(), path.relative_to(root).as_posix()
            except (OSError, ValueError):
                continue  # The next search for files decides.
            sql, values = self._new(folder, relative, info.st_size, info.st_mtime)
            added += self._database.write(sql, *values)
        rows = self._database.read(f"SELECT id FROM {self._kept.files} WHERE folder = ? AND looked = 0 ORDER BY id DESC LIMIT ?", folder, min(added, BATCH))  # noqa: S608 - fixed name  # fmt: skip
        for row in rows:
            self._write(row["id"], self._read_one(row["id"], None))
        return added

    # --- One file ---

    def number_of(self, root: Path, file: Path) -> int | None:
        """The number of a file in one of the chosen folders."""
        folder = next((number for number, path in self.folders().items() if path == root), 0)
        rows = self._database.read(f"SELECT id FROM {self._kept.files} WHERE folder = ? AND relative = ?", folder, file.relative_to(root).as_posix())  # noqa: S608 - fixed name  # fmt: skip
        return int(rows[0]["id"]) if rows else None

    def row(self, file: object) -> Any | None:
        rows = self._database.read(f"SELECT * FROM {self._kept.files} WHERE id = ?", number_in(file))  # noqa: S608 - fixed name  # fmt: skip
        return rows[0] if rows else None

    def locate(self, row: Any) -> tuple[Path, Path] | None:
        """Return the checked file of a row and its chosen folder."""
        root = self.folders().get(row["folder"])
        path = resolve_inside(root, row["relative"]) if root is not None else None
        return (path, root) if root is not None and path is not None and self._kept.accepts(path.name) else None  # fmt: skip

    # --- The folders as places ---

    def places(self, inside: str) -> list[tuple[str, str, int]] | None:
        """Return the folders in a folder: their id, name, and how many files are in them.

        ``inside`` is the number of a chosen folder, and the way in it. None means that it is not there any more.
        """
        folders, table = self.folders(), self._kept.files
        if not inside:
            rows = {row["folder"]: row["n"] for row in self._database.read(f"SELECT folder, COUNT(*) AS n FROM {table} WHERE gone = 0 GROUP BY folder")}  # noqa: S608 - fixed name  # fmt: skip
            return [(str(number), readable(path.name or str(path)), rows.get(number, 0)) for number, path in folders.items()]  # fmt: skip
        number, _, directory = inside.partition("/")
        folder = number_in(number)
        if folder not in folders:
            return None
        start = f"{directory}/" if directory else ""
        found: dict[str, int] = {}
        for row in self._database.read(f"SELECT directory, COUNT(*) AS n FROM {table} WHERE folder = ? AND gone = 0 AND substr(directory, 1, ?) = ? GROUP BY directory",  # noqa: S608 - fixed name
                                       folder, len(start), start):  # fmt: skip
            if name := row["directory"][len(start) :].partition("/")[0]:
                found[name] = found.get(name, 0) + row["n"]
        return [(f"{folder}/{start}{name}", readable(name), count) for name, count in sorted(found.items(), key=lambda one: natural(one[0]))]  # fmt: skip

    def place_name(self, place: str) -> str:
        number, _, directory = place.partition("/")
        folder = self.folders().get(number_in(number))
        return readable(directory.rpartition("/")[2] or (folder.name if folder else ""))


def in_place(place: str, row: str) -> tuple[str, list[Any]]:
    """The condition for files in one of the places above, and in the folders inside of it."""
    number, _, directory = place.partition("/")
    inside = f"{directory}/"
    return (
        f"{row}.folder = ? AND ({row}.directory = ? OR substr({row}.directory, 1, ?) = ? OR ? = '')",
        [number_in(number), directory, len(inside), inside, directory],
    )
