# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Notes: what a person writes, and which cards come from it."""

from __future__ import annotations

import json
import re
import secrets
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from veil.addons.cards import markdown
from veil.addons.cards.content import Node, build, media_names, plain, without_control
from veil.addons.cards.decks import Decks
from veil.addons.cards.media import MediaStore
from veil.addons.cards.schema import CLOZE, Model, forget_unused
from veil.addons.cards.template import Sides, Template, fields_in, gap_numbers, without_gaps
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import many, number_text, t

MAX_FIELD = 65_536  # Characters
MAX_NOTES = 500_000
MAX_TAGS = 50
MAX_TAG = 100
TITLE = 200
SEARCHED = 5000
LEECH = "leech"
_GUID_SIGNS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def clean_tags(value: object) -> str:
    """Return tags as the database keeps them: with a space around each."""
    if isinstance(value, str):
        value = value.split()
    if not isinstance(value, Iterable):
        raise Problem("Veil could not read the tags.")
    tags: dict[str, str] = {}
    for item in value:
        tag = re.sub(r"[\s\"]+", "_", without_control(str(item)).strip())[:MAX_TAG]
        if tag:
            tags.setdefault(tag.casefold(), tag)
    if len(tags) > MAX_TAGS:
        raise Problem(t("A note can have up to {most} tags.", most=MAX_TAGS))
    return f" {' '.join(sorted(tags.values(), key=str.casefold))} " if tags else ""


@dataclass(frozen=True)
class Written:
    """A checked note, ready for the database."""

    fields: tuple[str, ...]
    html: bool
    tags: str
    title: str
    search: str
    cards: tuple[int, ...]  # Numbers of the cards it makes.
    media: frozenset[str]


def to_html(text: str, html: bool) -> str:
    return text if html else markdown.to_html(text)


def card_numbers(model: Model, fields: dict[str, str]) -> tuple[int, ...]:
    """Return which cards a note makes. ``fields`` hold HTML."""
    if model.kind == CLOZE:
        numbers: set[int] = set()
        for name in fields_in(model.templates[0][1]) or set(model.fields[:1]):
            numbers |= gap_numbers(fields.get(name, ""))
        return tuple(sorted(numbers))
    return tuple(
        number
        for number, (_name, front, back) in enumerate(model.templates, start=1)
        if not Template(front, back, number).sides(fields, {}).empty
    )


def write(model: Model, values: Sequence[str], html: bool, tags: object) -> Written:
    """Check the text of a note and find out everything about it. Does not need the database."""
    if len(values) != len(model.fields) or not all(isinstance(value, str) for value in values):
        raise Problem("Veil could not read this card.")
    if any(len(value) > MAX_FIELD for value in values):
        raise Problem(t("A field can have up to {most} characters.", most=number_text(MAX_FIELD)))
    kept = tuple(without_control(value).replace("\r\n", "\n") for value in values)
    fields = {name: to_html(value, html) for name, value in zip(model.fields, kept, strict=True)}
    filled = fields if model.kind != CLOZE else {name: without_gaps(text) for name, text in fields.items()}
    trees = [build(text) for text in filled.values()]
    words = [plain(tree) for tree in trees]
    title = next((text for text in words if text), "") or plain(trees[0], sounds=True) if trees else ""
    names = frozenset(name for text in fields.values() for name in _mentioned(text))
    return Written(
        kept, html, clean_tags(tags), title[:TITLE], " ".join(words).casefold()[:SEARCHED],
        card_numbers(model, fields), names,
    )  # fmt: skip


def _mentioned(html: str) -> set[str]:
    return media_names(html) if "[sound:" in html or "<img" in html.lower() else set()


class Notes:
    def __init__(
        self, database: Database, decks: Decks, media: MediaStore, clock: Callable[[], float] = time.time
    ) -> None:
        self._database = database
        self._decks = decks
        self._media = media
        self._clock = clock

    # --- Models ---

    def models(self) -> list[Model]:
        return [Model.from_row(row) for row in self._database.read("SELECT * FROM cards_models ORDER BY id")]

    def model(self, model_id: int) -> Model:
        rows = self._database.read("SELECT * FROM cards_models WHERE id = ?", model_id)
        if not rows:
            raise Problem("This kind of card no longer exists.", status=404)
        return Model.from_row(rows[0])

    # --- Reading ---

    def _note(self, note_id: int) -> Any:
        rows = self._database.read("SELECT * FROM cards_notes WHERE id = ?", note_id)
        if not rows:
            raise Problem("This card no longer exists.", status=404, code="gone")
        return rows[0]

    def for_editing(self, note_id: int) -> dict[str, Any]:
        """Return a note as a person writes it, never as code."""
        note = self._note(note_id)
        model = self.model(note["model"])
        fields = json.loads(note["fields"])
        cards = self._database.read(
            "SELECT id, deck, number FROM cards_cards WHERE note = ? ORDER BY number", note_id
        )
        return {
            "id": note_id, "model": model.public(), "tags": note["tags"].split(),
            "fields": [markdown.from_html(text) for text in fields] if note["html"] else fields,
            "deck": cards[0]["deck"] if cards else 0, "cards": len(cards),
        }  # fmt: skip

    def sides(
        self, model: Model, fields: Sequence[str], html: bool, number: int, deck: str, tags: str
    ) -> Sides:
        values = {name: to_html(text, html) for name, text in zip(model.fields, fields, strict=True)}
        place = 0 if model.kind == CLOZE else min(number, len(model.templates)) - 1
        name, front, back = model.templates[place]
        special = {
            "Tags": tags.strip(), "Deck": deck, "Subdeck": deck.rpartition("::")[2], "Type": model.name,
            "Card": f"{name} {number}" if model.kind == CLOZE else name, "CardFlag": "",
        }  # fmt: skip
        return Template(front, back, number).sides(values, special)

    def show(self, sides: Sides) -> dict[str, Any]:
        """Return both sides as trees of allowed elements."""
        front: list[Node] = build(sides.front, self._media.find)
        return {"front": front, "back": build(sides.back, self._media.find), "typed": sides.typed is not None}

    def sides_of(self, card_id: int) -> Sides:
        rows = self._database.read(
            "SELECT number, fields, html, tags, model, cards_decks.name AS deck FROM cards_cards"
            " JOIN cards_notes ON cards_notes.id = note JOIN cards_decks ON cards_decks.id = deck"
            " WHERE cards_cards.id = ?", card_id,
        )  # fmt: skip
        if not rows:
            raise Problem("This card no longer exists.", status=404, code="gone")
        row = rows[0]
        fields = json.loads(row["fields"])
        return self.sides(
            self.model(row["model"]), fields, bool(row["html"]), row["number"], row["deck"], row["tags"]
        )

    def preview(
        self, model_id: int, fields: Sequence[str], deck: str = "", tags: str = ""
    ) -> list[dict[str, Any]]:
        """Return all cards that a text would make, without saving anything."""
        model = self.model(model_id)
        written = write(model, fields, False, "")
        return [
            self.show(self.sides(model, written.fields, False, number, deck, tags))
            for number in written.cards[:20]
        ]

    # --- Writing ---

    def add(self, model_id: int, deck_id: int, fields: Sequence[str], tags: object) -> dict[str, Any]:
        model = self.model(model_id)
        written = write(model, fields, False, tags)
        self._check(model, written)
        with self._database.transaction():
            self._decks.get(deck_id)
            self.check_room()
            guid = "".join(secrets.choice(_GUID_SIGNS) for _ in range(16))
            note_id = self.insert(guid, model_id, written, self._clock())
            for number in written.cards:
                self.insert_card(note_id, deck_id, number)
        return {"id": note_id, "cards": len(written.cards)}

    def check_room(self, new: int = 1) -> None:
        if self._database.read("SELECT COUNT(*) AS n FROM cards_notes")[0]["n"] + new > MAX_NOTES:
            raise Problem(t("Veil keeps up to {most} notes.", most=number_text(MAX_NOTES)))

    @staticmethod
    def _check(model: Model, written: Written) -> None:
        if written.cards:
            return
        if model.kind == CLOZE:
            raise Problem("Mark at least one gap first. Choose the words and press “Gap”.")
        raise Problem(t("Write something in “{name}” first.", name=model.fields[0]))

    def insert(self, guid: str, model_id: int, written: Written, now: float) -> int:
        """Store a new note. Call this inside a transaction."""
        self._database.write(
            "INSERT INTO cards_notes (guid, model, fields, html, tags, title, search, created, changed)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            guid, model_id, json.dumps(written.fields, ensure_ascii=False), int(written.html), written.tags,
            written.title, written.search, now, now,
        )  # fmt: skip
        note_id = int(self._database.read("SELECT last_insert_rowid() AS id")[0]["id"])
        if written.media:
            self._media.use(note_id, written.media)
        return note_id

    def insert_card(self, note_id: int, deck_id: int, number: int, position: int | None = None) -> int:
        if position is None:
            position = self._database.read(
                "SELECT COALESCE(MAX(position), 0) + 1 AS n FROM cards_cards WHERE deck = ? AND state = 0",
                deck_id,
            )[0]["n"]
        self._database.write(
            "INSERT INTO cards_cards (note, deck, number, position) VALUES (?, ?, ?, ?)",
            note_id, deck_id, number, position,
        )  # fmt: skip
        return int(self._database.read("SELECT last_insert_rowid() AS id")[0]["id"])

    def change(self, note_id: int, fields: Sequence[str], tags: object, *, remove: bool) -> dict[str, Any]:
        """Save a changed note. What was learned about its cards stays."""
        with self._database.transaction():
            note = self._note(note_id)
            model = self.model(note["model"])
            before = json.loads(note["fields"])
            html = bool(note["html"])
            # A field that looks the same keeps its original, with everything the simple way cannot show.
            if html and list(fields) == [markdown.from_html(text) for text in before]:
                fields = before
            else:
                html = False
            written = write(model, fields, html, tags)
            self._check(model, written)
            self.update(note_id, written)
            return {"id": note_id, **self._fit_cards(note_id, written.cards, remove=remove)}

    def update(self, note_id: int, written: Written) -> None:
        self._database.write(
            "UPDATE cards_notes SET fields = ?, html = ?, tags = ?, title = ?, search = ?, changed = ? WHERE id = ?",
            json.dumps(written.fields, ensure_ascii=False), int(written.html), written.tags, written.title,
            written.search, self._clock(), note_id,
        )  # fmt: skip
        self._media.use(note_id, written.media)

    def _fit_cards(self, note_id: int, numbers: Sequence[int], *, remove: bool) -> dict[str, int]:
        rows = self._database.read(
            "SELECT number, deck FROM cards_cards WHERE note = ? ORDER BY number", note_id
        )
        present = {row["number"] for row in rows}
        gone, new = present - set(numbers), [number for number in numbers if number not in present]
        if gone and not remove:
            raise Problem(
                many(
                    len(gone),
                    "{n} card has no content any more and would be deleted.",
                    "{n} cards have no content any more and would be deleted.",
                ),
                status=409,
                code="removes",
            )
        for number in gone:
            self._database.write("DELETE FROM cards_cards WHERE note = ? AND number = ?", note_id, number)
        for number in new:
            self.insert_card(note_id, rows[0]["deck"], number)
        return {"added": len(new), "removed": len(gone)}

    def delete(self, note_ids: Iterable[int]) -> None:
        """Delete notes with all their cards."""
        with self._database.transaction():
            for note_id in note_ids:
                self._database.write("DELETE FROM cards_notes WHERE id = ?", note_id)
            forget_unused(self._database)

    # --- Tags ---

    def tags(self) -> list[str]:
        rows = self._database.read("SELECT DISTINCT tags FROM cards_notes WHERE tags != ''")
        return sorted({tag for row in rows for tag in row["tags"].split()}, key=str.casefold)

    def tag(self, note_ids: Iterable[int], add: str = "", remove: str = "") -> None:
        with self._database.transaction():
            for note_id in note_ids:
                tags = {tag.casefold(): tag for tag in self._note(note_id)["tags"].split()}
                for tag in clean_tags(remove).split():
                    tags.pop(tag.casefold(), None)
                for tag in clean_tags(add).split():
                    tags.setdefault(tag.casefold(), tag)
                self._database.write(
                    "UPDATE cards_notes SET tags = ? WHERE id = ?", clean_tags(tags.values()), note_id
                )
