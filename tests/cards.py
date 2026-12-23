# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A small Cards with a clock that tests can move, and real packages of cards."""

from __future__ import annotations

import io
import json
import sqlite3
import struct
import wave
import zipfile
import zlib
from datetime import datetime
from pathlib import Path
from typing import Any

from veil.addons.cards.addon import CardsAddon
from veil.addons.cards.schedule import DAY
from veil.app import Application

API = "/api/addons/cards"
NOON = datetime(2026, 3, 10, 12).timestamp()


class Clock:
    def __init__(self, now: float = NOON) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def tomorrow(self, days: int = 1) -> None:
        self.now += days * DAY


def cards_of(app: Application, clock: Clock | None = None) -> CardsAddon:
    """Return the addon of an app. With ``clock``, a second one for the same database."""
    addon = app.addons.addons["cards"]
    assert isinstance(addon, CardsAddon)
    return CardsAddon(addon.context, clock) if clock else addon


def png(color: bytes = b"\xff\0\0") -> bytes:
    def chunk(name: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))

    head = struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0)
    rows = zlib.compress((b"\0" + color * 2) * 2)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", rows) + chunk(b"IEND", b"")


def wav(frames: int = 800) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(1)
        file.setframerate(8000)
        file.writeframes(b"\x80" * frames)
    return out.getvalue()


BASIC = {
    "id": 11, "name": "Basic", "type": 0,
    "flds": [{"name": "Front", "ord": 0}, {"name": "Back", "ord": 1}],
    "tmpls": [{"name": "Card 1", "ord": 0, "qfmt": "{{Front}}",
               "afmt": "{{FrontSide}}\n\n<hr id=answer>\n\n{{Back}}"}],
}  # fmt: skip
OWN = {
    "id": 12, "name": "Words with sound", "type": 0,
    "flds": [{"name": "Word", "ord": 0}, {"name": "Meaning", "ord": 1}, {"name": "Example", "ord": 2}],
    "tmpls": [{"name": "Recall", "ord": 0, "qfmt": "<div class=big onclick='x()'>{{Meaning}}</div><script>x()</script>",
               "afmt": "{{FrontSide}}<hr>{{Word}}{{#Example}}<i>{{Example}}</i>{{/Example}}"}],
}  # fmt: skip


def write_collection(
    path: Path,
    notes: list[dict[str, Any]],
    *,
    extra: tuple[str, ...] = (),
    models: Any = None,
    decks: Any = None,
) -> None:
    """Write the database of an older package. A note has fields, and perhaps guid, model, mod, tags and cards."""
    base = sqlite3.connect(path)
    base.executescript(
        "CREATE TABLE col (id integer PRIMARY KEY, crt integer, mod integer, scm integer, ver integer, dty integer,"
        " usn integer, ls integer, conf text, models text, decks text, dconf text, tags text);"
        "CREATE TABLE notes (id integer PRIMARY KEY, guid, mid, mod, usn, tags, flds, sfld, csum, flags, data);"
        "CREATE TABLE cards (id integer PRIMARY KEY, nid, did, ord, mod, usn, type, queue, due, ivl, factor, reps,"
        " lapses, left, odue, odid, flags, data);"
        "CREATE TABLE revlog (id integer PRIMARY KEY, cid, usn, ease, ivl, lastIvl, factor, time, type);"
    )
    base.execute(
        "INSERT INTO col VALUES (1, ?, 0, 0, 11, 0, 0, 0, '{}', ?, ?, '{}', '{}')",
        (
            int(NOON) - 100 * 86400,
            models if isinstance(models, str) else json.dumps(models or {"11": BASIC, "12": OWN}),
            decks if isinstance(decks, str)
            else json.dumps(decks or {"1": {"id": 1, "name": "Default"}, "5": {"id": 5, "name": "Language::Words"}}),
        ),
    )  # fmt: skip
    for number, note in enumerate(notes, start=1):
        base.execute(
            "INSERT INTO notes VALUES (?, ?, ?, ?, -1, ?, ?, '', 0, 0, '')",
            (number, note.get("guid", f"guid{number}"), note.get("model", 11), note.get("mod", 1000),
             note.get("tags", ""), "\x1f".join(note["fields"])),
        )  # fmt: skip
        for place, card in enumerate(note.get("cards", [{}])):
            card_id = number * 10 + place
            values = {"did": 5, "ord": place, "type": 0, "queue": 0, "due": number, "ivl": 0, "factor": 0, "reps": 0,
                      "lapses": 0, "odue": 0, "odid": 0, "flags": 0, "data": "", **card}  # fmt: skip
            base.execute(
                "INSERT INTO cards VALUES (?, ?, :did, :ord, 0, -1, :type, :queue, :due, :ivl, :factor, :reps,"
                " :lapses, 0, :odue, :odid, :flags, :data)".replace("?, ?", ":id, :nid"),
                {**values, "id": card_id, "nid": number},
            )
            for answer in card.get("log", []):
                base.execute(
                    "INSERT INTO revlog VALUES (?, ?, -1, ?, ?, ?, 2500, ?, ?)",
                    (answer[0], card_id, *answer[1:]),
                )
    for statement in extra:
        base.execute(statement)
    base.commit()
    base.close()


def write_package(
    path: Path, notes: list[dict[str, Any]], media: dict[str, bytes] | None = None, **options: Any
) -> Path:
    """Write a whole package as older versions of Anki do."""
    database = path.with_suffix(".db")
    write_collection(database, notes, **options)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(database, "collection.anki2")
        listed = {}
        for number, (name, data) in enumerate((media or {}).items()):
            archive.writestr(str(number), data)
            listed[str(number)] = name
        archive.writestr("media", json.dumps(listed))
    database.unlink()
    return path
