# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A file on its way from a device to this computer."""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from io import FileIO
from typing import TYPE_CHECKING, Any

from veil.core.errors import Problem

if TYPE_CHECKING:
    from veil.addons.drop.store import DropStore


@dataclass
class Arrival:
    """An upload that is not complete."""

    id: str
    size: int
    seen: float
    received: int = 0
    turn: int = 0  # Only the newest request may write. An older one may still hang in a dead connection.


class Part:
    """A part of a file while it arrives. It only counts once it is complete and undamaged."""

    def __init__(self, store: DropStore, arrival: Arrival, length: int, checksum: str, file: FileIO) -> None:
        self._store = store
        self._checksum = checksum
        self._hash = hashlib.sha256()
        self.arrival = arrival
        self.turn = arrival.turn
        self.length = length
        self.file = file
        self.written = 0

    def write(self, data: bytes) -> None:
        self._store.write(self, data)
        self._hash.update(data)

    def finish(self) -> dict[str, Any]:
        if self._hash.hexdigest() != self._checksum:
            raise Problem("A part of the file was damaged on its way.", status=422, code="damaged")
        os.fsync(self.file.fileno())
        return {"sent": self._store.accept(self)}

    def close(self) -> None:
        self.file.close()
        self._store.tidy()  # Windows can only delete a file of a failed upload now.


def wrong_place() -> Problem:
    return Problem("The upload continues at another place.", status=409, code="offset")


def too_long() -> Problem:
    return Problem("The file is larger than announced.", status=413)
