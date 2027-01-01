# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What Text remembers: which tools are pinned, the recipes and patterns. Never a text that somebody works with."""

from __future__ import annotations

import contextlib
import json
import re
from typing import Any

from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.i18n import t

MIGRATIONS: tuple[Migration, ...] = (
    ("CREATE TABLE text_prefs (name TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID",),
    (
        """CREATE TABLE text_patterns (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL, pattern TEXT NOT NULL, instead TEXT NOT NULL,
            exact INTEGER NOT NULL, dot INTEGER NOT NULL, tags TEXT NOT NULL)""",
    ),
)
MAX_PINNED = 50
MAX_RECIPES = 50
MAX_STEPS = 20
MAX_NAME = 60
MAX_OPTIONS = 8
MAX_OPTION = 1000  # Characters.
MAX_NUMBER = 1_000_000
MAX_PATTERNS = 500
MAX_PATTERN = 1000  # Characters.
MAX_TAGS = 10
MAX_TAG = 30
ID = re.compile(r"[a-z0-9][a-z0-9-]{0,39}", re.ASCII)
PREFS: dict[str, Any] = {"pinned": None, "recipes": []}


class Memory:
    def __init__(self, database: Database) -> None:
        self._database = database

    def state(self) -> dict[str, Any]:
        prefs = dict(PREFS)
        for row in self._database.read("SELECT * FROM text_prefs"):
            # A restored backup may have brought something else.
            with contextlib.suppress(ValueError, RecursionError):
                value = json.loads(row["value"])
                _check({row["name"]: value})
                prefs[row["name"]] = value
        return prefs

    def set_prefs(self, values: object) -> None:
        checked = _check(values)
        with self._database.transaction():
            for name, value in checked.items():
                self._database.write(
                    "INSERT OR REPLACE INTO text_prefs VALUES (?, ?)", name, json.dumps(value)
                )

    def patterns(self) -> dict[str, Any]:
        return {
            "patterns": [
                {
                    **dict(row),
                    "exact": bool(row["exact"]),
                    "dot": bool(row["dot"]),
                    "tags": _tags(row["tags"]),
                }
                for row in self._database.read(
                    "SELECT * FROM text_patterns ORDER BY name COLLATE NOCASE, id LIMIT ?", MAX_PATTERNS
                )
            ]
        }

    def keep_pattern(self, values: dict[str, Any]) -> None:
        """Keep a new pattern, or change the one with this id."""
        name, pattern, instead, tags = (values.get(key) for key in ("name", "pattern", "instead", "tags"))
        if not isinstance(name, str) or not name.strip() or len(name) > MAX_NAME or not name.isprintable():
            raise Problem(t("A pattern needs a name with up to {most} characters.", most=MAX_NAME))
        if not isinstance(pattern, str) or not pattern or not isinstance(instead, str):
            raise Problem("Veil could not read this pattern.")
        if max(len(pattern), len(instead)) > MAX_PATTERN:
            raise Problem(t("A pattern can have up to {most} characters.", most=MAX_PATTERN))
        if (
            not isinstance(tags, list)
            or len(tags) > MAX_TAGS
            or not all(isinstance(tag, str) and 0 < len(tag) <= MAX_TAG and tag.isprintable() for tag in tags)
        ):
            raise Problem("Veil could not read these tags.")
        row = (name.strip(), pattern, instead, values.get("exact") is True, values.get("dot") is True, json.dumps(tags))  # fmt: skip
        known = values.get("id")
        with self._database.transaction():
            if known is not None:
                if type(known) is not int or not self._database.write(
                    "UPDATE text_patterns SET name = ?, pattern = ?, instead = ?, exact = ?, dot = ?, tags = ? WHERE id = ?",
                    *row, known,
                ):  # fmt: skip
                    raise Problem("This pattern does not exist any more.", status=404)
                return
            if self._database.read("SELECT count(*) AS count FROM text_patterns")[0]["count"] >= MAX_PATTERNS:
                raise Problem(t("Veil keeps up to {most} patterns. Delete one first.", most=MAX_PATTERNS))
            self._database.write(
                "INSERT INTO text_patterns (name, pattern, instead, exact, dot, tags) VALUES (?, ?, ?, ?, ?, ?)",
                *row,
            )

    def delete_pattern(self, known: object) -> None:
        if type(known) is not int or not 0 < known < 2**62:
            raise Problem("This pattern does not exist any more.", status=404)
        self._database.write("DELETE FROM text_patterns WHERE id = ?", known)


def _tags(text: str) -> list[str]:
    with contextlib.suppress(ValueError, RecursionError):
        found = json.loads(text)
        if isinstance(found, list):
            return [tag for tag in found if isinstance(tag, str)][:MAX_TAGS]
    return []


def _check(values: object) -> dict[str, Any]:
    if not isinstance(values, dict) or not values or not values.keys() <= PREFS.keys():
        raise Problem("Veil could not read this choice.")
    if "pinned" in values and not _are_ids(values["pinned"], MAX_PINNED):
        raise Problem("Veil could not read this choice.")
    if "recipes" in values:
        _check_recipes(values["recipes"])
    return values


def _is_id(value: object) -> bool:
    return isinstance(value, str) and bool(ID.fullmatch(value))


def _are_ids(value: object, most: int) -> bool:
    return (
        isinstance(value, list)
        and len(value) <= most
        and all(map(_is_id, value))
        and len(set(value)) == len(value)
    )


def _is_option(name: object, value: object) -> bool:
    if isinstance(value, str):
        fits = len(value) <= MAX_OPTION
    else:
        fits = isinstance(value, bool) or (type(value) is int and abs(value) <= MAX_NUMBER)
    return _is_id(name) and fits


def _is_step(step: object) -> bool:
    if not isinstance(step, dict) or not step.keys() <= {"do", "with"} or not _is_id(step.get("do")):
        return False
    options = step.get("with", {})
    return (
        isinstance(options, dict)
        and len(options) <= MAX_OPTIONS
        and all(_is_option(*item) for item in options.items())
    )


def _check_recipes(recipes: object) -> None:
    if not isinstance(recipes, list) or not all(
        isinstance(item, dict) and item.keys() == {"id", "name", "steps"} for item in recipes
    ):
        raise Problem("Veil could not read these recipes.")
    if len(recipes) > MAX_RECIPES:
        raise Problem(t("Veil keeps up to {most} recipes. Delete one first.", most=MAX_RECIPES))
    if not _are_ids([item["id"] for item in recipes], MAX_RECIPES):
        raise Problem("Veil could not read these recipes.")
    for item in recipes:
        name, steps = item["name"], item["steps"]
        if not isinstance(name, str) or not name.strip() or len(name) > MAX_NAME or not name.isprintable():
            raise Problem(t("A recipe needs a name with up to {most} characters.", most=MAX_NAME))
        if not isinstance(steps, list) or not 0 < len(steps) <= MAX_STEPS or not all(map(_is_step, steps)):
            raise Problem(t("A recipe needs between one and {most} steps.", most=MAX_STEPS))
