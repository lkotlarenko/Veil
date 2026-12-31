# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""One picture for one thing, such as the photo of a medicine or of a receipt.

The chosen file is read by a separate process and written again, small and without its hidden details. The original stays as it is.
"""

from __future__ import annotations

import re
import secrets
import threading
from collections.abc import Callable, Collection
from pathlib import Path

from veil.core.errors import Problem
from veil.core.filing import has_room
from veil.core.media.pictures import ask_for_picture
from veil.core.workers import WorkerPool
from veil.security.files import private_folder, write_private

ENDING = ".webp"
_NAME = re.compile(r"[0-9a-f]{32}")


class KeptPictures:
    """``known`` says which names are in use, and ``edge`` how many dots the longer side may have."""

    def __init__(
        self, folder: Path, workers: WorkerPool, edge: int, known: Callable[[], Collection[str]]
    ) -> None:
        self._folder = private_folder(folder)
        self._workers = workers
        self._edge = edge
        self._lock = threading.Lock()
        self._tidy(known())

    def _tidy(self, known: Collection[str]) -> None:
        """Delete what an interrupted change left behind."""
        for file in self._folder.iterdir():
            if file.suffix == ENDING and _NAME.fullmatch(file.stem) and file.stem not in known:
                file.unlink(missing_ok=True)

    def path(self, name: str) -> Path:
        path = self._folder / f"{name}{ENDING}"
        if not _NAME.fullmatch(name) or not path.is_file():
            raise Problem("This photo is no longer available.", status=404)
        return path

    def put(self, source: Path, connect: Callable[[str], str]) -> None:
        """Keep a copy. ``connect`` writes its name down, and returns the name of the one that it replaces."""
        data = ask_for_picture(self._workers, {"path": str(source), "edge": self._edge, "square": False})
        if not has_room(self._folder, 2 * len(data)):
            raise Problem("There is not enough free disk space.", status=507)
        name = secrets.token_hex(16)
        with self._lock:
            write_private(self._folder / f"{name}{ENDING}", data)
            try:
                before = connect(name)
            except BaseException:
                self.drop(name)
                raise
            self.drop(before)

    def drop(self, name: str) -> None:
        if _NAME.fullmatch(name):
            (self._folder / f"{name}{ENDING}").unlink(missing_ok=True)
