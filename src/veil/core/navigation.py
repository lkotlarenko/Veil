# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which addons are in the navigation bar, and in which order.

People can fix the order, sort the addons by name, or let the ones that they use most come first. Only then does Veil count how often an
addon is opened. A count fades: after two weeks it is worth half. It never leaves this computer.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable, Sequence
from typing import Any

from veil.core.database import Database, Migration
from veil.core.errors import Problem

MIGRATIONS: tuple[Migration, ...] = (
    (
        "CREATE TABLE navigation (only INTEGER PRIMARY KEY CHECK (only = 1), choices TEXT NOT NULL)",
        "CREATE TABLE navigation_use (addon TEXT PRIMARY KEY, score REAL NOT NULL, at REAL NOT NULL) WITHOUT ROWID",
    ),
)
FIXED, SMART = "fixed", "smart"
NAME = "name"  # Pages sort it, because they know the language and its alphabet.
MODES = (FIXED, SMART, NAME)
HALF_LIFE = 14 * 86400.0
PAUSE = 60.0  # Going back and forth between two addons counts once a minute.
MAX_KNOWN = 500
LISTS = ("order", "hidden", "pinned")
WANTED = "wanted"  # Addons that usually are not in the bar, and that somebody put there.


class Navigation:
    """All methods may be called by any thread. ``known`` returns the ids of all addons in their usual order."""

    def __init__(
        self, database: Database, known: Callable[[], Sequence[str]], clock: Callable[[], float] = time.time,
        aside: Callable[[], Sequence[str]] = tuple,
    ) -> None:  # fmt: skip
        self._database = database
        self._aside = aside  # Those that stay out of the bar until somebody wants them there.
        self._known = known
        self._clock = clock
        self._lock = threading.Lock()

    def _choices(self) -> dict[str, Any]:
        rows = self._database.read("SELECT choices FROM navigation")
        try:
            saved = json.loads(rows[0]["choices"]) if rows else {}
        except (ValueError, RecursionError):
            saved = {}
        # They may come from a backup that somebody else made, so they are not trusted either.
        kept = saved if isinstance(saved, dict) else {}
        return {
            "mode": next((mode for mode in MODES if mode == kept.get("mode")), FIXED),
            **{name: kept[name] if _is_list(kept.get(name)) else [] for name in (*LISTS, WANTED)},
        }

    def public(self) -> dict[str, Any]:
        """Return the choices with every addon in ``order``, as the bar shows them."""
        choices = self._choices()
        known, aside = self._known(), self._aside()
        order = place_new(choices["order"], known)
        pinned = [name for name in choices["pinned"] if name in known]
        if choices["mode"] == SMART:
            scores = self._scores()
            rest = [name for name in order if name not in pinned]
            order = [*pinned, *sorted(rest, key=lambda name: -scores.get(name, 0.0))]
        return {
            "mode": choices["mode"], "order": order, "pinned": pinned,
            "hidden": [name for name in known if name in choices["hidden"] or (name in aside and name not in choices[WANTED])],
        }  # fmt: skip

    def change(self, wanted: dict[str, Any]) -> None:
        """Change some of the choices. Lists have the ids of addons."""
        changes: dict[str, Any] = {}
        if "mode" in wanted:
            if wanted["mode"] not in MODES:
                raise Problem("Choose one of the orders.")
            changes["mode"] = wanted["mode"]
        known = set(self._known())
        for name in LISTS:
            if name in wanted:
                value = wanted[name]
                if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
                    raise Problem("Veil could not read this request.")
                if not _is_list(value) or not known.issuperset(value):
                    raise Problem("The addons have changed. Please try again.", status=409)
                changes[name] = value
        if "hidden" in changes:
            changes[WANTED] = [name for name in self._aside() if name not in changes["hidden"]]
        if not changes:
            raise Problem("There is nothing to change.")
        with self._lock, self._database.transaction():
            choices = {**self._choices(), **changes}
            self._database.write(
                "INSERT INTO navigation (only, choices) VALUES (1, ?) ON CONFLICT (only) DO UPDATE SET choices = excluded.choices",
                json.dumps(choices),
            )
            if choices["mode"] != SMART:
                self._database.write("DELETE FROM navigation_use")

    # --- How often addons are used ---

    def _scores(self) -> dict[str, float]:
        now = self._clock()
        return {
            row["addon"]: _faded(row["score"], now, row["at"])
            for row in self._database.read("SELECT addon, score, at FROM navigation_use")
        }

    def opened(self, addon: str) -> None:
        """Count that somebody opened an addon, if the order depends on it."""
        if addon not in self._known():
            raise Problem("This addon no longer exists.", status=404)
        with self._lock:
            if self._choices()["mode"] != SMART:
                return
            now = self._clock()
            rows = self._database.read("SELECT score, at FROM navigation_use WHERE addon = ?", addon)
            last = rows[0]["at"] if rows else None
            if isinstance(last, float | int) and 0 <= now - last < PAUSE:
                return
            score = 1 + (_faded(rows[0]["score"], now, last) if rows else 0)
            self._database.write(
                "INSERT INTO navigation_use (addon, score, at) VALUES (?, ?, ?)"
                " ON CONFLICT (addon) DO UPDATE SET score = excluded.score, at = excluded.at",
                addon, score, now,
            )  # fmt: skip

    def forget_use(self) -> None:
        self._database.write("DELETE FROM navigation_use")


def _is_list(value: object) -> bool:
    return (
        isinstance(value, list) and len(value) <= MAX_KNOWN and all(isinstance(item, str) for item in value)
        and len(set(value)) == len(value)
    )  # fmt: skip


def _faded(score: object, now: float, at: object) -> float:
    """A clock that was set back must not make a count larger. Neither may a strange backup."""
    if not isinstance(score, float | int) or not isinstance(at, float | int) or not 0 <= score < 1e9:
        return 0.0
    return float(score * 0.5 ** (max(0.0, now - at) / HALF_LIFE))


def place_new(order: Sequence[str], known: Sequence[str]) -> list[str]:
    """Put addons that the order does not have yet behind the one that usually comes before them."""
    result = [name for name in order if name in known]
    before = ""
    for name in known:
        if name not in result:
            result.insert(result.index(before) + 1 if before else 0, name)
        before = name
    return result
