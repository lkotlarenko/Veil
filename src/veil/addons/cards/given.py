# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Decks that people share. How well somebody knows the cards is nobody else's business and never part of it."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from veil.addons.cards.about import AboutCards
from veil.core.contract import Addon
from veil.core.errors import Problem
from veil.core.i18n import many
from veil.core.jobs import Job
from veil.core.sharing import Parcel, SharedItem

if TYPE_CHECKING:
    from veil.addons.cards.decks import Decks
    from veil.addons.cards.exporting import Exporter
    from veil.addons.cards.importing import Importer

MOST = 200  # Cards that the page shows. The copy has all of them.
LONG = 400  # Characters of one side.
PACKAGE = "deck"


def _number(item: str) -> int:
    return int(item) if item.isascii() and item.isdigit() and len(item) < 16 else 0


class SharedDecks(AboutCards, Addon):
    if TYPE_CHECKING:

        @property
        def decks(self) -> Decks: ...
        @property
        def exporter(self) -> Exporter: ...
        @property
        def importer(self) -> Importer: ...

    def shared_item(self, kind: str, item: str) -> SharedItem | None:
        from veil.addons.cards.template import to_text

        database = self.context.database
        rows = database.read("SELECT created FROM cards_decks WHERE id = ?", _number(item))
        if not rows:
            return None
        family = self.decks.family(_number(item))
        marks = ", ".join("?" * len(family))
        source = f"FROM cards_notes WHERE id IN (SELECT note FROM cards_cards WHERE deck IN ({marks}))"  # noqa: S608 - question marks
        ids = [deck.id for deck in family]
        count = database.read(f"SELECT COUNT(*) AS n {source}", *ids)[0]["n"]
        cards = database.read(f"SELECT COUNT(*) AS n FROM cards_cards WHERE deck IN ({marks})", *ids)[0]["n"]  # noqa: S608 - question marks
        pairs = []
        for note in database.read(f"SELECT fields, html {source} ORDER BY id LIMIT ?", *ids, MOST):
            sides = [to_text(field) if note["html"] else field for field in json.loads(note["fields"])[:2]]
            pairs.append((sides[0][:LONG], sides[1][:LONG] if len(sides) > 1 else ""))
        return SharedItem(
            family[0].name.replace("::", " › "), mark=str(rows[0]["created"]), detail=many(cards, "{n} card", "{n} cards"),
            pairs=pairs, more=max(0, count - len(pairs)),
        )  # fmt: skip

    def pack_shared(self, job: Job, kind: str, item: str) -> Parcel:
        self.exporter.run(job, {"deck": _number(item), "progress": False, "media": True, "to": ""})
        path = job.folder / job.file
        job.file = ""  # It is no result that anybody wants to save.
        return Parcel(files={PACKAGE: path})

    def unpack_shared(self, job: Job, parcel: Parcel) -> str:
        found = self.importer.take(job, parcel.files[PACKAGE], progress=False)
        self.context.tell_pages()
        names = {deck.name: deck.id for deck in self.decks.all()}
        deck = next((names[name] for name in found["decks"] if name in names), 0)
        if not deck:
            raise Problem("Veil found no cards that it can show in this package.")
        return f"browse/{deck}"
