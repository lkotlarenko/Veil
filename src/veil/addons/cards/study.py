# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which card comes next, what an answer changes, and how to take it back.

Nothing is planned ahead and nothing waits: each question is answered from the database. So every
device sees the same state, and Veil does nothing while nobody learns.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from typing import Any

from veil.addons.cards.decks import BETWEEN, Deck, Decks, key_of
from veil.addons.cards.notes import LEECH, Notes
from veil.addons.cards.schedule import (
    STATE_COLUMNS,
    Options,
    Scheduler,
    State,
    day_of,
    start_of,
)
from veil.addons.cards.typed import compare
from veil.core.database import Database
from veil.core.errors import Problem

AHEAD = 20 * 60.0  # A card that is due this soon comes at once if there is nothing else to do.
UNDO_STEPS = 200
LONGEST_ANSWER = 60_000  # Milliseconds that count for one card. Somebody may leave the page open.
PACE, PACE_LEAST = (
    200,
    10,
)  # So many of the newest answers tell how fast somebody is, and so few are not enough.
_FREE = "suspended = 0 AND buried <= ?"


RECENT = 30  # Days after which a deck does not count as studied recently.


@dataclass
class Counts:
    new: int = 0
    learning: int = 0
    review: int = 0

    def public(self) -> dict[str, int]:
        return {"new": self.new, "learning": self.learning, "review": self.review}


@dataclass
class _Branch:
    deck: Deck
    options: Options
    own: Counts
    done_new: int
    done_review: int
    inside: list[_Branch]

    def counts(self) -> Counts:
        """Count what is still allowed today. The limits of a deck also hold for the decks in it."""
        total = Counts(self.own.new, self.own.learning, self.own.review)
        for branch in self.inside:
            found = branch.counts()
            total.new += found.new
            total.learning += found.learning
            total.review += found.review
        new, review = self.left()
        total.new, total.review = min(total.new, new), min(total.review, review)
        return total

    def family(self) -> Iterator[_Branch]:
        yield self
        for branch in self.inside:
            yield from branch.family()

    def done(self) -> tuple[int, int]:
        parts = [branch.done() for branch in self.inside]
        return self.done_new + sum(new for new, _ in parts), self.done_review + sum(old for _, old in parts)

    def left(self) -> tuple[int, int]:
        new, review = self.done()
        return max(0, self.options.new - new), max(0, self.options.reviews - review)

    def allowed(self, which: int) -> list[_Branch]:
        """Return the decks from which a new card (0) or a review (1) may still come."""
        if self.left()[which] <= 0:
            return []
        return [self, *(found for branch in self.inside for found in branch.allowed(which))]

    def everything(self) -> list[_Branch]:
        return [self, *(found for branch in self.inside for found in branch.everything())]


class Study:
    def __init__(
        self, database: Database, decks: Decks, notes: Notes, clock: Callable[[], float] = time.time
    ) -> None:
        self._database = database
        self._decks = decks
        self._notes = notes
        self._clock = clock

    # --- What there is to do ---

    def _tree(self, now: float) -> dict[int, _Branch]:
        """Return every deck with its numbers. Each branch also knows the decks in it."""
        decks = self._decks.all()
        options = self._decks.options(decks)
        waiting = {
            row["deck"]: Counts(row["new"], row["learning"], row["review"])
            for row in self._database.read(
                "SELECT deck, SUM(state = 0) AS new, SUM(state IN (1, 3) AND due <= ?) AS learning,"  # noqa: S608 - fixed texts
                f" SUM(state = 2 AND due <= ?) AS review FROM cards_cards WHERE {_FREE} GROUP BY deck",
                now + AHEAD, now, now,
            )
        }  # fmt: skip
        done = {
            row["deck"]: (row["new"], row["review"])
            for row in self._database.read(
                "SELECT deck, SUM(state = 0) AS new, SUM(state = 2) AS review FROM cards_reviews"
                " WHERE day = ? GROUP BY deck", day_of(now),
            )
        }  # fmt: skip
        branches: dict[int, _Branch] = {}
        by_name: dict[str, _Branch] = {}
        for deck in decks:
            branch = _Branch(
                deck, options(deck), waiting.get(deck.id, Counts()), *done.get(deck.id, (0, 0)), []
            )
            branches[deck.id] = by_name[key_of(deck.name)] = branch
            if parent := by_name.get(key_of(deck.name.rpartition(BETWEEN)[0])):
                parent.inside.append(branch)
        return branches

    def overview(self) -> dict[str, Any]:
        now = self._clock()
        found = []
        sizes = {row["deck"]: row["n"] for row in self._database.read("SELECT deck, COUNT(*) AS n FROM cards_cards GROUP BY deck")}  # fmt: skip
        studied = {
            row["deck"]: day_of(now) - row["last"]
            for row in self._database.read(
                "SELECT deck, MAX(day) AS last FROM cards_reviews WHERE day > ? GROUP BY deck", day_of(now) - RECENT
            )
        }  # fmt: skip
        for branch in self._tree(now).values():
            parts = branch.deck.name.split(BETWEEN)
            family = [one.deck.id for one in branch.family()]
            found.append(
                {
                    "id": branch.deck.id, "name": branch.deck.name, "short": parts[-1], "depth": len(parts) - 1,
                    "inside": len(branch.inside), **branch.counts().public(), "pinned": branch.deck.pinned,
                    "cards": sum(sizes.get(deck, 0) for deck in family), "studied": min((studied[deck] for deck in family if deck in studied), default=None),
                }
            )  # fmt: skip
        today = self._database.read(
            "SELECT COUNT(*) AS n, COALESCE(SUM(took), 0) AS took FROM cards_reviews WHERE day = ?",
            day_of(now),
        )[0]
        return {"decks": found, "today": {"answers": today["n"], "seconds": today["took"] // 1000}}

    def due(self) -> Counts:
        """Count what is still allowed today in all decks."""
        total = Counts()
        for branch in self._tree(self._clock()).values():
            if BETWEEN not in branch.deck.name:
                found = branch.counts()
                total.new += found.new
                total.learning += found.learning
                total.review += found.review
        return total

    def minutes_for(self, count: int) -> int:
        """How long so many cards take, going by the newest answers. Without enough of them, nobody knows: 0."""
        row = self._database.read(
            "SELECT COUNT(*) AS n, COALESCE(SUM(took), 0) AS took FROM (SELECT took FROM cards_reviews ORDER BY id DESC LIMIT ?)",
            PACE,
        )[0]
        return (
            0
            if row["n"] < PACE_LEAST or not row["took"]
            else max(1, round(count * row["took"] / row["n"] / 60_000))
        )

    # --- The next card ---

    def next(self, deck_id: int, prefer: int = 0) -> dict[str, Any]:
        """Return the card to show now, or say that there is none."""
        now = self._clock()
        branch = self._tree(now).get(deck_id)
        if branch is None:
            raise Problem("This deck no longer exists.", status=404, code="gone")
        counts = branch.counts()
        base = {
            "deck": {"id": deck_id, "name": branch.deck.name},
            "counts": counts.public(),
            "undo": self.can_undo(),
        }
        card_id = prefer or self._pick(branch, counts, now)
        if not card_id:
            return {**base, "card": None, "later": self._later(branch, now)}
        return {**base, "card": self._describe(card_id, now)}

    def _first(self, decks: list[_Branch], where: str, order: str, *values: Any) -> int:
        """Find a card in some decks. ``where`` and ``order`` are texts of this file."""
        if not decks:
            return 0
        marks = ", ".join("?" * len(decks))
        rows = self._database.read(
            f"SELECT id FROM cards_cards WHERE deck IN ({marks}) AND {_FREE} AND {where} ORDER BY {order} LIMIT 1",  # noqa: S608
            *(item.deck.id for item in decks), self._clock(), *values,
        )  # fmt: skip
        return int(rows[0]["id"]) if rows else 0

    def _pick(self, branch: _Branch, counts: Counts, now: float) -> int:
        everything = branch.everything()
        if found := self._first(everything, "state IN (1, 3) AND due <= ?", "due", now):
            return found
        mixed = (
            "(id * 7919) % 100003"  # The same for every device, but not the order in which they were made.
        )
        reviews = branch.allowed(1) if counts.review else []
        fresh = branch.allowed(0) if counts.new else []
        order = mixed if branch.options.random_order else "position, number"
        # New cards come in between the reviews, evenly over the day.
        turn = max(2, (counts.review + counts.new) // max(counts.new, 1))
        since = sum(branch.done()) % turn
        for new in (True, False) if not reviews or (fresh and since == turn - 1) else (False, True):
            if new:
                found = self._first(fresh, "state = 0", order)
            else:
                found = self._first(reviews, "state = 2 AND due <= ?", f"due, {mixed}", now)
            if found:
                return found
        return self._first(everything, "state IN (1, 3) AND due <= ?", "due", now + AHEAD)

    def _later(self, branch: _Branch, now: float) -> dict[str, Any]:
        """Say what still comes today, for the page at the end."""
        marks = ", ".join("?" * len(branch.everything()))
        ids = [item.deck.id for item in branch.everything()]
        row = self._database.read(
            "SELECT MIN(CASE WHEN state IN (1, 3) THEN due END) AS learning, SUM(state = 0) AS new,"  # noqa: S608 - fixed texts
            " SUM(state = 2 AND due <= ?) AS review, COUNT(*) AS cards"
            f" FROM cards_cards WHERE deck IN ({marks}) AND {_FREE}",
            now, *ids, now,
        )[0]  # fmt: skip
        tomorrow = start_of(day_of(now) + 1)
        wait = row["learning"] - now if row["learning"] is not None and row["learning"] < tomorrow else None
        return {
            "wait": wait and max(1, round(wait)), "new": row["new"] or 0, "review": row["review"] or 0,
            "cards": row["cards"],
        }  # fmt: skip

    def _row(self, card_id: int) -> Any:
        rows = self._database.read("SELECT * FROM cards_cards WHERE id = ?", card_id)
        if not rows:
            raise Problem("This card no longer exists.", status=404, code="gone")
        return rows[0]

    def _scheduler(self, row: Any, now: float) -> Scheduler:
        return Scheduler(self._decks.options()(self._decks.get(row["deck"])), now, row["id"])

    def _describe(self, card_id: int, now: float) -> dict[str, Any]:
        row = self._row(card_id)
        scheduler = self._scheduler(row, now)
        state = State.from_row(row)
        return {
            "id": card_id, "note": row["note"], "revision": row["revision"], "flag": row["flag"],
            "state": ("new", "learning", "review", "learning")[row["state"]],
            "waits": scheduler.previews(state), "sound": scheduler.options.sound,
            **self._notes.show(self._notes.sides_of(card_id)),
        }  # fmt: skip

    def check(self, card_id: int, typed: str) -> dict[str, Any]:
        """Compare a typed answer with the right one."""
        wanted = self._notes.sides_of(card_id).typed
        if wanted is None:
            raise Problem("This card does not ask for an answer to type.")
        return compare(typed, wanted)

    # --- Answers ---

    def _store(self, card_id: int, state: State) -> None:
        columns = ", ".join(f"{name} = ?" for name in STATE_COLUMNS)
        self._database.write(
            f"UPDATE cards_cards SET {columns}, revision = revision + 1 WHERE id = ?",  # noqa: S608 - fixed names
            *state.row(), card_id,
        )  # fmt: skip

    def answer(self, card_id: int, revision: int, rating: int, took: int) -> dict[str, Any]:
        """Take an answer. It only counts if the card is still as the page showed it."""
        if rating not in {1, 2, 3, 4}:
            raise Problem("Veil could not read this answer.")
        now = self._clock()
        with self._database.transaction():
            row = self._row(card_id)
            if row["revision"] != revision:
                raise Problem("This card was already answered on another device.", status=409, code="changed")
            before = State.from_row(row)
            scheduler = self._scheduler(row, now)
            after = scheduler.answer(before, rating)
            undo: dict[str, Any] = {"state": before.row(), "before": revision, "revision": revision + 1}
            leech = scheduler.is_leech(before, after)
            if leech:
                undo["tags"] = self._database.read("SELECT tags FROM cards_notes WHERE id = ?", row["note"])[
                    0
                ]["tags"]
                self._notes.tag([row["note"]], add=LEECH)
                after = replace(after, suspended=scheduler.options.leech_stops)
            self._store(card_id, after)
            if scheduler.options.bury:
                until = start_of(day_of(now) + 1)
                others = self._database.read(
                    "SELECT id, buried FROM cards_cards WHERE note = ? AND id != ? AND state IN (0, 2)"
                    " AND buried < ? AND suspended = 0", row["note"], card_id, until,
                )  # fmt: skip
                undo["until"], undo["buried"] = until, [[item["id"], item["buried"]] for item in others]
                for item in others:
                    self._database.write("UPDATE cards_cards SET buried = ? WHERE id = ?", until, item["id"])
            self._database.write(
                "INSERT INTO cards_reviews (card, deck, at, day, rating, state, days, next, took, undo)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                card_id, row["deck"], now, day_of(now), rating, before.state, before.days, after.days,
                max(0, min(took, LONGEST_ANSWER)), json.dumps(undo),
            )  # fmt: skip
            newest = self._database.read("SELECT last_insert_rowid() AS id")[0]["id"]
            self._database.write("UPDATE cards_reviews SET undo = NULL WHERE id = ?", newest - UNDO_STEPS)
        return {"leech": leech, "stopped": leech and after.suspended}

    def can_undo(self) -> bool:
        rows = self._database.read("SELECT undo FROM cards_reviews ORDER BY id DESC LIMIT 1")
        return bool(rows and rows[0]["undo"])

    def undo(self) -> dict[str, int]:
        """Take the last answer back, as if it had never been given. Return its card and deck."""
        with self._database.transaction():
            rows = self._database.read("SELECT * FROM cards_reviews ORDER BY id DESC LIMIT 1")
            if not rows or not rows[0]["undo"]:
                raise Problem("There is no answer to undo.")
            review, undo = rows[0], json.loads(rows[0]["undo"])
            row = self._row(review["card"])
            if row["revision"] != undo["revision"]:
                raise Problem("This card was changed after the answer, so the answer cannot be taken back.")
            self._store(row["id"], State.from_row(dict(zip(STATE_COLUMNS, undo["state"], strict=True))))
            for card_id, buried in undo.get("buried", ()):
                self._database.write(
                    "UPDATE cards_cards SET buried = ? WHERE id = ? AND buried = ?",
                    buried,
                    card_id,
                    undo["until"],
                )
            if "tags" in undo:
                self._database.write(
                    "UPDATE cards_notes SET tags = ? WHERE id = ?", undo["tags"], row["note"]
                )
            self._database.write("DELETE FROM cards_reviews WHERE id = ?", review["id"])
            self._allow_earlier(row["id"], undo["before"], row["revision"] + 1)
            return {"card": row["id"], "deck": row["deck"]}

    def _allow_earlier(self, card_id: int, expected: int, revision: int) -> None:
        """Let the answer before this one be taken back too, if the card did not change in between."""
        rows = self._database.read(
            "SELECT id, undo FROM cards_reviews WHERE card = ? AND undo IS NOT NULL ORDER BY id DESC LIMIT 1",
            card_id,
        )
        if rows and (undo := json.loads(rows[0]["undo"]))["revision"] == expected:
            undo["revision"] = revision
            self._database.write(
                "UPDATE cards_reviews SET undo = ? WHERE id = ?", json.dumps(undo), rows[0]["id"]
            )
