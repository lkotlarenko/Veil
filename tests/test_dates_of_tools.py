# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The days in notes and the cards that come back, as a calendar gets them."""

from __future__ import annotations

import time
from datetime import date, datetime, timedelta

import pytest

from veil.addons.cards.addon import CardsAddon
from veil.addons.notes.addon import NotesAddon
from veil.addons.notes.dates import MAX_DATES, written
from veil.app import Application

FIRST, LAST = date(2026, 3, 1), date(2026, 3, 31)


@pytest.mark.parametrize(("text", "found"), [
    ("Pay the rent 2026-03-31", [("2026-03-31", "", "Pay the rent")]), ("2026-03-31: Pay the rent", [("2026-03-31", "", "Pay the rent")]), ("@2026-03-31 9:05 Dentist (2026-03-31)", [("2026-03-31", "09:05", "Dentist"), ("2026-03-31", "", "Dentist")]),
    ("**Party** on 2026-03-07, 18:30, bring cake", [("2026-03-07", "18:30", "Party on, bring cake")]), ("2026-02-30", []), ("file-2026-03-31.txt", []), ("2026-03-31-old", []), ("12026-03-31", []), ("https://example.org/2026-03-31/a", []),
    ("2026-03-31 25:00", [("2026-03-31", "", "25:00")]), ("3/4/2026", []), ("2026-03-01 until 2026-03-02", [("2026-03-01", "", "until"), ("2026-03-02", "", "until")]),
])  # fmt: skip
def test_days_in_a_text(text: str, found: list[tuple[str, str, str]]) -> None:
    assert [(item.day.isoformat(), item.time, item.text) for item in written("", text)] == found


def test_hostile_texts_take_no_time() -> None:
    started = time.monotonic()
    for text in ("2026-03-31 " * 36_000, "2026-03-3" * 40_000, "-" * 400_000, "- [ ] " * 60_000, "2026-03-31\n" * 36_000, "@" * 400_000, " (" * 200_000):  # fmt: skip
        assert len(list(written(text[:200], text))) <= MAX_DATES
    assert time.monotonic() - started < 2
    assert list(written("", "word " * 500 + "2026-03-31")) == [], "nobody reads such a line"


def test_notes_with_a_day(veil: Application) -> None:
    notes = veil.addons.addons["notes"]
    assert isinstance(notes, NotesAddon)
    trip = notes.notes.save({"title": "Trip 2026-03-20", "body": "Nothing"})["id"]
    home = notes.notes.save({"title": "Home", "body": "- [ ] Rent 2026-03-31\n- [x] Water 2026-03-05 8:00\n* [ ] Later 2026-04-01\n\nLetter of 2026-03-02"})["id"]  # fmt: skip
    notes.notes.save({"title": "Old", "body": "2025-03-05"})
    found = [(item.title, item.day.day, item.time, item.text, item.path, item.done) for item in notes.dated_items("tasks", FIRST, LAST)]  # fmt: skip
    assert found == [("Rent", 31, "", "Home", f"note/{home}", False), ("Water", 5, "08:00", "Home", f"note/{home}", True)]  # fmt: skip
    found = [(item.title, item.day.day, item.time, item.text, item.path, item.done) for item in notes.dated_items("notes", FIRST, LAST)]  # fmt: skip
    assert found == [("Trip", 20, "", "Trip 2026-03-20", f"note/{trip}", False), ("Letter of", 2, "", "Home", f"note/{home}", False)]  # fmt: skip
    assert len(notes.dated_items("tasks", date(2026, 3, 1), date(2027, 4, 1))) == 3
    read = notes.context._feeds.read("notes", "tasks", FIRST, LAST)
    assert not read["failed"] and [item["href"] for item in read["items"]] == [f"notes/note/{home}"] * 2


def test_cards_that_come_back(veil: Application) -> None:
    cards = veil.addons.addons["cards"]
    assert isinstance(cards, CardsAddon)
    now = datetime(2026, 3, 9, 12)
    cards._clock = now.timestamp
    deck = cards.decks.create("Words")
    for number in range(5):
        cards.notes.add(1, deck, [f"front {number}", "back"], [])
    assert cards.dated_items("due", FIRST, LAST) == []
    ids = [row["id"] for row in cards.context.database.read("SELECT id FROM cards_cards ORDER BY id")]
    for card, days, suspended in zip(ids, (-3, 0, 2, 2, 5), (0, 0, 0, 0, 1), strict=True):
        cards.context.database.write("UPDATE cards_cards SET state = 2, due = ?, suspended = ? WHERE id = ?", (now + timedelta(days=days)).timestamp(), suspended, card)  # fmt: skip
    assert [(item.title, item.day.day, item.path) for item in cards.dated_items("due", FIRST, LAST)] == [("2 cards to learn", 9, ""), ("2 cards to learn", 11, "")]  # fmt: skip
    assert [item.title for item in cards.dated_items("due", date(2026, 3, 11), date(2026, 3, 11))] == ["2 cards to learn"]  # fmt: skip
    assert cards.dated_items("due", date(2026, 3, 1), date(2026, 3, 8)) == []
