# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Receives a backup that the owner uploads."""

from __future__ import annotations

import os
import secrets as random
from pathlib import Path
from typing import Any

from veil.core.errors import Problem
from veil.core.filing import has_room
from veil.core.i18n import N
from veil.security.files import private_folder
from veil.security.paths import new_file_flags

ENDING = ".veilbackup"
MAX_FILE = 256 * 1024**3
NO_SPACE = N("The computer with Veil does not have enough free disk space.")


class Arriving:
    """A backup that the owner uploads. It replaces the one before."""

    def __init__(self, path: Path, length: int) -> None:
        if not 0 < length <= MAX_FILE:
            raise Problem("This is not a backup of Veil.")
        if not has_room(private_folder(path.parent), length):
            raise Problem(NO_SPACE, status=507)
        self._path, self._left = path, length
        self._part = path.with_name(f"{random.token_hex(8)}.part")
        self._file = os.fdopen(os.open(self._part, new_file_flags(), 0o600), "wb")

    def write(self, data: bytes) -> None:
        self._left -= len(data)
        if self._left < 0:
            raise Problem("The file is larger than announced.")
        self._file.write(data)

    def finish(self) -> dict[str, Any]:
        self._file.close()
        if self._left:
            raise Problem("The file did not arrive completely. Please try again.")
        self._part.replace(self._path)
        return {}

    def close(self) -> None:
        self._file.close()
        self._part.unlink(missing_ok=True)
