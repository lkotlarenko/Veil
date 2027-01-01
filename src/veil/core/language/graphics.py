# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which graphics cards can help a language model, and how much fits where."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from veil.core.letters import visible
from veil.core.process import ProcessError, run

PATIENCE = 30.0
MEGA = 1024**2
ROOM = 1.15  # A model needs a little more than its file has.
LENGTHS = (32768, 16384, 8192, 4096)  # How much of a chat a model can remember, in pieces of words.
# What a model needs for each piece of a word, if its file does not say so.
USUAL_EACH = 128 * 1024
_CARD = re.compile(rb"^\s+([A-Za-z]+\d+): (.+) \((\d+) MiB, (\d+) MiB free\)\s*$", re.MULTILINE)
CARD, BOTH, MEMORY, NOWHERE = "card", "both", "memory", "no"  # Where a model fits.


@dataclass(frozen=True)
class Card:
    id: str  # What llama.cpp calls it, such as "Vulkan0".
    name: str
    size: int
    free: int


def cards_in(answer: bytes) -> list[Card]:
    return [
        Card(match[1].decode("ascii"), visible(re.sub(r" \([^()]*\)$", "", match[2].decode("utf-8", "replace")), 80),
             int(match[3]) * MEGA, int(match[4]) * MEGA)
        for match in _CARD.finditer(answer)
    ]  # fmt: skip


def cards(program: Path, environment: Mapping[str, str]) -> list[Card]:
    """Ask llama.cpp for the cards that it can use. A computer without one, or with an old driver, has none."""
    try:
        result = run(program, ["--list-devices"], timeout=PATIENCE, environment=environment)
    except (ProcessError, ValueError):
        return []
    return cards_in(result.output + b"\n" + result.errors) if result.code == 0 else []


@dataclass(frozen=True)
class Space:
    """The memory that a model could use now."""

    computer: int | None
    card: int = 0

    def place(self, size: int) -> str:
        """Where a model of this size works: on the card, on both, only in the memory, or nowhere."""
        need = int(size * ROOM)
        if self.card and need <= self.card:
            return CARD
        if self.computer is None or need <= self.computer:
            return BOTH if self.card else MEMORY
        return BOTH if self.card and need <= self.card + self.computer else NOWHERE

    def length(self, size: int, each: int, most: int) -> int:
        """How long a chat may become, so that everything still fits."""
        best = most or LENGTHS[0]
        there = self.card if self.card and size * ROOM < self.card else self.card + (self.computer or 0)
        for length in LENGTHS:
            if length <= best and size * ROOM + length * (each or USUAL_EACH) <= there:
                return length
        return min(LENGTHS[-1], best)
