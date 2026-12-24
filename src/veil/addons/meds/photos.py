# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""One photo for each medicine, such as of its box. The chosen file is read by a separate process and written again, small."""

from __future__ import annotations

import re
import secrets
import threading
from pathlib import Path

from veil.addons.meds.cabinet import Cabinet
from veil.core.errors import Problem
from veil.core.filing import has_room
from veil.core.media.pictures import ask_for_picture
from veil.core.workers import WorkerPool
from veil.security.files import private_folder, write_private

EDGE = 1000
ENDING = ".webp"
_NAME = re.compile(r"[0-9a-f]{32}")


class Photos:
    def __init__(self, folder: Path, cabinet: Cabinet, workers: WorkerPool) -> None:
        self._folder = private_folder(folder)
        self._cabinet = cabinet
        self._workers = workers
        self._lock = threading.Lock()
        self.tidy()

    def tidy(self) -> None:
        """Delete what an interrupted change left behind."""
        known = self._cabinet.photos()
        for file in self._folder.iterdir():
            if file.suffix == ENDING and _NAME.fullmatch(file.stem) and file.stem not in known:
                file.unlink(missing_ok=True)

    def path(self, name: str) -> Path:
        path = self._folder / f"{name}{ENDING}"
        if not _NAME.fullmatch(name) or not path.is_file():
            raise Problem("This photo is not there any more.", status=404)
        return path

    def put(self, medicine: int, source: Path) -> None:
        """Keep a small copy as the photo of a medicine, instead of the one before."""
        self._cabinet.get(medicine)
        data = ask_for_picture(self._workers, {"path": str(source), "edge": EDGE, "square": False})
        if not has_room(self._folder, 2 * len(data)):
            raise Problem("There is not enough free disk space.", status=507)
        name = secrets.token_hex(16)
        with self._lock:
            write_private(self._folder / f"{name}{ENDING}", data)
            try:
                before = self._cabinet.set_photo(medicine, name)
            except BaseException:
                self.drop(name)
                raise
            self.drop(before)

    def remove(self, medicine: int) -> None:
        with self._lock:
            self.drop(self._cabinet.set_photo(medicine, ""))

    def drop(self, name: str) -> None:
        if _NAME.fullmatch(name):
            (self._folder / f"{name}{ENDING}").unlink(missing_ok=True)
