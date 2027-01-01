# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What to save of a video, and in which format. People can keep such choices under a name."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Any

from veil.addons.downloader.fetch import LANGUAGE
from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.i18n import N, t

SOUNDS = ("m4a", "mp3", "opus")
CONTAINERS = ("", "mp4", "mkv")  # Without a choice, the one that fits what the website sends.
MAX_WORDS = 10  # Languages of subtitles for one video.
MAX_PRESETS = 30
MAX_NAME = 40
MAX_SAVED = 1000  # As many as the history has.
MIGRATIONS: tuple[Migration, ...] = (
    (
        "CREATE TABLE downloader_presets (id INTEGER PRIMARY KEY, name TEXT NOT NULL, choice TEXT NOT NULL)",
        # The files that were saved last, so that other tools can go on with them.
        "CREATE TABLE downloader_saved (id INTEGER PRIMARY KEY, root TEXT NOT NULL, name TEXT NOT NULL, kind TEXT NOT NULL,"
        " size INTEGER NOT NULL, saved REAL NOT NULL)",
    ),
    (
        "CREATE TABLE downloader_history (id INTEGER PRIMARY KEY AUTOINCREMENT, moment REAL NOT NULL, url TEXT NOT NULL,"
        " title TEXT NOT NULL, name TEXT NOT NULL, size INTEGER NOT NULL, sound INTEGER NOT NULL, state TEXT NOT NULL,"
        " note TEXT NOT NULL, place TEXT NOT NULL, saved INTEGER, work TEXT NOT NULL)",
    ),
)
WRONG = N("Choose what to save.")


@dataclass(frozen=True)
class Choice:
    sound: str = ""  # One of SOUNDS, or nothing for the whole video.
    height: int = 0  # 0 is the best one.
    container: str = ""
    words: tuple[str, ...] = ()
    chapters: bool = False
    cover: bool = False  # The picture, and the names of the song, the artist and the album.

    @classmethod
    def read(cls, data: Mapping[str, Any]) -> Choice:
        """Check what a page sent."""
        sound, container, height = (
            data.get("sound") or "",
            data.get("container") or "",
            data.get("height") or 0,
        )
        words = data.get("words") or []
        good = (
            (not sound or sound in SOUNDS) and container in CONTAINERS
            and isinstance(height, int) and 0 <= height <= 10_000
            and isinstance(words, list) and len(words) <= MAX_WORDS
            and all(isinstance(word, str) and LANGUAGE.fullmatch(word) for word in words)
        )  # fmt: skip
        if not good:
            raise Problem(WRONG)
        return cls(
            sound, 0 if sound else height, "" if sound else container, () if sound else tuple(dict.fromkeys(words)),
            data.get("chapters") is True, data.get("cover") is True,
        )  # fmt: skip

    def public(self) -> dict[str, Any]:
        return {**asdict(self), "words": list(self.words)}


class Presets:
    def __init__(self, database: Database) -> None:
        self._database = database

    def all(self) -> list[dict[str, Any]]:
        found = []
        for row in self._database.read("SELECT id, name, choice FROM downloader_presets"):
            try:
                found.append(
                    {"id": row["id"], "name": row["name"], **Choice.read(json.loads(row["choice"])).public()}
                )
            except (Problem, ValueError, AttributeError):
                continue  # Of a later version.
        return sorted(found, key=lambda preset: str(preset["name"]).casefold())

    def save(self, name: str, choice: Choice) -> None:
        """Remember a choice. One with the same name is replaced."""
        name = " ".join("".join(letter if letter.isprintable() else " " for letter in name).split())
        if not name:
            raise Problem("Give it a name.")
        if len(name) > MAX_NAME:
            raise Problem(t("The name can have up to {most} characters.", most=MAX_NAME))
        data = json.dumps(choice.public())
        with self._database.transaction():
            rows = self._database.read("SELECT id, name FROM downloader_presets")
            same = [row["id"] for row in rows if str(row["name"]).casefold() == name.casefold()]
            if same:
                self._database.write(
                    "UPDATE downloader_presets SET name = ?, choice = ? WHERE id = ?", name, data, same[0]
                )
            elif len(rows) >= MAX_PRESETS:
                raise Problem(t("You can keep up to {most} choices. Delete one first.", most=MAX_PRESETS))
            else:
                self._database.write(
                    "INSERT INTO downloader_presets (name, choice) VALUES (?, ?)", name, data
                )

    def remove(self, preset: int) -> None:
        self._database.write("DELETE FROM downloader_presets WHERE id = ?", preset)
