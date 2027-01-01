# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The characters of one person, who this person is in their stories, and what a model is told about both."""

from __future__ import annotations

import json
import re
import secrets
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict
from pathlib import Path
from typing import Any

from veil.addons.chat.charcards import MAX_LONG, MAX_NAME, Card, checked, clean
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.letters import visible
from veil.core.tts import FASTEST, SLOWEST
from veil.security.files import private_folder

MAX_CHARACTERS, MAX_PERSONAS = 2000, 50
MAX_MODEL = 300
MAX_VOICE = 200
MAX_MESSAGE = 400_000  # A text with its placeholders filled in never becomes longer.
_LISTS = ("greetings", "tags", "extra")
_PLACE = re.compile(r"\{\{\s*(char|user|original)\s*\}\}|<(BOT|USER)>", re.IGNORECASE)
# What a model is told if the character brings no words of its own.
USUAL = N(
    "This is a story that you write together with {{user}}. You are {{char}}. Stay in this role, and speak and act as {{char}} would. "
    "Describe what {{char}} does and feels, and leave it to {{user}} to decide what {{user}} says and does."
)


def filled(text: str, char: str, user: str, original: str = "") -> str:
    """Put the names into a text. What they contain is never filled in again."""
    names = {"char": char, "bot": char, "user": user, "original": original}
    return _PLACE.sub(lambda match: names[(match[1] or match[2]).lower()], text)[:MAX_MESSAGE]


class Characters:
    """All methods may be called by any thread."""

    def __init__(self, database: Database, folder: Path, own_name: Callable[[], str]) -> None:
        """``own_name`` is how this person is called in Veil."""
        self._database = database
        self._folder = private_folder(folder)
        self._own_name = own_name
        self.tidy()

    # --- Characters ---

    def _row(self, character: object) -> Any:
        rows = self._database.read("SELECT * FROM chat_characters WHERE id = ?", character) if type(character) is int and 0 < character < 2**53 else []  # fmt: skip
        if not rows:
            raise Problem("This character is not there any more.", status=404, code="no_character")
        return rows[0]

    @staticmethod
    def brief(row: Any) -> dict[str, Any]:
        return {"id": row["id"], "name": row["name"], "tagline": row["tagline"], "tags": json.loads(row["tags"]), "pinned": bool(row["pinned"]),
                "voice": row["voice"], "voice_speed": row["voice_speed"],
                "picture": f"/api/addons/chat/portrait/{row['picture']}" if row["picture"] else ""}  # fmt: skip

    def all(self) -> list[dict[str, Any]]:
        rows = self._database.read(
            "SELECT id, name, tagline, tags, pinned, picture, voice, voice_speed, (SELECT COUNT(*) FROM chats WHERE character = chat_characters.id) AS chats"
            " FROM chat_characters ORDER BY pinned DESC, name COLLATE NOCASE, id"
        )
        return [{**self.brief(row), "chats": row["chats"]} for row in rows]

    def picture_of(self, character: object) -> Path | None:
        name = self._row(character)["picture"]
        return self.portrait(name) if name else None

    def mark(self, character: object) -> str:
        """It stays the same for as long as this is the same character."""
        return str(self._row(character)["created"])

    def get(self, character: object) -> dict[str, Any]:
        row = self._row(character)
        found = {
            name: row[name]
            for name in ("personality", "scenario", "examples", "notes", "prompt", "reminder", "model")
        }
        return {**self.brief(row), **found, "greetings": json.loads(row["greetings"]), "temperature": row["temperature"]}  # fmt: skip

    def card(self, character: object) -> Card:
        row = self._row(character)
        names = Card.__dataclass_fields__
        return Card(**{name: json.loads(row[name]) if name in _LISTS else row[name] for name in names})

    def save(self, given: Mapping[str, Any], picture: bytes | None = None) -> int:
        """Keep a character. Without an ``id``, it is a new one. ``picture`` is a plain JPG, empty to remove the old one."""
        old = self._row(given["id"]) if given.get("id") else None
        card = checked({**given, "extra": json.loads(old["extra"]) if old else given.get("extra")})
        model, temperature = given.get("model") or "", given.get("temperature")
        if not isinstance(model, str) or len(model) > MAX_MODEL:
            raise Problem("Veil could not read this choice.")
        if temperature is not None and (isinstance(temperature, bool) or not isinstance(temperature, int | float) or not 0 <= temperature <= 2):  # fmt: skip
            raise Problem(t("Choose a number between {least} and {most}.", least="0", most="2"))
        values = {
            name: json.dumps(value) if name in _LISTS else value for name, value in asdict(card).items()
        }
        voice, speed = given.get("voice") or "", given.get("voice_speed") or 0
        if not isinstance(voice, str) or len(voice) > MAX_VOICE or not voice.isprintable() or type(speed) is not int or (speed and not SLOWEST <= speed <= FASTEST):  # fmt: skip
            raise Problem("Veil could not read this choice.")
        values |= {
            "model": model,
            "temperature": temperature,
            "voice": voice,
            "voice_speed": speed,
            "changed": time.time(),
        }
        new = self._write_picture(picture) if picture else ""
        if picture is not None:
            values["picture"] = new
        with self._database.transaction():
            if old:
                sets = ", ".join(f"{name} = ?" for name in values)
                sql = f"UPDATE chat_characters SET {sets} WHERE id = ?"  # noqa: S608 - names from above
                self._database.write(sql, *values.values(), old["id"])
                number = int(old["id"])
            else:
                if self._database.read("SELECT COUNT(*) AS n FROM chat_characters")[0]["n"] >= MAX_CHARACTERS:
                    raise Problem("There are very many characters. Delete some first.")
                marks = ", ".join("?" * (len(values) + 1))
                sql = f"INSERT INTO chat_characters ({', '.join(values)}, created) VALUES ({marks}) RETURNING id"  # noqa: S608 - names from above
                number = int(self._database.read(sql, *values.values(), values["changed"])[0]["id"])
        if old and picture is not None:
            self._drop_picture(old["picture"])
        return number

    def copy(self, character: object) -> int:
        row, whole = self._row(character), self.get(character)
        name = t("{name} (copy)", name=row["name"])[:MAX_NAME]
        picture = self.portrait(row["picture"]).read_bytes() if row["picture"] else None
        return self.save({**whole, "id": None, "name": name, "extra": json.loads(row["extra"])}, picture)

    def pin(self, character: object, pinned: bool) -> None:
        self._database.write(
            "UPDATE chat_characters SET pinned = ? WHERE id = ?", int(pinned), self._row(character)["id"]
        )

    def remove(self, character: object) -> None:
        """The chats with it stay, and go on with an ordinary model."""
        row = self._row(character)
        self._database.write("DELETE FROM chat_characters WHERE id = ?", row["id"])
        self._drop_picture(row["picture"])

    # --- Pictures ---

    def portrait(self, picture: str) -> Path:
        path = self._folder / f"{picture}.jpg"
        known = self._database.read("SELECT 1 FROM chat_characters WHERE picture = ? LIMIT 1", picture)
        if not picture or not known or not path.is_file():
            raise Problem("This picture is not there any more.", status=404)
        return path

    def _write_picture(self, data: bytes) -> str:
        name = secrets.token_hex(16)
        path = self._folder / f"{name}.jpg"
        path.touch(0o600)
        path.write_bytes(data)
        return name

    def _drop_picture(self, name: str) -> None:
        if name and not self._database.read("SELECT 1 FROM chat_characters WHERE picture = ?", name):
            (self._folder / f"{name}.jpg").unlink(missing_ok=True)

    def tidy(self) -> None:
        """Delete pictures that no character has any more."""
        known = {row["picture"] for row in self._database.read("SELECT picture FROM chat_characters")}
        for path in self._folder.glob("*.jpg"):
            if path.stem not in known:
                path.unlink(missing_ok=True)

    # --- Who somebody is in their stories ---

    def personas(self) -> list[dict[str, Any]]:
        """Id 0 is the person as Veil knows them, unless somebody made one of these the usual one."""
        rows = self._database.read("SELECT * FROM chat_personas ORDER BY name COLLATE NOCASE, id")
        usual = not any(row["chosen"] for row in rows)
        return [{"id": 0, "name": self._own_name() or t("You"), "about": "", "chosen": usual}] + [
            {"id": row["id"], "name": row["name"], "about": row["about"], "chosen": bool(row["chosen"])} for row in rows
        ]  # fmt: skip

    def save_persona(self, given: Mapping[str, Any]) -> None:
        name = visible(given.get("name") if isinstance(given.get("name"), str) else "", MAX_NAME)
        if not name:
            raise Problem("Give it a name.")
        about, number = clean(given.get("about"), MAX_LONG), given.get("id")
        if number:
            if type(number) is not int or not self._database.write("UPDATE chat_personas SET name = ?, about = ? WHERE id = ?", name, about, number):  # fmt: skip
                raise Problem("This is not there any more.", status=404)
        elif len(self.personas()) > MAX_PERSONAS:
            raise Problem("There are very many of them. Delete some first.")
        else:
            self._database.write("INSERT INTO chat_personas (name, about) VALUES (?, ?)", name, about)

    def choose_persona(self, number: object) -> None:
        if type(number) is not int or not any(one["id"] == number for one in self.personas()):
            raise Problem("This is not there any more.", status=404)
        self._database.write("UPDATE chat_personas SET chosen = (id = ?)", number)

    def remove_persona(self, number: object) -> None:
        self._database.write("DELETE FROM chat_personas WHERE id = ?", number if type(number) is int else 0)

    def _persona(self) -> dict[str, Any]:
        return next(one for one in self.personas() if one["chosen"])

    # --- What belongs to a chat ---

    def shown(self, character: int | None) -> dict[str, Any] | None:
        """What a chat shows about its character. Nothing if there is none any more."""
        if character is None:
            return None
        return self.brief(self._row(character))

    def begins(self, character: object) -> tuple[dict[str, Any], list[str]]:
        """A character, and all ways in which it can open a chat, with the names filled in."""
        found = self.get(character)
        user = self._persona()["name"]
        return found, [filled(text, found["name"], user) for text in found["greetings"]]

    def rules(self, character: int, own: str) -> str:
        """Everything that a model is told before the first word. ``own`` are the instructions of this chat."""
        card, persona = self.card(character), self._persona()
        nickname = card.extra.get("nickname")
        char = visible(nickname, MAX_NAME) if isinstance(nickname, str) and nickname.strip() else card.name
        parts = [
            card.personality and f"About {{{{char}}}}:\n{card.personality}",
            card.scenario and f"Where the story begins:\n{card.scenario}",
            card.examples and f"Examples of how {{{{char}}}} talks. They are no part of this chat:\n{card.examples}",
            persona["about"] and f"About {{{{user}}}}:\n{persona['about']}",
            own, card.reminder,
        ]  # fmt: skip
        usual = filled(t(USUAL), char, persona["name"])
        first = filled(card.prompt, char, persona["name"], usual) if card.prompt else usual
        return "\n\n".join([first, *(filled(part, char, persona["name"]) for part in parts if part)])
