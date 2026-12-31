# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Looks that come with Veil, and those that the user saved."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from veil.addons.editor.recipe import VERSION, clean, look_of
from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.inputs import UPLOADS

BUILT_IN: tuple[tuple[str, str, dict[str, int]], ...] = (
    ("original", N("Original"), {}),
    ("natural", N("Natural"), {"exposure": 6, "contrast": 8, "highlights": -18, "shadows": 18, "vibrance": 14}),
    ("vivid", N("Vivid"), {"exposure": 5, "contrast": 24, "highlights": -10, "shadows": 12, "vibrance": 42, "sharpen": 15}),
    ("warm", N("Warm"), {"exposure": 5, "contrast": 8, "highlights": -10, "warmth": 38, "vibrance": 14}),
    ("cool", N("Cool"), {"exposure": 4, "contrast": 10, "warmth": -34, "vibrance": 8}),
    ("mono", "B&W", {"contrast": 22, "highlights": -10, "shadows": 10, "saturation": -100}),
    ("matte", N("Soft Matte"), {"contrast": -10, "highlights": -20, "shadows": 15, "fade": 45, "saturation": -14}),
)  # fmt: skip
MAX_PRESETS = 100
MAX_NAME = 40
MIGRATIONS: tuple[Migration, ...] = (
    (
        "CREATE TABLE editor_presets (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,"
        " version INTEGER NOT NULL, recipe TEXT NOT NULL)",
    ),
)


def clean_name(value: str) -> str:
    name = " ".join("".join(char if char.isprintable() else " " for char in value).split())
    if not name:
        raise Problem("Give the preset a name.")
    if len(name) > MAX_NAME:
        raise Problem(t("The name can have up to {most} characters.", most=MAX_NAME))
    if name.casefold() in {title.casefold() for _id, title, _recipe in BUILT_IN}:
        raise Problem(t("“{name}” comes with Veil. Choose another name.", name=name))
    return name


class Presets:
    def __init__(self, database: Database) -> None:
        self._database = database

    def all(self) -> list[dict[str, Any]]:
        """Return the built-in presets and then the user's own, by name."""
        found: list[dict[str, Any]] = [
            {"id": preset, "name": name, "recipe": dict(recipe), "own": False}
            for preset, name, recipe in BUILT_IN
        ]
        rows = self._database.read("SELECT id, name, version, recipe FROM editor_presets")
        for row in sorted(rows, key=lambda row: str(row["name"]).casefold()):
            try:
                recipe = clean({**json.loads(row["recipe"]), "version": row["version"]})
            except (Problem, ValueError, TypeError):
                recipe = {}  # It can still be deleted.
            found.append({"id": str(row["id"]), "name": row["name"], "recipe": recipe, "own": True})
        return found

    def create(self, name: str, data: object) -> None:
        """Save the part of a recipe that other pictures can use, too."""
        name, recipe = clean_name(name), look_of(clean(data))
        if not recipe:
            raise Problem("There is nothing to save yet. Change the light or the colours first.")
        mark = recipe.get("mark")
        if mark and mark["kind"] == "picture" and mark["ref"].startswith(f"{UPLOADS}:"):
            raise Problem(
                "The watermark is an uploaded picture, which Veil only keeps for a day. Put it into your Gallery"
                " and choose it there to use it in a preset."
            )
        with self._database.transaction():
            count = self._database.read("SELECT COUNT(*) AS n FROM editor_presets")[0]["n"]
            if count >= MAX_PRESETS:
                raise Problem(t("You can have up to {most} presets. Delete one first.", most=MAX_PRESETS))
            self._refuse_twice(name)
            self._database.write(
                "INSERT INTO editor_presets (name, version, recipe) VALUES (?, ?, ?)",
                name,
                VERSION,
                json.dumps(recipe),
            )

    def rename(self, preset: str, name: str) -> None:
        name = clean_name(name)
        with self._database.transaction():
            self._refuse_twice(name, preset)
            if not self._database.write(
                "UPDATE editor_presets SET name = ? WHERE id = ?", name, self._id(preset)
            ):
                raise Problem("This preset is no longer available.", status=404)

    def remove(self, preset: str) -> None:
        self._database.write("DELETE FROM editor_presets WHERE id = ?", self._id(preset))

    @staticmethod
    def _id(preset: str) -> int:
        if not preset.isascii() or not preset.isdigit() or len(preset) > 15:
            raise Problem("This preset is no longer available.", status=404)
        return int(preset)

    def _refuse_twice(self, name: str, except_id: str = "") -> None:
        rows: list[sqlite3.Row] = self._database.read("SELECT id, name FROM editor_presets")
        if any(
            str(row["name"]).casefold() == name.casefold() and str(row["id"]) != except_id for row in rows
        ):
            raise Problem(t("There is already a preset called “{name}”.", name=name))
