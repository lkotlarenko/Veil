# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which graphics cards can help a language model, and how much fits where."""

from __future__ import annotations

import os
import re
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from veil.core.binaries import Binaries
from veil.core.binary_catalog import GRAPHICS, PACKAGES
from veil.core.errors import Problem
from veil.core.governor import Governor
from veil.core.letters import visible
from veil.core.process import ProcessError, run
from veil.core.settings import Settings

PATIENCE = 30.0
MEGA = 1024**2
ROOM = 1.15  # A model needs a little more than its file has.
LENGTHS = (32768, 16384, 8192, 4096)  # How much of a chat a model can remember, in pieces of words.
# What a model needs for each piece of a word, if its file does not say so.
USUAL_EACH = 128 * 1024
ALL = -1  # Every layer, also if Veil believes that they do not fit.
_CARD = re.compile(rb"^\s+([A-Za-z]+\d+): (.+) \((\d+) MiB, (\d+) MiB free\)\s*$", re.MULTILINE)
PROGRAM, PART, LIBRARY = "llama-server", "ggml-vulkan", "llama"
FRESH = 600.0  # For so long, Veil remembers that there is no graphics card. How much of one is free is asked each time.
# How much of a model goes to the card: what fits, everything, a part that somebody chose, or nothing.
AUTO, FULL, SHARE, OFF = "auto", "full", "part", "off"
POWERS = (AUTO, FULL, SHARE)  # Nothing is a switch of its own, which is also in the settings of Veil.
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


def kind_of(card_id: str) -> str:
    """What llama.cpp speaks with a card, such as "Vulkan" for "Vulkan0"."""
    name = card_id.rstrip("0123456789")
    return {"MTL": "Metal"}.get(name, name)


def may_have_card() -> bool:
    """Whether it is worth fetching the part for graphics cards. This only looks at files and costs nothing."""
    if sys.platform == "win32":
        return (Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "vulkan-1.dll").is_file()
    return sys.platform == "linux" and any(Path("/dev/dri").glob("renderD*"))


@dataclass(frozen=True)
class Help:
    """What a program of llama.cpp needs to use a card for one piece of work."""

    options: tuple[str, ...]
    environment: Mapping[str, str]


class Graphics:
    """The graphics cards of this computer, for everything that runs in llama.cpp. All methods may be called by any thread."""

    def __init__(self, binaries: Binaries, settings: Settings, governor: Governor) -> None:
        self._binaries, self._settings, self._governor = binaries, settings, governor
        self._none_since: float | None = None

    @property
    def extra(self) -> Path | None:
        """The part for graphics cards. A Mac has it in llama.cpp itself."""
        return self._binaries.find(PART)

    @property
    def maybe(self) -> bool:
        """Whether the part for graphics cards may be worth its download here."""
        return may_have_card()

    def environment(self) -> dict[str, str]:
        extra = self.extra
        return {"GGML_BACKEND_PATH": str(extra)} if extra else {}

    def all(self) -> list[Card]:
        """Every card that may help, the one with the most free memory first."""
        program = self._binaries.find(PROGRAM)
        if program is None or (self._none_since is not None and time.monotonic() - self._none_since < FRESH):
            return []
        found = sorted(cards(program, self.environment()), key=lambda card: -card.free)
        self._none_since = None if found else time.monotonic()
        return found

    def usable(self) -> list[Card]:
        """The same, with the card that the owner chose first. Nothing if only the processor shall work."""
        if not self._settings.get("model_cards"):
            return []
        chosen = self._settings.get("model_card")
        return sorted(self.all(), key=lambda card: card.id != chosen)

    def forget(self) -> None:
        """Something was set up, so there may be more now."""
        self._none_since = None

    def power(self) -> dict[str, object]:
        mode = self._settings.get("model_power") if self._settings.get("model_cards") else OFF
        return {"mode": mode, "share": self._settings.get("model_share"), "card": self._settings.get("model_card")}  # fmt: skip

    def choose(self, mode: object, share: object, card: object) -> None:
        if mode not in {*POWERS, OFF}:
            raise Problem("Veil could not read this choice.")
        if type(share) is not int or not isinstance(card, str):
            raise Problem("Veil could not read this choice.")
        values = {"model_cards": mode != OFF, "model_share": share, "model_card": card, **({"model_power": mode} if mode != OFF else {})}  # fmt: skip
        for name, value in values.items():
            self._settings.set(name, value)

    def layers_for(self, layers: int) -> int | None:
        """How many layers of a model go to the card. None leaves that to llama.cpp, and a number below 0 means all."""
        mode = self._settings.get("model_power")
        if mode == FULL:
            return ALL
        if mode == SHARE and layers:
            return max(1, round(layers * int(self._settings.get("model_share")) / 100))
        return None

    def goes_with(self, wanted: Sequence[str]) -> Sequence[str]:
        """Whoever fetches llama.cpp or a model on a computer with a card gets the part for it as well."""
        ours = any(package.id in wanted and LIBRARY in (package.id, package.part_of) for package in PACKAGES)
        return (GRAPHICS.id,) if ours and self._settings.get("model_cards") and may_have_card() else ()

    def help_for(self, memory: int) -> Help | None:
        """A card for work in the background, such as describing pictures: only if nobody else needs it and everything fits."""
        if self._governor.look().busy:
            return None
        card = next(iter(self.usable()), None)
        if card is None or memory * ROOM > card.free:
            return None
        return Help(("--device", card.id), self.environment())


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

    def layers(self, size: int, each: int, length: int, wanted: int | None, of: int) -> int | None:
        """How many layers really go to the card. Too many would push everything else out of the memory of the computer,
        because a driver does not refuse what does not fit. Then llama.cpp finds a number that does."""
        if wanted is None or wanted == 0:
            return wanted
        share = 1.0 if wanted == ALL or not of else min(1.0, wanted / of)
        return wanted if (size * ROOM + length * (each or USUAL_EACH)) * share <= self.card else None

    def holds(self, size: int, each: int, length: int) -> bool:
        """Whether a model and a chat of this length fit into everything that is free."""
        if self.computer is None:
            return True
        return size * ROOM + length * (each or USUAL_EACH) <= self.card + self.computer

    def length(self, size: int, each: int, most: int) -> int:
        """How long a chat may become, so that everything still fits."""
        best = most or LENGTHS[0]
        there = self.card if self.card and size * ROOM < self.card else self.card + (self.computer or 0)
        for length in LENGTHS:
            if length <= best and size * ROOM + length * (each or USUAL_EACH) <= there:
                return length
        return min(LENGTHS[-1], best)
