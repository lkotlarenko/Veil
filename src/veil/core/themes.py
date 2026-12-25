# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The owner's own themes. A theme is a few checked values, never a piece of a style sheet."""

from __future__ import annotations

import json
import re
import secrets
import threading
import time
from typing import Any

from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.i18n import t

MIGRATIONS: tuple[Migration, ...] = (
    ("CREATE TABLE themes (id TEXT PRIMARY KEY, theme TEXT NOT NULL, created REAL NOT NULL) WITHOUT ROWID",),
)
FORMAT, VERSION = "veil-theme", 1
MAX_THEMES = 50
MAX_NAME = 40
MAX_ROUNDNESS = 200
COLOURS = ("accent", "surface", "raised", "text")
CHOICES = {"density": ("comfortable", "compact"), "contrast": ("normal", "high")}
_COLOUR = re.compile(r"#[0-9a-f]{6}")


def check_theme(value: Any) -> dict[str, Any]:
    """Return a clean theme, or raise a Problem. Anything unknown is refused, not ignored."""
    fields = {"name", "roundness", *COLOURS, *CHOICES}
    if not isinstance(value, dict) or set(value) != fields:
        raise Problem("This is not a theme that Veil can use.")
    name = value["name"]
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > MAX_NAME:
        raise Problem(t("Give the theme a name with up to {most} characters.", most=MAX_NAME))
    if not name.isprintable():
        raise Problem("The name of the theme contains characters that cannot be shown.")
    theme: dict[str, Any] = {"name": name.strip()}
    for key in COLOURS:
        colour = value[key]
        if not isinstance(colour, str) or not _COLOUR.fullmatch(colour.lower()):
            raise Problem("One of the colours of the theme is not valid.")
        theme[key] = colour.lower()
    roundness = value["roundness"]
    if type(roundness) is not int or not 0 <= roundness <= MAX_ROUNDNESS:
        raise Problem("The roundness of the theme is not valid.")
    theme["roundness"] = roundness
    for key, choices in CHOICES.items():
        if value[key] not in choices:
            raise Problem("One of the choices of the theme is not valid.")
        theme[key] = value[key]
    return theme


def read_file(value: Any) -> dict[str, Any]:
    """Return the theme of an exported file."""
    if not isinstance(value, dict) or value.get("format") != FORMAT:
        raise Problem("This file does not contain a theme of Veil.")
    if type(value.get("version")) is not int or value["version"] != VERSION:
        raise Problem("This theme was made by a newer version of Veil. Update Veil and try again.")
    if set(value) != {"format", "version", "theme"}:
        raise Problem("This is not a theme that Veil can use.")
    return check_theme(value["theme"])


class Themes:
    def __init__(self, database: Database) -> None:
        self._database = database
        self._lock = threading.Lock()

    def all(self) -> list[dict[str, Any]]:
        rows = self._database.read("SELECT id, theme FROM themes ORDER BY created, id")
        return [{"id": row["id"], "theme": json.loads(row["theme"])} for row in rows]

    def save(self, value: Any, theme_id: str = "") -> str:
        """Add a theme, or change the one with this id. Return its id."""
        theme = json.dumps(check_theme(value))
        with self._lock:
            if theme_id:
                if not self._database.write("UPDATE themes SET theme = ? WHERE id = ?", theme, theme_id):
                    raise Problem("This theme does not exist any more.", status=404)
                return theme_id
            if self._database.read("SELECT COUNT(*) AS n FROM themes")[0]["n"] >= MAX_THEMES:
                raise Problem(t("You can keep up to {most} themes. Delete one first.", most=MAX_THEMES))
            theme_id = secrets.token_hex(8)
            self._database.write("INSERT INTO themes VALUES (?, ?, ?)", theme_id, theme, time.time())
            return theme_id

    def remove(self, theme_id: str) -> None:
        self._database.write("DELETE FROM themes WHERE id = ?", theme_id)
