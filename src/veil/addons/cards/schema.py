# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tables of Cards, and the four kinds of notes that Veil brings.

A note is what a person writes. A model says which fields a note has and which cards come from it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from veil.core.database import Database, Migration
from veil.core.i18n import N

NORMAL, CLOZE = "normal", "cloze"
MAX_FIELDS = 100  # Of one note.
TIMEOUT = 1800.0  # Seconds to read or write a package.
SPLIT = "<hr>"
BUILT_IN: tuple[tuple[int, str, str, tuple[str, ...], tuple[tuple[str, str, str], ...]], ...] = (
    (1, "Basic", NORMAL, ("Front", "Back"),
     (("Card 1", "{{Front}}", f"{{{{FrontSide}}}}{SPLIT}{{{{Back}}}}"),)),
    (2, "Basic and reversed", NORMAL, ("Front", "Back"),
     (("Card 1", "{{Front}}", f"{{{{FrontSide}}}}{SPLIT}{{{{Back}}}}"),
      ("Card 2", "{{Back}}", f"{{{{FrontSide}}}}{SPLIT}{{{{Front}}}}"))),
    (3, "Fill in the gaps", CLOZE, ("Text", "More"),
     (("Gap", "{{cloze:Text}}", "{{cloze:Text}}<br>{{More}}"),)),
    (4, "Type the answer", NORMAL, ("Front", "Back"),
     (("Card 1", "{{Front}}{{type:Back}}", f"{{{{Front}}}}{SPLIT}{{{{type:Back}}}}"),)),
)  # fmt: skip
OWN_MODELS = len(BUILT_IN)
# What people read of them. The names above are also part of the templates, so they stay in the database as they are.
_SAID: dict[str, str] = {text: text for text in (N("Basic"), N("Basic and reversed"), N("Fill in the gaps"), N("Type the answer"),
                                 N("Front"), N("Text"), N("More"))}  # fmt: skip
_SAID["Back"] = N(
    "Back"
)  # "Back" alone is also the button that leaves a page, which other languages say in another way.


def _quoted(value: object) -> str:
    text = value if isinstance(value, str) else json.dumps(value)
    return "'" + text.replace("'", "''") + "'"


# Released steps never change. That is why the models above are written into the first one as they were.
# AUTOINCREMENT: no deck or card ever gets the number of a deleted one, because old answers name it.
MIGRATIONS: tuple[Migration, ...] = (
    (
        "CREATE TABLE cards_decks (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, key TEXT NOT NULL UNIQUE,"
        " options TEXT, created REAL NOT NULL)",
        "CREATE TABLE cards_models (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, kind TEXT NOT NULL,"
        " fields TEXT NOT NULL, templates TEXT NOT NULL, mark TEXT NOT NULL UNIQUE)",
        "CREATE TABLE cards_notes (id INTEGER PRIMARY KEY AUTOINCREMENT, guid TEXT NOT NULL UNIQUE,"
        " model INTEGER NOT NULL REFERENCES cards_models (id), fields TEXT NOT NULL, html INTEGER NOT NULL,"
        " tags TEXT NOT NULL, title TEXT NOT NULL, search TEXT NOT NULL, created REAL NOT NULL,"
        " changed REAL NOT NULL)",
        "CREATE TABLE cards_cards (id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " note INTEGER NOT NULL REFERENCES cards_notes (id) ON DELETE CASCADE,"
        " deck INTEGER NOT NULL REFERENCES cards_decks (id), number INTEGER NOT NULL,"
        " position INTEGER NOT NULL, flag INTEGER NOT NULL DEFAULT 0, revision INTEGER NOT NULL DEFAULT 0,"
        " state INTEGER NOT NULL DEFAULT 0, due REAL NOT NULL DEFAULT 0, step INTEGER NOT NULL DEFAULT 0,"
        " days INTEGER NOT NULL DEFAULT 0, stability REAL, difficulty REAL, last REAL,"
        " reps INTEGER NOT NULL DEFAULT 0, lapses INTEGER NOT NULL DEFAULT 0,"
        " suspended INTEGER NOT NULL DEFAULT 0, buried REAL NOT NULL DEFAULT 0, UNIQUE (note, number))",
        "CREATE INDEX cards_by_deck ON cards_cards (deck, suspended, state, due, buried)",
        "CREATE INDEX cards_by_position ON cards_cards (deck, state, position)",
        "CREATE TABLE cards_reviews (id INTEGER PRIMARY KEY AUTOINCREMENT, card INTEGER NOT NULL,"
        " deck INTEGER NOT NULL, at REAL NOT NULL, day INTEGER NOT NULL, rating INTEGER NOT NULL,"
        " state INTEGER NOT NULL, days INTEGER NOT NULL, next INTEGER NOT NULL, took INTEGER NOT NULL,"
        " undo TEXT)",
        "CREATE INDEX cards_reviews_by_day ON cards_reviews (day, deck, state, rating)",
        "CREATE INDEX cards_reviews_by_card ON cards_reviews (card)",
        "CREATE TABLE cards_media (id TEXT PRIMARY KEY, name TEXT NOT NULL, key TEXT NOT NULL UNIQUE,"
        " type TEXT NOT NULL, size INTEGER NOT NULL, sha TEXT NOT NULL, created REAL NOT NULL) WITHOUT ROWID",
        "CREATE INDEX cards_media_by_sha ON cards_media (sha)",
        # Which notes use a file. A model that uses one has its negative id here.
        "CREATE TABLE cards_uses (note INTEGER NOT NULL, media TEXT NOT NULL,"
        " PRIMARY KEY (note, media)) WITHOUT ROWID",
        "CREATE INDEX cards_uses_by_media ON cards_uses (media)",
        *(
            f"INSERT INTO cards_models VALUES ({number}, {_quoted(name)}, {_quoted(kind)}, {_quoted(fields)},"  # noqa: S608
            f" {_quoted(templates)}, {_quoted(f'veil-{number}')})"
            for number, name, kind, fields, templates in BUILT_IN
        ),
    ),
    (  # Cards from other addons: the text as they gave it, and the deck where it was put.
        "CREATE TABLE cards_received (note INTEGER PRIMARY KEY REFERENCES cards_notes (id) ON DELETE CASCADE,"
        " text TEXT NOT NULL, home INTEGER NOT NULL)",
    ),
    ("ALTER TABLE cards_decks ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0",),
)


@dataclass(frozen=True)
class Model:
    id: int
    name: str
    kind: str
    fields: tuple[str, ...]
    templates: tuple[tuple[str, str, str], ...]  # Name, front and back.

    @classmethod
    def from_row(cls, row: Any) -> Model:
        templates = tuple((name, front, back) for name, front, back in json.loads(row["templates"]))
        return cls(row["id"], row["name"], row["kind"], tuple(json.loads(row["fields"])), templates)

    @property
    def own(self) -> bool:
        return self.id <= OWN_MODELS

    def public(self) -> dict[str, Any]:
        name, fields = self.name, list(self.fields)
        if self.own:
            name, fields = _SAID.get(name, name), [_SAID.get(field, field) for field in fields]
        return {
            "id": self.id, "name": name, "gaps": self.kind == CLOZE, "fields": fields,
            "own": self.own,
        }  # fmt: skip


def forget_unused(database: Database) -> None:
    """After notes were deleted: forget which files they used, and imported kinds that no note has any more."""
    database.write(
        "DELETE FROM cards_models WHERE id > ? AND id NOT IN (SELECT model FROM cards_notes)", OWN_MODELS
    )
    database.write(
        "DELETE FROM cards_uses WHERE (note > 0 AND note NOT IN (SELECT id FROM cards_notes))"
        " OR (note < 0 AND -note NOT IN (SELECT id FROM cards_models))"
    )
