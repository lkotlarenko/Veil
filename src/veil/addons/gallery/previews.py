# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Small pictures for the grid, and pictures that every browser can show."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from veil.core.contract import AddonContext
from veil.core.media.cache import PictureCache
from veil.core.media.pictures import picture_workers
from veil.core.workers import WorkerCrash

TILE = 320
VIEW = 2560
MAX_TILE_BYTES = 512 * 1024
MAX_VIEW_BYTES = 12 * 1024 * 1024
MAX_FACTS = 16 * 1024
TIMEOUT = 20.0
MEMORY = 1536 * 1024**2


class Previews:
    """Makes pictures when they are first needed and keeps them in the cache folder."""

    def __init__(self, context: AddonContext) -> None:
        self._folder = context.cache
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

    def measure(self, path: Path) -> dict[str, Any]:
        """Return the size of a picture and a few details of its camera, or nothing if it cannot be read."""
        try:
            data = self._pool.ask({"do": "measure", "path": str(path)}, timeout=TIMEOUT, limit=MAX_FACTS)
            facts = json.loads(data) if data else {}
        except (WorkerCrash, ValueError):
            return {}
        return facts if isinstance(facts, dict) else {}

    def get_made(self, key: str, make: Callable[[Path], None]) -> Path | None:
        """Return the tile of something that must be fetched or made first. ``make`` writes it to a new file."""
        target = self.cache.place(f"{key}\0{TILE}")
        if target.is_file():
            return target
        self._folder.mkdir(parents=True, exist_ok=True)  # The user can delete the cache at any time.
        with tempfile.TemporaryDirectory(prefix="new-", dir=self._folder) as folder:
            source = Path(folder) / "picture"
            make(source)
            return self.get(source, key, tile=True)

    def close(self) -> None:
        self._pool.close()
