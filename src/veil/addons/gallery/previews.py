# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Small pictures for the grid, and pictures that every browser can show."""

from __future__ import annotations

import hashlib
import os
import secrets
import threading
from pathlib import Path

from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.workers import WorkerCrash
from veil.security.files import private_folder

TILE = 320
VIEW = 2560
MAX_TILE_BYTES = 512 * 1024
MAX_VIEW_BYTES = 12 * 1024 * 1024
TIMEOUT = 20.0
MEMORY = 1536 * 1024**2
MAX_CACHE = 1024**3
CLEAN_EVERY = 64 * 1024**2


class Previews:
    """Makes pictures when they are first needed and keeps them in the cache folder."""

    def __init__(self, context: AddonContext) -> None:
        self._folder = context.cache / "previews"
        self._pool = context.workers(
            "picture_worker.py", parallel=max(1, min(4, (os.cpu_count() or 2) - 1)), memory=MEMORY
        )
        self._lock = threading.Lock()
        self._written = 0

    def get(self, path: Path, key: str, *, tile: bool) -> Path | None:
        """Return the small picture of a checked file, or None if it cannot be made.

        ``key`` changes when the file changes.
        """
        name = hashlib.sha256(f"{key}\0{TILE if tile else VIEW}".encode("utf-8", "surrogatepass")).hexdigest()
        target = self._folder / name[:2] / f"{name}.webp"
        if target.is_file():
            return target
        limit = MAX_TILE_BYTES if tile else MAX_VIEW_BYTES
        task = {"path": str(path), "edge": TILE if tile else VIEW, "square": tile}
        try:
            data = self._pool.ask(task, timeout=TIMEOUT, limit=limit)
        except WorkerCrash:
            return None
        if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
            return None
        self._write(target, data)
        return target

    def _write(self, target: Path, data: bytes) -> None:
        private_folder(self._folder)
        private_folder(target.parent)
        temporary = target.with_name(f"{secrets.token_hex(8)}.tmp")
        try:
            temporary.write_bytes(data)
            temporary.replace(target)
        except OSError:
            temporary.unlink(missing_ok=True)
            if not target.is_file():
                raise Problem("There is not enough free disk space.", status=507) from None
        with self._lock:
            self._written += len(data)
            clean, self._written = self._written >= CLEAN_EVERY, self._written % CLEAN_EVERY
        if clean:
            self.clean()

    def clean(self, limit: int = MAX_CACHE) -> None:
        """Delete the oldest pictures until a tenth of the space is free again."""
        found = []
        for file in self._folder.glob("*/*"):
            try:
                info = file.stat()
            except OSError:
                continue
            found.append((info.st_mtime, info.st_size, file))
        total = sum(size for _, size, _ in found)
        if total <= limit:
            return
        for _, size, file in sorted(found, key=lambda item: item[:2]):
            file.unlink(missing_ok=True)
            total -= size
            if total <= limit * 0.9:
                return

    def close(self) -> None:
        self._pool.close()
