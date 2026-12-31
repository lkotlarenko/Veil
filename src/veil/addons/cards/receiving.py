# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Cards that another addon makes, see ``core/learning.py``.

A card is found again by its key. What was learned about it stays, and a text that a person rewrote is never replaced.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from veil.addons.cards.decks import Decks
from veil.addons.cards.media import MediaStore
from veil.addons.cards.notes import Notes, write
from veil.addons.cards.schema import BUILT_IN
from veil.core.contract import AddonContext
from veil.core.learning import KeptCards, StudyCard
from veil.security.files import private_folder

BASIC = BUILT_IN[0][0]


def _mark(fields: Sequence[str]) -> str:
    return hashlib.sha256(json.dumps(list(fields), ensure_ascii=False).encode("utf-8", "replace")).hexdigest()


class Receiver:
    def __init__(
        self,
        context: AddonContext,
        decks: Decks,
        notes: Notes,
        media: MediaStore,
        clock: Callable[[], float],
    ) -> None:
        self._context = context
        self._database = context.database
        self._decks = decks
        self._notes = notes
        self._media = media
        self._clock = clock

    def keep(self, source: str, deck: str, cards: Sequence[StudyCard]) -> KeptCards:
        """Add new cards, and bring those that are already here up to date."""
        count: Counter[str] = Counter()
        new_files: list[str] = []
        try:
            pictures = self._pictures(cards, new_files)
            with self._database.transaction():
                deck_id = self._decks.ensure(deck)
                self._notes.check_room(len(cards))
                for card in cards:
                    back = f"{card.back}\n\n![]({pictures[card.key]})" if card.key in pictures else card.back
                    count[self.one(f"{source}:{card.key}", deck_id, (card.front, back), card.tags)] += 1
        finally:
            self._media.forget(new_files)  # Only those that no card uses.
        return KeptCards(**count)

    def _pictures(self, cards: Sequence[StudyCard], new: list[str]) -> dict[str, str]:
        """Keep the pictures and return their names. The same picture is only kept once."""
        names = {}
        with tempfile.TemporaryDirectory(dir=private_folder(self._context.cache)) as folder:
            path = Path(folder) / "picture"
            for card in cards:
                if card.picture:
                    path.write_bytes(card.picture)
                    names[card.key], is_new = self._media.add(path, f"{card.key}.png")
                    if is_new:
                        new.append(names[card.key])
        return names

    @contextmanager
    def saving(self, most: int) -> Iterator[None]:
        """Several calls of ``one`` that are saved together."""
        with self._database.transaction():
            self._notes.check_room(most)
            yield

    def one(self, guid: str, deck_id: int, fields: tuple[str, str], tags: Sequence[str], *, html: bool = False) -> str:  # fmt: skip
        """Keep one card. Return which number of ``KeptCards`` it belongs to."""
        rows = self._database.read(
            "SELECT id, fields, tags, text, home FROM cards_notes LEFT JOIN cards_received ON note = id WHERE guid = ?",
            guid,
        )
        if not rows:
            written = write(self._notes.model(BASIC), fields, html, tags)
            note_id = self._notes.insert(guid, BASIC, written, self._clock())
            for number in written.cards:
                self._notes.insert_card(note_id, deck_id, number)
            self._remember(note_id, fields, deck_id)
            return "added"
        note = rows[0]
        # A card that a person put into another deck stays there.
        moved = self._database.write(
            "UPDATE cards_cards SET deck = ? WHERE note = ? AND deck = ? AND deck != ?",
            deck_id, note["id"], note["home"], deck_id,
        )  # fmt: skip
        home = deck_id if moved else note["home"]
        if note["text"] != _mark(json.loads(note["fields"])):
            self._database.write("UPDATE cards_received SET home = ? WHERE note = ?", home, note["id"])
            return "own"
        changed = note["text"] != _mark(fields)
        if changed:
            own_tags = {*note["tags"].split(), *tags}
            self._notes.update(note["id"], write(self._notes.model(BASIC), fields, html, sorted(own_tags)))
        self._remember(note["id"], fields, home)
        return "changed" if changed or moved else "same"

    def _remember(self, note_id: int, fields: Sequence[str], deck_id: int) -> None:
        self._database.write(
            "INSERT OR REPLACE INTO cards_received VALUES (?, ?, ?)", note_id, _mark(fields), deck_id
        )
