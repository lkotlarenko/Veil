# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pictures and sounds that a browser sends to an addon. Each lies in a private folder until the addon has read it."""

from __future__ import annotations

import os
import secrets
import shutil
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.jobs import DISK_RESERVE
from veil.security.files import private_folder
from veil.security.paths import new_file_flags

MAX_PHOTO = 60 * 1000**2
MAX_ARRIVING = 4


class Arrivals:
    """How many files may arrive at the same time, and where. What an earlier start left behind is removed.

    ``what`` is the word for one of them in a message, and ``most`` how large it can be instead of ``MAX_PHOTO``.
    """

    def __init__(self, folder: Path, count: int = MAX_ARRIVING, *, what: str = "picture", most: int = 0) -> None:  # fmt: skip
        self.what, self.most = what, most
        self.folder = private_folder(folder)
        self._free = threading.BoundedSemaphore(count)
        for old in self.folder.iterdir():
            old.unlink(missing_ok=True)

    def check_room(self, size: int) -> None:
        if shutil.disk_usage(self.folder).free - 2 * size < DISK_RESERVE:
            raise Problem("There is not enough free disk space.", status=507)

    def take_place(self) -> None:
        if not self._free.acquire(blocking=False):
            raise Problem(t("Veil is busy with other {what}s. Please try again.", what=self.what), status=503)

    def leave_place(self) -> None:
        self._free.release()

    def receive(self, length: int, done: Callable[[Path], dict[str, Any]]) -> Arrival:
        """``done`` gets the complete file. It is deleted afterwards, unless ``done`` moved it."""
        return Arrival(self, length, done)


class Arrival:
    """A file that is being sent."""

    def __init__(self, arrivals: Arrivals, length: int, done: Callable[[Path], dict[str, Any]]) -> None:
        most = arrivals.most or MAX_PHOTO
        if not 0 < length <= most:
            raise Problem(
                t("This {what} is larger than {most} MB.", what=arrivals.what, most=most // 1000**2),
                status=413,
            )
        arrivals.take_place()
        self._arrivals, self._done, self._left = arrivals, done, length
        self._path = arrivals.folder / secrets.token_hex(16)
        try:
            arrivals.check_room(length)
            self._file = os.fdopen(os.open(self._path, new_file_flags(), 0o600), "wb")
        except BaseException:
            arrivals.leave_place()
            raise

    def write(self, data: bytes) -> None:
        self._left -= len(data)
        if self._left < 0:
            raise Problem("The file is larger than announced.", status=413)
        self._file.write(data)

    def finish(self) -> dict[str, Any]:
        self._file.close()
        if self._left:
            raise Problem(
                t("The {what} did not arrive completely. Please try again.", what=self._arrivals.what)
            )
        return self._done(self._path)

    def close(self) -> None:
        self._file.close()
        self._path.unlink(missing_ok=True)
        self._arrivals.leave_place()
