# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What can be measured, and checks of everything that a page or a file says before it gets into the tables."""

from __future__ import annotations

import math
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from veil.core.errors import Problem
from veil.core.i18n import N, number_text, t
from veil.core.times import read_time

UNREADABLE = N("Veil could not read this request.")
GONE = N("This is not there any more.")
WATER, WEIGHT, PRESSURE = "water", "weight", "pressure"
SLEEP, MOOD, ENERGY = "sleep", "mood", "energy"
COLOURS = ("blue", "teal", "green", "yellow", "orange", "red", "pink", "purple", "gray")
ICONS = (
    "heart", "star", "sun", "moon", "flame", "leaf", "coffee", "glass-water", "cup-soda", "milk", "beer", "wine", "cigarette-off", "smartphone",
    "gamepad-2", "candy", "footprints", "dumbbell", "bike", "book-open", "brain", "smile", "pill", "shower-head", "bed", "apple", "salad", "target",
)  # fmt: skip


@dataclass(frozen=True)
class Metric:
    """Something to measure. ``low`` and ``high`` are what can be true at all, and say nothing about what is healthy."""

    label: str
    unit: str
    low: float
    high: float
    digits: int
    icon: str


# Many times a day.
METRICS = {
    WATER: Metric(N("Water"), "ml", 1, 5000, 0, "glass-water"),
    WEIGHT: Metric(N("Weight"), "kg", 0.2, 700, 2, "scale"),
    "fat": Metric(N("Body fat"), "%", 1, 90, 1, "percent"),
    "waist": Metric(N("Waist"), "cm", 10, 400, 1, "ruler"),
    "hip": Metric(N("Hips"), "cm", 10, 400, 1, "ruler"),
    "chest": Metric(N("Chest"), "cm", 10, 400, 1, "ruler"),
    "height": Metric(N("Height"), "cm", 20, 280, 1, "move-vertical"),
    "pulse": Metric(N("Resting pulse"), "/min", 20, 250, 0, "heart-pulse"),
    PRESSURE: Metric(N("Blood pressure"), "mmHg", 40, 300, 0, "activity"),
}
# Once a day. Mood and energy go from 1 to 5.
MARKS = {
    SLEEP: Metric(N("Sleep"), "h", 0, 24, 2, "moon"),
    MOOD: Metric(N("Mood"), "", 1, 5, 0, "smile"),
    ENERGY: Metric(N("Energy"), "", 1, 5, 0, "zap"),
}
SCALE, NUMBER, YES = "scale", "number", "yes"
KINDS = (SCALE, NUMBER, YES)


def key(value: object) -> int:
    """A number of the database. Anything else is 0, which nothing has."""
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) < 16:
        return int(value)
    return value if type(value) is int and 0 < value < 10**15 else 0


def line(value: object, most: int, wanted: str = "") -> str:
    """One line of text. ``wanted`` is the problem if there is none."""
    text = " ".join("".join(sign for sign in value if sign.isprintable() or sign.isspace()).split())[:most].strip() if isinstance(value, str) else ""  # fmt: skip
    if wanted and not text:
        raise Problem(wanted)
    return text


def words(value: object, most: int) -> str:
    return "".join(sign for sign in value if sign.isprintable() or sign == "\n").strip()[:most] if isinstance(value, str) else ""  # fmt: skip


def one_of(value: Any, known: Collection[str]) -> str:
    if not isinstance(value, str) or value not in known:
        raise Problem(UNREADABLE)
    return value


def number(value: object, metric: Metric) -> float:
    """A number that can be true. It is rounded to what makes sense for it."""
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise Problem("Enter a number.")
    if not metric.low <= value <= metric.high:
        raise Problem(t("{what} has to be between {low} and {high} {unit}.", what=metric.label, low=number_text(metric.low), high=number_text(metric.high), unit=metric.unit).replace(" .", "."))  # fmt: skip
    return round(float(value), metric.digits)


def day_of(value: object, today: date | None = None) -> date:
    """A day of the past or today. Without ``today``, any day will do."""
    try:
        day = date.fromisoformat(value if isinstance(value, str) and len(value) == 10 else "")
    except ValueError:
        raise Problem("Choose a day.") from None
    if not 1900 <= day.year <= 2200:
        raise Problem("Choose a day.")
    if today is not None and day > today:
        raise Problem("Choose a day that is not in the future.")
    return day


def time_of(value: object) -> str:
    if not isinstance(value, str) or read_time(value) is None:
        raise Problem("Choose a time such as 8:00.")
    return value


def moment_of(value: object, now: datetime) -> datetime:
    """A moment of the past, such as 2026-03-09T08:30."""
    try:
        moment = datetime.fromisoformat(value if isinstance(value, str) and len(value) == 16 else "")
    except ValueError:
        raise Problem("Choose a day and a time.") from None
    if moment.tzinfo is not None or moment.year < 1900:
        raise Problem("Choose a day and a time.")
    if moment > now:
        raise Problem("Choose a time that is not in the future.")
    return moment


def wall(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M")
