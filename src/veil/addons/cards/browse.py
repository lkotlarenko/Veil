# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finds cards, and changes many of them at once."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

from veil.addons.cards.decks import Decks
from veil.addons.cards.notes import LEECH, Notes
from veil.addons.cards.schedule import NEW, REVIEW, day_of, days_text, start_of
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import t

PAGE = 60
MAX_WORDS = 10
MAX_CHOSEN = 2000
FLAGS = 4
STATES = {
    "new": "state = 0", "learning": "state IN (1, 3)", "review": "state = 2", "due": "state != 0 AND due <= :now",
    "suspended": "suspended = 1", "buried": "buried > :now", "flagged": "flag > 0", "leech": "",
}  # fmt: skip
ORDERS = {
    "newest": "cards_cards.note DESC, number", "oldest": "cards_cards.note, number", "due": "state = 0, due, cards_cards.id",
    "text": "title COLLATE NOCASE, cards_cards.id", "hard": "lapses DESC, difficulty DESC, cards_cards.id",
}  # fmt: skip


def _number(value: object) -> int:
    """Return the number of a deck as a page sent it, or 0."""
    try:
        return max(0, int(str(value or 0)[:15]))
    except ValueError:
        return 0


class CardBrowser:
    def __init__(
        self, database: Database, decks: Decks, notes: Notes, clock: Callable[[], float] = time.time
    ) -> None:
        self._database = database
        self._decks = decks
        self._notes = notes
        self._clock = clock

    def _where(self, query: dict[str, Any]) -> tuple[str, list[Any]]:
        """Turn the filter of a page into SQL. Only values come from the page, never a piece of SQL."""
        parts: list[str] = ["1"]
        values: list[Any] = []
        now = self._clock()
        if deck := _number(query.get("deck")):
            ids = [item.id for item in self._decks.family(deck)]
            parts.append(f"deck IN ({', '.join('?' * len(ids))})")
            values += ids
        state = str(query.get("state") or "")
        if state == "leech":
            query = {**query, "tag": LEECH}
        elif state:
            if state not in STATES:
                raise Problem("Veil does not know this filter.")
            parts.append(STATES[state].replace(":now", "?"))
            values += [now] * STATES[state].count(":now")
        if tag := str(query.get("tag") or "").strip():
            # Tags can lie in each other like decks: "grammar" also finds "grammar::verbs".
            parts.append("(instr(lower(tags), ?) > 0 OR instr(lower(tags), ?) > 0)")
            values += [f" {tag.lower()} ", f" {tag.lower()}::"]
        for word in str(query.get("search") or "").casefold().split()[:MAX_WORDS]:
            parts.append("instr(search, ?) > 0")
            values.append(word)
        return " AND ".join(parts), values

    def find(self, query: dict[str, Any], start: int) -> dict[str, Any]:
        where, values = self._where(query)
        order = ORDERS.get(str(query.get("order") or "newest"), ORDERS["newest"])
        source = "FROM cards_cards JOIN cards_notes ON cards_notes.id = note"
        rows = self._database.read(
            f"SELECT cards_cards.id, note, deck, number, title, tags, state, due, days, flag, suspended, buried,"
            f" reps, lapses, model {source} WHERE {where} ORDER BY {order} LIMIT ? OFFSET ?",
            *values, PAGE, max(0, start),
        )  # fmt: skip
        total = self._database.read(f"SELECT COUNT(*) AS n {source} WHERE {where}", *values)[0]["n"]
        names = {deck.id: deck.name for deck in self._decks.all()}
        labels = {model.id: [name for name, _, _ in model.templates] for model in self._notes.models()}
        now = self._clock()
        items = [
            {
                "id": row["id"], "note": row["note"], "title": row["title"], "deck": names[row["deck"]],
                "tags": row["tags"].split(), "flag": row["flag"], "when": self._when(row, now), "now": self._is_due(row, now),
                "state": "suspended" if row["suspended"] else "buried" if row["buried"] > now
                else ("new", "learning", "review", "learning")[row["state"]],
                "number": row["number"] if len(labels[row["model"]]) > 1 or row["number"] > 1 else 0,
                "lapses": row["lapses"],
            }
            for row in rows
        ]  # fmt: skip
        return {"items": items, "total": total}

    @staticmethod
    def _is_due(row: Any, now: float) -> bool:
        return not row["suspended"] and row["buried"] <= now and row["state"] != NEW and row["due"] <= now

    @staticmethod
    def _when(row: Any, now: float) -> str:
        if row["suspended"]:
            return t("Paused")
        if row["buried"] > now:
            return t("Tomorrow")
        if row["state"] == NEW:
            return t("New")
        if row["due"] <= now:
            return t("Due now")
        if row["state"] != REVIEW:
            return t("Due today") if row["due"] < start_of(day_of(now) + 1) else t("Due soon")
        return t("In {time}", time=days_text(max(1, day_of(row["due"] + 1) - day_of(now))))

    # --- Changing many ---

    def chosen(self, data: dict[str, Any]) -> list[tuple[int, int]]:
        """Return the cards and notes that a page means: some ids, or everything that fits a filter."""
        if data.get("all") is True:
            query = data.get("query")
            where, values = self._where(query if isinstance(query, dict) else {})
            rows = self._database.read(
                "SELECT cards_cards.id, note FROM cards_cards JOIN cards_notes ON cards_notes.id = note"  # noqa: S608 - fixed texts
                f" WHERE {where}", *values,
            )  # fmt: skip
        else:
            ids = data.get("ids")
            if (
                not isinstance(ids, list)
                or not ids
                or len(ids) > MAX_CHOSEN
                or any(type(item) is not int for item in ids)
            ):
                raise Problem("Choose at least one card.")
            rows = self._database.read(
                "SELECT id, note FROM cards_cards WHERE id IN (SELECT value FROM json_each(?))",
                json.dumps(ids),
            )
        if not rows:
            raise Problem("These cards no longer exist.", status=404)
        return [(row["id"], row["note"]) for row in rows]

    def change(self, action: str, data: dict[str, Any]) -> int:
        """Do something with all chosen cards, completely or not at all. Return how many there were."""
        with self._database.transaction():
            chosen = self.chosen(data)
            notes = dict.fromkeys(note for _, note in chosen)
            if action == "delete":
                self._notes.delete(notes)
            elif action == "tag":
                self._notes.tag(notes, add=str(data.get("tags") or "")[:2000])
            elif action == "untag":
                self._notes.tag(notes, remove=str(data.get("tags") or "")[:2000])
            else:
                statement, values = self._statement(action, data)
                for card, _ in chosen:
                    self._database.write(f"UPDATE cards_cards SET {statement} WHERE id = ?", *values, card)  # noqa: S608
        return len(notes) if action == "delete" else len(chosen)

    def _statement(self, action: str, data: dict[str, Any]) -> tuple[str, list[Any]]:
        if action == "move":
            return "deck = ?", [self._decks.get(_number(data.get("deck"))).id]
        if action == "flag":
            flag = data.get("flag")
            if type(flag) is not int or not 0 <= flag <= FLAGS:
                raise Problem("Veil does not know this flag.")
            return "flag = ?", [flag]
        if action == "bury":
            return "buried = ?", [start_of(day_of(self._clock()) + 1)]
        # An answer that a page still shows must not count after one of these.
        fixed = {
            "unbury": "buried = 0",
            "suspend": "suspended = 1, revision = revision + 1",
            "resume": "suspended = 0, buried = 0, revision = revision + 1",
            "reset": "state = 0, due = 0, step = 0, days = 0, stability = NULL, difficulty = NULL, last = NULL,"
            " reps = 0, lapses = 0, suspended = 0, buried = 0, revision = revision + 1",
        }
        if action not in fixed:
            raise Problem("Veil does not know this action.")
        return fixed[action], []
