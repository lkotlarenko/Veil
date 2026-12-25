# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What an answer does to a card: its state, its next date and its memory.

A card is new, in learning (steps of minutes), in review (whole days) or in relearning after it was
forgotten. The same card, answer and moment always give the same result, so the times on the buttons
are exactly those that count.
"""

from __future__ import annotations

import random
import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from typing import Any

from veil.addons.cards import fsrs
from veil.addons.cards.fsrs import AGAIN, EASY, GOOD, HARD, Memory
from veil.core.errors import Problem
from veil.core.i18n import many, t

NEW, LEARNING, REVIEW, RELEARNING = 0, 1, 2, 3
MINUTE, DAY = 60.0, 86400.0
NEW_DAY = 4  # A study day begins at 4 in the morning, so that a late evening still counts.
MATURE = 21  # Days
MAX_STEPS = 10
_STEP = re.compile(r"(\d{1,5})\s*(m|h|d)?", re.IGNORECASE)
_UNITS = {"m": MINUTE, "h": 60 * MINUTE, "d": DAY}
# Cards that were learned together should not all come back on the same day.
_SPREAD = ((2.5, 7.0, 0.15), (7.0, 20.0, 0.1), (20.0, float("inf"), 0.05))


def day_of(moment: float) -> int:
    """Return the number of the study day, in the time zone of this computer."""
    return (datetime.fromtimestamp(moment) - timedelta(hours=NEW_DAY)).toordinal()


def start_of(day: int) -> float:
    """Return the moment at which a study day begins."""
    return datetime.combine(date.fromordinal(day), time(NEW_DAY)).timestamp()


def read_steps(value: object) -> tuple[float, ...]:
    """Read steps such as "1m 10m 1d". Return seconds."""
    parts = value.replace(",", " ").split() if isinstance(value, str) else None
    if parts is None or len(parts) > MAX_STEPS:
        raise Problem("Write the steps like this: 1m 10m 1d")
    steps = []
    for part in parts:
        found = _STEP.fullmatch(part)
        if not found or not 0 < int(found[1]) * _UNITS[(found[2] or "m").lower()] <= 30 * DAY:
            raise Problem("Write the steps like this: 1m 10m 1d. A step can take up to 30 days.")
        steps.append(int(found[1]) * _UNITS[(found[2] or "m").lower()])
    return tuple(steps)


@dataclass(frozen=True)
class Options:
    """How a deck is learned. A deck without its own options uses those of the deck above it."""

    new: int = 20
    reviews: int = 200
    retention: int = 90  # Percent
    steps: str = "1m 10m"
    again_steps: str = "10m"
    longest: int = fsrs.MAX_INTERVAL
    random_order: bool = False
    bury: bool = True
    leech: int = 8
    leech_stops: bool = False
    sound: bool = True

    @classmethod
    def read(cls, data: object) -> Options:
        """Check what a page or the database sent."""
        if not isinstance(data, Mapping) or set(data) - set(cls.__dataclass_fields__):
            raise Problem("Veil could not read these options.")
        base = cls()
        for name, value in data.items():
            if type(value) is not type(getattr(base, name)):
                raise Problem("Veil could not read these options.")
        found = replace(base, **data)
        for value, least, most, name in (
            (found.new, 0, 9999, t("New cards a day")),
            (found.reviews, 0, 9999, t("Reviews a day")),
            (found.retention, 70, 97, t("How much you want to remember")),
            (found.longest, 1, fsrs.MAX_INTERVAL, t("The longest pause")),
            (found.leech, 0, 99, t("Difficult cards")),
        ):
            if not least <= value <= most:
                raise Problem(
                    t("“{name}” must be between {least} and {most}.", name=name, least=least, most=most)
                )
        read_steps(found.steps)
        read_steps(found.again_steps)
        return found


@dataclass(frozen=True)
class State:
    """Everything about a card that an answer can change."""

    state: int = NEW
    due: float = 0.0  # A moment. Reviews are due from the beginning of a study day.
    step: int = 0
    days: int = 0  # The present pause of a review.
    memory: Memory | None = None
    last: float | None = None
    reps: int = 0
    lapses: int = 0
    suspended: bool = False
    buried: float = 0.0  # Until this moment.

    def row(self) -> tuple[Any, ...]:
        """The columns of ``STATE_COLUMNS``."""
        memory = self.memory
        return (
            self.state, self.due, self.step, self.days, memory and memory.stability, memory and memory.difficulty,
            self.last, self.reps, self.lapses, int(self.suspended), self.buried,
        )  # fmt: skip

    @classmethod
    def from_row(cls, row: Any) -> State:
        known = row["stability"] is not None and row["difficulty"] is not None
        return cls(
            row["state"], row["due"], row["step"], row["days"],
            Memory(row["stability"], row["difficulty"]) if known else None,
            row["last"], row["reps"], row["lapses"], bool(row["suspended"]), row["buried"],
        )  # fmt: skip


STATE_COLUMNS = (
    "state", "due", "step", "days", "stability", "difficulty", "last", "reps", "lapses", "suspended", "buried",
)  # fmt: skip


@dataclass(frozen=True)
class Scheduler:
    options: Options
    now: float
    seed: int = 0  # Differs from card to card.
    _today: int = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_today", day_of(self.now))

    def answer(self, card: State, rating: int) -> State:
        """Return the card after an answer."""
        gap = max(0, self._today - day_of(card.last)) if card.last is not None else 0
        memory = fsrs.first(rating) if card.memory is None else fsrs.after(card.memory, rating, gap)
        card = replace(card, memory=memory, last=self.now, reps=card.reps + 1, buried=0.0)
        if card.state == REVIEW:
            if rating != AGAIN:
                return self._review(card)
            card = replace(card, lapses=card.lapses + 1)
            steps = read_steps(self.options.again_steps)
            if not steps:
                return self._review(card)
            return replace(card, state=RELEARNING, step=0, days=0, due=self.now + steps[0])
        steps = read_steps(self.options.steps if card.state in {NEW, LEARNING} else self.options.again_steps)
        state = LEARNING if card.state == NEW else card.state
        step = min(card.step, max(0, len(steps) - 1))
        if not steps or rating == EASY or (rating == GOOD and step + 1 >= len(steps)):
            return self._review(card)
        if rating == AGAIN:
            step, wait = 0, steps[0]
        elif rating == GOOD:
            step, wait = step + 1, steps[step + 1]
        elif step > 0:
            wait = steps[step]
        else:  # Hard at the first step lies between "Again" and "Good".
            wait = (steps[0] + steps[1]) / 2 if len(steps) > 1 else min(steps[0] * 1.5, steps[0] + DAY)
        return replace(card, state=state, step=step, days=0, due=self.now + wait)

    def _review(self, card: State) -> State:
        days = self._days(card)
        return replace(card, state=REVIEW, step=0, days=days, due=start_of(self._today + days))

    def _days(self, card: State) -> int:
        assert card.memory is not None  # noqa: S101 - it was just answered
        options = self.options
        days = fsrs.interval(card.memory.stability, options.retention / 100, options.longest)
        if days < 2.5:
            return days
        spread = 1.0 + sum(part * max(0.0, min(days, to) - since) for since, to, part in _SPREAD)
        low, high = max(2, round(days - spread)), min(round(days + spread), options.longest)
        # The same chance for all four answers, so that a better one never gives a shorter pause.
        chosen = random.Random(f"{self.seed} {card.reps}").random()  # noqa: S311 - no secret
        return min(max(low, 1) + int(chosen * (max(high, low) - low + 1)), options.longest)

    def previews(self, card: State) -> list[str]:
        """Say for each rating when the card would come back."""
        return [self.wait_text(self.answer(card, rating)) for rating in fsrs.RATINGS]

    def wait_text(self, card: State) -> str:
        if card.state == REVIEW:
            return days_text(card.days)
        seconds = card.due - self.now
        if seconds < 60 * MINUTE:
            return f"{max(1, round(seconds / MINUTE))} min"
        return f"{round(seconds / 3600)} h" if seconds < DAY else days_text(round(seconds / DAY))

    def is_leech(self, before: State, after: State) -> bool:
        """Tell whether a card was forgotten so often that it needs a better wording."""
        limit = self.options.leech
        if not limit or after.lapses <= before.lapses or after.lapses < limit:
            return False
        return (after.lapses - limit) % max(limit // 2, 1) == 0


def days_text(days: int) -> str:
    if days < 30:
        return many(days, "{n} day", "{n} days")
    if days < 365:
        return many(round(days / 30.4, 1), "{n} month", "{n} months")
    return many(round(days / 365, 1), "{n} year", "{n} years")


__all__ = ["AGAIN", "EASY", "GOOD", "HARD", "Options", "Scheduler", "State", "day_of", "start_of"]
