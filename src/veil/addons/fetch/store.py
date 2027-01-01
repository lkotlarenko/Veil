# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The list of downloads. It survives a restart, and every change is written at once."""

from __future__ import annotations

import json
import secrets
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from veil.addons.fetch.loader import Parts, State
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import number_text, t

WAITING, PAUSED, DONE, FAILED = "waiting", "paused", "done", "failed"
RIGHT, WRONG = "right", "wrong"
MAX_ITEMS = 2000
_ORDER = "ORDER BY packages.place, items.place"
_ITEMS = (
    "SELECT items.*, packages.root, packages.inside, packages.keeper FROM fetch_items items"
    " JOIN fetch_packages packages ON packages.id = items.package"
)


@dataclass(frozen=True)
class Goal:
    """Where files go: into a folder of the user, to another addon, or nowhere else if both are empty."""

    root: str = ""
    inside: str = ""
    keeper: str = ""


@dataclass(frozen=True)
class NewItem:
    url: str
    name: str
    size: int = -1
    checksum: str = ""
    page: str = ""  # Where the link was found.


@dataclass
class Item:
    id: int
    package: int
    token: str
    url: str
    name: str
    size: int
    loaded: int
    state: str
    note: str
    tag: str
    checksum: str
    checked: str
    unpack: bool
    speed: int
    file: str
    unpacked: str
    connections: int = 0  # 0 means as many as the settings say.
    page: str = ""
    login: bool = False  # The site only gives it to people who are signed in.
    goal: Goal = field(default_factory=Goal)
    parts: Parts = field(default_factory=list)

    def loading_state(self) -> State:
        return State(self.url, self.size if self.parts else -1, self.tag, [list(part) for part in self.parts])


def _item(row: Any) -> Item:
    return Item(
        id=row["id"], package=row["package"], token=row["token"], url=row["url"], name=row["name"], size=row["size"],
        loaded=row["loaded"], state=row["state"], note=row["note"], tag=row["tag"], checksum=row["checksum"],
        checked=row["checked"], unpack=bool(row["unpack"]), speed=row["speed"], file=row["file"], unpacked=row["unpacked"],
        connections=row["connections"], page=row["page"], login=bool(row["login"]),
        goal=Goal(row["root"], row["inside"], row["keeper"]), parts=json.loads(row["parts"]),
    )  # fmt: skip


class Store:
    """All methods may be called by any thread. ``version`` grows with every change that people see."""

    def __init__(
        self,
        database: Database,
        changed: Callable[[], None],
        arrived: Callable[[int], None] = lambda _size: None,
    ) -> None:
        self._database = database
        self._changed = changed
        self._arrived = arrived  # Told the size of each finished file.
        self.version = secrets.randbelow(2**40)  # Never the same after a restart.

    def tell(self) -> None:
        """Something that people see is different now."""
        self.version += 1
        self._changed()

    # --- Reading ---

    def items(self) -> list[Item]:
        return [_item(row) for row in self._database.read(f"{_ITEMS} {_ORDER}")]

    def packages(self) -> list[dict[str, Any]]:
        return [
            dict(row)
            for row in self._database.read(
                "SELECT id, name, root, inside, keeper FROM fetch_packages ORDER BY place"
            )
        ]

    def find(self, item_id: int) -> Item | None:
        rows = self._database.read(f"{_ITEMS} WHERE items.id = ?", item_id)
        return _item(rows[0]) if rows else None

    def get(self, item_id: object) -> Item:
        item = self.find(item_id) if isinstance(item_id, int) and not isinstance(item_id, bool) else None
        if item is None:
            raise Problem("This download is not on the list any more.", status=404)
        return item

    def waiting(self) -> list[Item]:
        return [
            _item(row) for row in self._database.read(f"{_ITEMS} WHERE items.state = ? {_ORDER}", WAITING)
        ]

    # --- Changes by people ---

    def add(
        self,
        name: str,
        goal: Goal,
        items: Sequence[NewItem],
        *,
        start: bool,
        unpack: bool,
        speed: int = 0,
        connections: int = 0,
    ) -> int:
        with self._database.transaction():
            there = self._database.read("SELECT COUNT(*) AS n FROM fetch_items")[0]["n"]
            if there + len(items) > MAX_ITEMS:
                raise Problem(
                    t(
                        "The list has room for {most} downloads. Remove finished ones first.",
                        most=number_text(MAX_ITEMS),
                    ),
                    status=409,
                )
            place = self._database.read("SELECT COALESCE(MAX(place), 0) + 1 AS n FROM fetch_packages")[0]["n"]
            self._database.write(
                "INSERT INTO fetch_packages (name, place, root, inside, keeper, created) VALUES (?, ?, ?, ?, ?, ?)",
                name, place, goal.root, goal.inside, goal.keeper, time.time(),
            )  # fmt: skip
            package = int(self._database.read("SELECT last_insert_rowid() AS id")[0]["id"])
            for number, item in enumerate(items):
                self._database.write(
                    "INSERT INTO fetch_items (place, token, package, url, name, size, state, checksum, unpack, speed,"
                    " connections, page) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    number, secrets.token_hex(16), package, item.url, item.name, item.size,
                    WAITING if start else PAUSED, item.checksum, int(unpack), speed, connections, item.page,
                )  # fmt: skip
        self.tell()
        return package

    def set_state(self, ids: Sequence[int], state: str, only: Sequence[str]) -> None:
        """Change all that are in one of these states."""
        marks = ",".join("?" for _ in only)
        with self._database.transaction():
            for item_id in ids:
                self._database.write(
                    f"UPDATE fetch_items SET state = ?, note = '' WHERE id = ? AND state IN ({marks})",  # noqa: S608 - only marks
                    state, item_id, *only,
                )  # fmt: skip
        self.tell()

    def again(self, item_id: int) -> None:
        """Forget what has arrived and start from the beginning."""
        self._database.write(
            "UPDATE fetch_items SET state = ?, note = '', tag = '', parts = '[]', loaded = 0, checked = '' WHERE id = ?",
            WAITING, item_id,
        )  # fmt: skip
        self.tell()

    def set(self, item_id: int, **values: str | int) -> None:
        """The names of the columns are written in the program, never by anybody else."""
        columns = ", ".join(f"{name} = ?" for name in values)
        self._database.write(f"UPDATE fetch_items SET {columns} WHERE id = ?", *values.values(), item_id)  # noqa: S608
        self.tell()

    def rename_package(self, package: int, name: str) -> None:
        self._database.write("UPDATE fetch_packages SET name = ? WHERE id = ?", name, package)
        self.tell()

    def move(self, table: str, item_id: int, where: str) -> None:
        """Change the order: a package among all, or a file inside of its package."""
        names = {"package": "fetch_packages", "item": "fetch_items"}
        if table not in names or where not in {"first", "up", "down", "last"}:
            raise Problem("Choose where it should go.")
        with self._database.transaction():
            if table == "item":
                rows = self._database.read(
                    "SELECT id FROM fetch_items WHERE package = (SELECT package FROM fetch_items WHERE id = ?) ORDER BY place",
                    item_id,
                )
            else:
                rows = self._database.read("SELECT id FROM fetch_packages ORDER BY place")
            order = [row["id"] for row in rows]
            if item_id not in order:
                raise Problem("This download is not on the list any more.", status=404)
            at = order.index(item_id)
            order.remove(item_id)
            order.insert(
                {"first": 0, "up": max(0, at - 1), "down": at + 1, "last": len(order)}[where], item_id
            )
            for place, row_id in enumerate(order):
                self._database.write(f"UPDATE {names[table]} SET place = ? WHERE id = ?", place, row_id)  # noqa: S608
        self.tell()

    def first(self, ids: Sequence[int]) -> None:
        """Bring files to the top, in the order that they have: their packages before all others, and they before the rest of each."""
        wanted = set(ids)
        items = [(item.id, item.package) for item in self.items()]
        order = list(dict.fromkeys([package for number, package in items if number in wanted] + [package for _, package in items]))  # fmt: skip
        with self._database.transaction():
            for place, package in enumerate(order):
                self._database.write("UPDATE fetch_packages SET place = ? WHERE id = ?", place, package)
            for place, (number, _) in enumerate(sorted(items, key=lambda one: one[0] not in wanted)):
                self._database.write("UPDATE fetch_items SET place = ? WHERE id = ?", place, number)
        self.tell()

    def remove(self, ids: Sequence[int]) -> None:
        with self._database.transaction():
            for item_id in ids:
                self._database.write("DELETE FROM fetch_items WHERE id = ?", item_id)
            self._database.write(
                "DELETE FROM fetch_packages WHERE NOT EXISTS (SELECT 1 FROM fetch_items WHERE package = fetch_packages.id)"
            )
        self.tell()

    # --- Changes by the work ---

    def progress(self, item_id: int, state: State) -> None:
        """Remember what the disk has. People see this through the running download."""
        self._database.write(
            "UPDATE fetch_items SET size = ?, tag = ?, parts = ?, loaded = ? WHERE id = ?",
            state.size, state.tag, json.dumps(state.parts), state.loaded, item_id,
        )  # fmt: skip

    def done(self, item_id: int, file: str, note: str) -> None:
        self._database.write(
            "UPDATE fetch_items SET state = ?, file = ?, note = ?, parts = '[]', finished = ? WHERE id = ?",
            DONE, file, note, time.time(), item_id,
        )  # fmt: skip
        for row in self._database.read("SELECT loaded FROM fetch_items WHERE id = ?", item_id):
            self._arrived(row["loaded"])
        self.tell()

    def failed(self, item_id: int, note: str, login: bool = False) -> None:
        self._database.write(
            "UPDATE fetch_items SET state = ?, note = ?, login = ? WHERE id = ?",
            FAILED,
            note,
            int(login),
            item_id,
        )
        self.tell()
