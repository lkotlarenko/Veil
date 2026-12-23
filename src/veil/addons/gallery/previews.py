# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Small pictures for the grid, and pictures that every browser can show."""

from __future__ import annotations

import os
from pathlib import Path

from veil.core.contract import AddonContext
from veil.core.media.cache import PictureCache
from veil.core.media.pictures import picture_workers
from veil.core.workers import WorkerCrash

TILE = 320
VIEW = 2560
MAX_TILE_BYTES = 512 * 1024
MAX_VIEW_BYTES = 12 * 1024 * 1024
TIMEOUT = 20.0
MEMORY = 1536 * 1024**2


class Previews:
    """Makes pictures when they are first needed and keeps them in the cache folder."""

    def __init__(self, context: AddonContext) -> None:
        self.cache = PictureCache(context.cache / "previews")
        self._pool = picture_workers(max(1, min(4, (os.cpu_count() or 2) - 1)), MEMORY)

    def get(self, path: Path, key: str, *, tile: bool) -> Path | None:
        """Return the small picture of a checked file, or None if it cannot be made.

        ``key`` changes when the file changes.
        """
        target = self.cache.place(f"{key}\0{TILE if tile else VIEW}")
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
        self.cache.write(target, data)
        return target

    def close(self) -> None:
        self._pool.close()
