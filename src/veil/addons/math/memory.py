# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What Math remembers: calculations, results with a name, and how somebody arranged the tools."""

from __future__ import annotations

import json
import re
from typing import Any

from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.i18n import t

MIGRATIONS: tuple[Migration, ...] = (
    (
        "CREATE TABLE math_history (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, value TEXT NOT NULL,"
        " name TEXT NOT NULL)",
        "CREATE TABLE math_names (name TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID",
        "CREATE TABLE math_prefs (name TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID",
    ),
)
MAX_HISTORY = 100
MAX_NAMES = 50
MAX_TEXT = 1200  # The page takes 1000 characters. Another decimal sign never makes a text longer.
MAX_TOOLS = 100
# A fraction such as -3/4, or an ordinary number such as 1.5e-7. The page reads nothing else.
VALUE = re.compile(r"-?\d{1,200}/[1-9]\d{0,199}|-?\d{1,25}(\.\d{1,25})?(e[+-]?\d{1,3})?", re.ASCII)
NAME = re.compile(r"[a-z][a-z0-9_]{0,19}", re.ASCII)
TOOL = re.compile(r"[a-z][a-z0-9-]{0,29}", re.ASCII)
PREFS: dict[str, Any] = {"decimal": "auto", "degrees": True, "pinned": [], "hidden": [], "order": []}


class Memory:
    def __init__(self, database: Database) -> None:
        self._database = database

    def state(self) -> dict[str, Any]:
        prefs = {
            row["name"]: json.loads(row["value"]) for row in self._database.read("SELECT * FROM math_prefs")
        }
        return {
            "prefs": PREFS | {name: value for name, value in prefs.items() if name in PREFS},
            "history": [dict(row) for row in self._database.read("SELECT * FROM math_history ORDER BY id DESC")],
            "names": {row["name"]: row["value"] for row in self._database.read("SELECT * FROM math_names ORDER BY name")},
        }  # fmt: skip

    def add(self, text: object, value: object, name: object) -> None:
        """Remember a calculation. A result that is too long to be kept has no value, and then no name either."""
        if (
            not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT or not text.isprintable()
            or not isinstance(value, str) or not (VALUE.fullmatch(value) or (value == "" and name == ""))
            or not isinstance(name, str) or not (name == "" or NAME.fullmatch(name))
        ):  # fmt: skip
            raise Problem("Veil could not keep this calculation.")
        with self._database.transaction():
            if name:
                self._database.write("INSERT OR REPLACE INTO math_names VALUES (?, ?)", name, value)
                if len(self._database.read("SELECT name FROM math_names")) > MAX_NAMES:
                    raise Problem(t("Math keeps up to {most} names. Delete one first.", most=MAX_NAMES))
            self._database.write(
                "INSERT INTO math_history (text, value, name) VALUES (?, ?, ?)", text.strip(), value, name
            )
            self._database.write(
                "DELETE FROM math_history WHERE id NOT IN (SELECT id FROM math_history ORDER BY id DESC LIMIT ?)",
                MAX_HISTORY,
            )

    def forget(self, what: object, name: object = None) -> None:
        if what == "history":
            self._database.write("DELETE FROM math_history")
        elif what == "name" and isinstance(name, str):
            self._database.write("DELETE FROM math_names WHERE name = ?", name)
        else:
            raise Problem("Veil could not read this choice.")

    def set_prefs(self, values: object) -> None:
        if (
            not isinstance(values, dict)
            or not values
            or not all(_is_choice(*item) for item in values.items())
        ):
            raise Problem("Veil could not read this choice.")
        with self._database.transaction():
            for name, value in values.items():
                self._database.write(
                    "INSERT OR REPLACE INTO math_prefs VALUES (?, ?)", name, json.dumps(value)
                )


def _is_choice(name: object, value: object) -> bool:
    if name == "decimal":
        return value in ("auto", ".", ",")
    if name == "degrees":
        return isinstance(value, bool)
    return (
        name in ("pinned", "hidden", "order")
        and isinstance(value, list)
        and len(value) <= MAX_TOOLS
        and all(isinstance(tool, str) and TOOL.fullmatch(tool) for tool in value)
        and len(set(value)) == len(value)
    )
