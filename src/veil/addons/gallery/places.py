# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The folders inside of the chosen ones, kept in the database. Looking at one never searches the disk.

Pages only know the number of a folder. Its place on the disk stays here.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from pathlib import PurePosixPath
from typing import Any

from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import N
from veil.core.naming import natural

MAX_PLACES = 50_000  # With more, only the ones with files are known.
BATCH = 500
COVERS = 4
MOVING = "moving"  # Pictures that move, next to the kinds of files that core/media_types.py knows.
GONE = N("This folder no longer exists.")
# ruff: noqa: S608 - only fixed names and question marks are put together here.


def parent_of(directory: str) -> str:
    return directory.rpartition("/")[0]


def with_parents(directories: Iterable[str]) -> set[str]:
    """Return these places and all around them."""
    found = {""}
    for directory in directories:
        while directory not in found:
            found.add(directory)
            directory = parent_of(directory)
    return found


def below(directory: str) -> tuple[str, str]:
    """Return between which texts all places inside of a folder are. "0" is the sign after "/"."""
    return f"{directory}/", f"{directory}0"


def _of_kinds(kinds: Sequence[str]) -> tuple[str, list[str]]:
    """Return a condition for the types of files that an index can answer."""
    if MOVING in kinds:
        return "moving = 1", []
    ranges = " OR ".join("(mime > ? AND mime < ?)" for _ in kinds) or "0"
    return f"({ranges})", [edge for kind in kinds for edge in below(kind)]


class Places:
    def __init__(self, database: Database) -> None:
        self._database = database

    # --- Keeping them ---

    def add(self, folder: int, directory: str) -> int:
        """Return the number of a folder. It and the ones around it become known if they are new."""
        find = "SELECT id FROM gallery_places WHERE folder = ? AND directory = ?"
        rows = self._database.read(find, folder, directory)
        if not rows:
            with self._database.transaction():
                for item in sorted(with_parents([directory])):
                    self._insert(folder, item)
            rows = self._database.read(find, folder, directory)
        return int(rows[0]["id"])

    def _insert(self, folder: int, directory: str) -> None:
        self._database.write(
            "INSERT OR IGNORE INTO gallery_places (folder, directory, parent) VALUES (?, ?, ?)",
            folder, directory, parent_of(directory) if directory else None,
        )  # fmt: skip

    def newest(self) -> int:
        return int(self._database.read("SELECT IFNULL(MAX(id), 0) AS id FROM gallery_places")[0]["id"])

    def stamps(self, folder: int) -> dict[str, str]:
        """Return all folders inside of a chosen one, with what they looked like when they were last read."""
        rows = self._database.read("SELECT directory, stamp FROM gallery_places WHERE folder = ?", folder)
        return {row["directory"]: row["stamp"] for row in rows}

    def remember(self, folder: int, stamps: Mapping[str, str]) -> None:
        """Write down what folders look like, after their files were compared."""
        known = self.stamps(folder)
        new = [(stamp, folder, place) for place, stamp in stamps.items() if known.get(place, stamp) != stamp]
        for start in range(0, len(new), BATCH):
            with self._database.transaction():
                for values in new[start : start + BATCH]:
                    self._database.write(
                        "UPDATE gallery_places SET stamp = ? WHERE folder = ? AND directory = ?", *values
                    )

    def compare(
        self, folder: int, seen: Collection[str], with_files: Iterable[str], unreadable: Sequence[str], newest: int,
        within: str = "",
    ) -> int:  # fmt: skip
        """Write what a search of the disk found. Return how many folders are new or gone.

        Places after ``newest`` were made while the search ran, so it may have missed them. It only looked ``within`` a place.
        """
        there = set(seen) if len(seen) <= MAX_PLACES else with_parents(with_files)
        known = {
            row["directory"]: row["id"]
            for row in self._database.read(
                "SELECT id, directory FROM gallery_places WHERE folder = ?", folder
            )
        }
        new = sorted(there - known.keys())
        gone = [
            number for directory, number in known.items()
            if directory and directory not in there and number <= newest and is_below(directory, [within]) and not is_below(directory, unreadable)
        ]  # fmt: skip
        for start in range(0, len(new), BATCH):  # Short transactions, so that nobody has to wait.
            with self._database.transaction():
                for directory in new[start : start + BATCH]:
                    self._insert(folder, directory)
        for start in range(0, len(gone), BATCH):
            with self._database.transaction():
                for number in gone[start : start + BATCH]:
                    self.remove(number)
        return len(new) + len(gone)

    def remove(self, place: int) -> None:
        self._database.write("DELETE FROM gallery_places WHERE id = ?", place)

    def forget_folder(self, folder: int) -> None:
        """Forget what is inside of a chosen folder. The folder itself keeps its number."""
        self._database.write("DELETE FROM gallery_places WHERE folder = ? AND directory <> ''", folder)
        self._database.write("UPDATE gallery_places SET stamp = '' WHERE folder = ?", folder)

    def full(self) -> bool:
        return int(self._database.read("SELECT COUNT(*) AS n FROM gallery_places")[0]["n"]) >= MAX_PLACES

    # --- Looking at them ---

    def find(self, place: object) -> tuple[int, str]:
        """Return the chosen folder and the place in it. These two never leave Veil."""
        rows = self._database.read("SELECT folder, directory FROM gallery_places WHERE id = ?", place)
        if not rows:
            raise Problem(GONE, status=404, code="folder_gone")
        return rows[0]["folder"], rows[0]["directory"]

    def named(self, folders: Collection[int], fits: Callable[[str], bool]) -> list[tuple[int, str]]:
        """Return the numbers and places of folders with a name that fits, the outermost first."""
        rows = self._database.read("SELECT id, folder, directory FROM gallery_places WHERE directory <> ''")
        found = [
            (row["id"], row["directory"])
            for row in rows
            if row["folder"] in folders and fits(row["directory"].rpartition("/")[2])
        ]
        return sorted(found, key=lambda item: (item[1].count("/"), natural(item[1])))

    def inside(self, folder: int, directory: str) -> list[int]:
        """Return the folders directly inside of one, in the order that people expect."""
        rows = self._database.read(
            "SELECT id, directory FROM gallery_places WHERE folder = ? AND parent = ?", folder, directory
        )
        start = len(directory) + 1 if directory else 0
        return [row["id"] for row in sorted(rows, key=lambda row: natural(row["directory"][start:]))]

    def trail(self, folder: int, directory: str) -> list[int]:
        """Return the numbers of the folders on the way to one, the chosen folder first."""
        way = [directory]
        while way[-1]:
            way.append(parent_of(way[-1]))
        return [self.add(folder, item) for item in reversed(way)]

    def describe(self, place: int, kinds: Sequence[str]) -> dict[str, Any]:
        """Return the name of a folder, how many files are in it and below it, and whether it has folders."""
        folder, directory = self.find(place)
        more = self._database.read(
            "SELECT 1 FROM gallery_places WHERE folder = ? AND parent = ? LIMIT 1", folder, directory
        )
        return {
            "id": place, "name": PurePosixPath(directory).name, "inside": bool(more),
            "count": self.count(folder, directory, kinds),
        }  # fmt: skip

    @staticmethod
    def _ranges(directory: str) -> list[tuple[str, tuple[str, ...]]]:
        """Conditions for everything in a folder: first what is directly in it, then what is below it."""
        direct = ("directory = ?", (directory,))
        return [direct, ("directory > ? AND directory < ?", below(directory)) if directory else ("directory > ''", ())]  # fmt: skip

    def count(self, folder: int, directory: str, kinds: Sequence[str]) -> int:
        types, edges = _of_kinds(kinds)
        return sum(
            int(self._database.read(
                f"SELECT COUNT(*) AS n FROM gallery_media WHERE folder = ? AND {where} AND {types}", folder, *values, *edges
            )[0]["n"])
            for where, values in self._ranges(directory)
        )  # fmt: skip

    def covers(self, folder: int, directory: str, kinds: Sequence[str]) -> list[tuple[int, int]]:
        """Return up to four files that have a small picture, with the time of their last change."""
        found: list[tuple[int, int]] = []
        for kind in kinds:
            types, edges = _of_kinds([kind])
            for where, values in self._ranges(directory):
                if len(found) < COVERS:
                    found += [
                        (row["id"], int(row["modified"]))
                        for row in self._database.read(
                            f"SELECT id, modified FROM gallery_media WHERE folder = ? AND {where} AND {types} AND broken = 0"
                            " LIMIT ?", folder, *values, *edges, COVERS - len(found),
                        )
                    ]  # fmt: skip
        return found


def is_below(directory: str, places: Iterable[str]) -> bool:
    """Whether a place is one of these or inside of one."""
    return any(directory == item or directory.startswith(f"{item}/") or not item for item in places)
