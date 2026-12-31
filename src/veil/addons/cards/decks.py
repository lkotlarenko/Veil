# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Decks. ``Language::Words`` is the deck "Words" inside of the deck "Language"."""

from __future__ import annotations

import json
import time
import unicodedata
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any

from veil.addons.cards.content import without_control
from veil.addons.cards.schedule import Options
from veil.addons.cards.schema import forget_unused
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import t

BETWEEN = "::"
MAX_DECKS = 5000
MAX_DEPTH = 10
MAX_PART = 100
MAX_DECK_TAGS = 200  # Of one deck, for searching.


@dataclass(frozen=True)
class Deck:
    id: int
    name: str
    options: str | None
    pinned: bool = False

    @property
    def parents(self) -> list[str]:
        parts = self.name.split(BETWEEN)
        return [BETWEEN.join(parts[:count]) for count in range(1, len(parts))]


def key_of(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


def clean_deck_name(name: str) -> str:
    """Return the name as it is stored. Raises Problem if nothing is left."""
    parts = [" ".join(without_control(part).split())[:MAX_PART].strip() for part in name.split(BETWEEN)]
    parts = [part for part in parts if part]
    if not parts:
        raise Problem("Give the deck a name.")
    if len(parts) > MAX_DEPTH:
        raise Problem(t("Decks can lie in each other up to {most} times.", most=MAX_DEPTH))
    return BETWEEN.join(parts)


class Decks:
    def __init__(self, database: Database, clock: Callable[[], float] = time.time) -> None:
        self._database = database
        self._clock = clock

    def all(self) -> list[Deck]:
        """Return all decks, each right behind the one it lies in."""
        rows = self._database.read("SELECT id, name, options, pinned FROM cards_decks")
        decks = [Deck(row["id"], row["name"], row["options"], bool(row["pinned"])) for row in rows]
        return sorted(decks, key=lambda deck: key_of(deck.name).split(BETWEEN))

    def get(self, deck_id: int) -> Deck:
        rows = self._database.read("SELECT id, name, options FROM cards_decks WHERE id = ?", deck_id)
        if not rows:
            raise Problem("This deck no longer exists.", status=404, code="gone")
        return Deck(rows[0]["id"], rows[0]["name"], rows[0]["options"])

    def ensure(self, name: str) -> int:
        """Return the deck with this name. Make it, and those around it, if they are missing."""
        parts = clean_deck_name(name).split(BETWEEN)
        found = 0
        with self._database.transaction():
            for count in range(1, len(parts) + 1):
                part = BETWEEN.join(parts[:count])
                rows = self._database.read("SELECT id, name FROM cards_decks WHERE key = ?", key_of(part))
                if rows:
                    found = rows[0]["id"]
                    parts[:count] = rows[0]["name"].split(BETWEEN)
                    continue
                if self._database.read("SELECT COUNT(*) AS n FROM cards_decks")[0]["n"] >= MAX_DECKS:
                    raise Problem(t("Veil keeps up to {most} decks.", most=MAX_DECKS))
                self._database.write(
                    "INSERT INTO cards_decks (name, key, created) VALUES (?, ?, ?)",
                    part, key_of(part), self._clock(),
                )  # fmt: skip
                found = self._database.read("SELECT last_insert_rowid() AS id")[0]["id"]
        return found

    def create(self, name: str) -> int:
        cleaned = clean_deck_name(name)
        with self._database.transaction():
            if self._database.read("SELECT 1 FROM cards_decks WHERE key = ?", key_of(cleaned)):
                raise Problem("There is a deck with this name already.")
            return self.ensure(cleaned)

    def family(self, deck_id: int) -> list[Deck]:
        """Return a deck and everything inside of it."""
        start = key_of(self.get(deck_id).name)
        return [
            deck
            for deck in self.all()
            if key_of(deck.name) == start or key_of(deck.name).startswith(start + BETWEEN)
        ]

    def rename(self, deck_id: int, name: str) -> None:
        """Rename or move a deck with everything in it."""
        new = clean_deck_name(name)
        with self._database.transaction():
            family = self.family(deck_id)
            old = family[0].name
            own = {deck.id for deck in family}
            if key_of(new).startswith(key_of(old) + BETWEEN):
                raise Problem("A deck cannot lie inside of itself.")
            names = {deck.id: clean_deck_name(new + deck.name[len(old) :]) for deck in family}
            taken = {key_of(deck.name) for deck in self.all() if deck.id not in own}
            if any(key_of(value) in taken for value in names.values()):
                raise Problem("There is a deck with this name already.")
            for number in names:  # First away from each other, because each name is unique.
                self._database.write("UPDATE cards_decks SET key = ? WHERE id = ?", f"\0{number}", number)
            for number, value in names.items():
                self._database.write(
                    "UPDATE cards_decks SET name = ?, key = ? WHERE id = ?", value, key_of(value), number
                )
            if BETWEEN in new:
                self.ensure(new.rpartition(BETWEEN)[0])

    def delete(self, deck_id: int) -> int:
        """Delete a deck with all decks and cards in it. Return how many cards that were."""
        with self._database.transaction():
            count = 0
            for deck in reversed(self.family(deck_id)):
                notes = "SELECT DISTINCT note FROM cards_cards WHERE deck = ?"
                self._database.write(f"CREATE TEMP TABLE leaving AS {notes}", deck.id)
                count += self._database.write("DELETE FROM cards_cards WHERE deck = ?", deck.id)
                self._database.write(
                    "DELETE FROM cards_notes WHERE id IN (SELECT note FROM leaving)"
                    " AND NOT EXISTS (SELECT 1 FROM cards_cards WHERE note = cards_notes.id)"
                )
                self._database.write("DROP TABLE leaving")
                self._database.write("DELETE FROM cards_decks WHERE id = ?", deck.id)
            forget_unused(self._database)
        return count

    def pin(self, deck_id: int, pinned: bool) -> None:
        self.get(deck_id)
        self._database.write("UPDATE cards_decks SET pinned = ? WHERE id = ?", int(pinned), deck_id)

    def tags(self) -> dict[int, list[str]]:
        """The tags in each deck, for whoever searches among many decks."""
        found: dict[int, set[str]] = {}
        for row in self._database.read(
            "SELECT DISTINCT c.deck, n.tags FROM cards_cards c JOIN cards_notes n ON n.id = c.note WHERE n.tags != ''"
        ):
            own = found.setdefault(row["deck"], set())
            if len(own) < MAX_DECK_TAGS:
                own.update(row["tags"].split())
        return {deck: sorted(tags, key=str.casefold)[:MAX_DECK_TAGS] for deck, tags in found.items()}

    # --- Options ---

    def options(self, decks: list[Deck] | None = None) -> Callable[[Deck], Options]:
        """Return a function that finds the options of a deck, perhaps those of a deck around it."""
        own = {
            key_of(deck.name): Options.read(json.loads(deck.options))
            for deck in decks or self.all()
            if deck.options
        }

        def find(deck: Deck) -> Options:
            for name in (deck.name, *reversed(deck.parents)):
                if found := own.get(key_of(name)):
                    return found
            return Options()

        return find

    def options_of(self, deck_id: int) -> dict[str, Any]:
        deck = self.get(deck_id)
        return {"own": deck.options is not None, "options": asdict(self.options()(deck))}

    def set_options(self, deck_id: int, data: object) -> None:
        """Give a deck its own options, or let it use those around it again."""
        text = None if data is None else json.dumps(asdict(Options.read(data)))
        self.get(deck_id)
        self._database.write("UPDATE cards_decks SET options = ? WHERE id = ?", text, deck_id)
