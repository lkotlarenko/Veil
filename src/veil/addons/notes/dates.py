# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finds the days that somebody wrote into a note, such as 2026-03-31 or 2026-03-31 14:30.

Only this way of writing is understood, because 3/4 means one day here and another one there. A button in a note writes it.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date

from veil.addons.notes.texts import excerpt

MAX_LINE = 2000  # Nobody writes a day behind so much text in one line.
MAX_DATES = 500  # Of one note.
_DAY = re.compile(
    r"(?<![\w./-])@?(\d{4}-\d\d-\d\d)(?:(?: |, |T)([01]?\d|2[0-3]):([0-5]\d))?(?![\w/-])", re.ASCII
)
_TASK = re.compile(r"[ \t]*[-*+][ \t]+\[([ xX])\][ \t]")
_LOOSE = re.compile(r"\(\s*\)|\s+(?=[,.;:!?)])|[\s,;:–-]+$|^[\s,;:–-]+")


@dataclass(frozen=True)
class Written:
    """A day in a note. ``task`` tells that it stands in a line to tick off."""

    day: date
    time: str
    text: str
    task: bool
    done: bool


def _of_line(text: str) -> Iterator[tuple[date, str]]:
    for match in _DAY.finditer(text):
        try:
            day = date.fromisoformat(match[1])
        except ValueError:
            continue
        yield day, f"{int(match[2]):02}:{match[3]}" if match[2] else ""


def _rest(text: str) -> str:
    """A line without its days."""
    return _LOOSE.sub("", _DAY.sub("", excerpt(text))).strip()


def written(title: str, body: str) -> Iterator[Written]:
    """Every day of a note, once for each line."""
    left = MAX_DATES
    for number, line in enumerate((title, *body.split("\n"))):
        if len(line) > MAX_LINE or "-" not in line:
            continue
        task = _TASK.match(line) if number else None
        for day, time in dict.fromkeys(_of_line(line)):
            left -= 1
            if left < 0:
                return
            yield Written(day, time, _rest(line), bool(task), bool(task and task[1] != " "))
