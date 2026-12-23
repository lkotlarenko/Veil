# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""FSRS 6: how well a card is remembered, and when it should come back.

The memory of a card has two numbers. ``stability`` is the number of days after which it is
still remembered with a chance of 90 %. ``difficulty`` goes from 1 to 10. The formulas and
weights are those of the Open Spaced Repetition project, see
https://github.com/open-spaced-repetition/awesome-fsrs/wiki/The-Algorithm.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

AGAIN, HARD, GOOD, EASY = RATINGS = (1, 2, 3, 4)
WEIGHTS = (
    0.212, 1.2931, 2.3065, 8.2956, 6.4133, 0.8334, 3.0194, 0.001, 1.8722, 0.1666, 0.796,
    1.4835, 0.0614, 0.2629, 1.6483, 0.6014, 1.8729, 0.5425, 0.0912, 0.0658, 0.1542,
)  # fmt: skip
MIN_STABILITY = 0.001
MAX_STABILITY = 36500.0
MAX_INTERVAL = 36500
_DECAY = -WEIGHTS[20]
_FACTOR = 0.9 ** (1 / _DECAY) - 1


@dataclass(frozen=True)
class Memory:
    stability: float
    difficulty: float


def _between(value: float, low: float, high: float) -> float:
    return min(max(value, low), high)


def _start_difficulty(rating: int) -> float:
    return WEIGHTS[4] - math.exp(WEIGHTS[5] * (rating - 1)) + 1


def first(rating: int) -> Memory:
    """Return the memory after a card was answered for the first time."""
    return Memory(max(WEIGHTS[rating - 1], MIN_STABILITY), _between(_start_difficulty(rating), 1.0, 10.0))


def retrievability(memory: Memory, days: float) -> float:
    """Return the chance that a card is still remembered after so many days."""
    return float((1 + _FACTOR * max(0.0, days) / memory.stability) ** _DECAY)


def _next_difficulty(difficulty: float, rating: int) -> float:
    change = -WEIGHTS[6] * (rating - 3)
    damped = difficulty + (10.0 - difficulty) * change / 9.0
    return _between(WEIGHTS[7] * _start_difficulty(EASY) + (1 - WEIGHTS[7]) * damped, 1.0, 10.0)


def _same_day(stability: float, rating: int) -> float:
    growth = math.exp(WEIGHTS[17] * (rating - 3 + WEIGHTS[18])) * stability ** -WEIGHTS[19]
    return stability * (growth if rating == AGAIN else max(growth, 1.0))


def _forgotten(memory: Memory, chance: float) -> float:
    s, d = memory.stability, memory.difficulty
    left = (
        WEIGHTS[11] * d ** -WEIGHTS[12] * ((s + 1) ** WEIGHTS[13] - 1) * math.exp(WEIGHTS[14] * (1 - chance))
    )
    return float(min(left, s / math.exp(WEIGHTS[17] * WEIGHTS[18])))


def _remembered(memory: Memory, chance: float, rating: int) -> float:
    s, d = memory.stability, memory.difficulty
    growth = (
        math.exp(WEIGHTS[8]) * (11 - d) * s ** -WEIGHTS[9] * (math.exp(WEIGHTS[10] * (1 - chance)) - 1)
        * (WEIGHTS[15] if rating == HARD else 1.0) * (WEIGHTS[16] if rating == EASY else 1.0)
    )  # fmt: skip
    return float(s * (1 + growth))


def after(memory: Memory, rating: int, days: int) -> Memory:
    """Return the memory after an answer. ``days`` have passed since the last one."""
    if days < 1:
        stability = _same_day(memory.stability, rating)
    else:
        chance = retrievability(memory, days)
        stability = _forgotten(memory, chance) if rating == AGAIN else _remembered(memory, chance, rating)
    return Memory(
        _between(stability, MIN_STABILITY, MAX_STABILITY), _next_difficulty(memory.difficulty, rating)
    )


def interval(stability: float, retention: float, longest: int = MAX_INTERVAL) -> int:
    """Return after how many days a card is remembered with a chance of ``retention``."""
    days = stability / _FACTOR * (retention ** (1 / _DECAY) - 1)
    return int(_between(round(days), 1, min(longest, MAX_INTERVAL)))


def from_old_schedule(days: float, ease: float, retention: float = 0.9) -> Memory:
    """Guess the memory of a card that was learned with the older method of Anki (SM-2)."""
    stability = _between(
        max(days, 0.1) * _FACTOR / (retention ** (1 / _DECAY) - 1), MIN_STABILITY, MAX_STABILITY
    )
    growth = math.exp(WEIGHTS[8]) * stability ** -WEIGHTS[9] * (math.exp(WEIGHTS[10] * (1 - retention)) - 1)
    return Memory(stability, _between(11.0 - (_between(ease, 1.3, 10.0) - 1.0) / growth, 1.0, 10.0))
