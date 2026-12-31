# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""All parts of Cards, put together. Only loaded when somebody opens Cards, so Veil starts faster."""

from __future__ import annotations

from collections.abc import Callable

from veil.addons.cards.browse import CardBrowser
from veil.addons.cards.decks import Decks
from veil.addons.cards.exporting import Exporter
from veil.addons.cards.importing import Importer
from veil.addons.cards.media import MediaStore
from veil.addons.cards.notes import Notes
from veil.addons.cards.receiving import Receiver
from veil.addons.cards.stats import Stats
from veil.addons.cards.study import Study
from veil.addons.cards.tables import Tables
from veil.core.contract import AddonContext

GIGABYTE = 1000**3


class Desk:
    def __init__(self, context: AddonContext, clock: Callable[[], float]) -> None:
        database = context.database
        self.media = MediaStore(
            database, context.storage, lambda: int(context.settings.get("capacity")) * GIGABYTE, clock
        )
        self.decks = Decks(database, clock)
        self.notes = Notes(database, self.decks, self.media, clock)
        self.study = Study(database, self.decks, self.notes, clock)
        self.browser = CardBrowser(database, self.decks, self.notes, clock)
        self.stats = Stats(database, self.decks, clock)
        self.importer = Importer(context, self.decks, self.notes, self.media, clock)
        self.receiver = Receiver(context, self.decks, self.notes, self.media, clock)
        self.tables = Tables(self.receiver, self.decks, database)
        self.exporter = Exporter(context, self.decks, self.notes, self.media, clock)
