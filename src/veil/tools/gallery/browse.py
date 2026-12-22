# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""One browser's view of the local folder."""

from __future__ import annotations

import secrets
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from veil.core.errors import Problem
from veil.core.media_types import type_for_name
from veil.core.paging import Feed
from veil.security.paths import is_safe_relative
from veil.tools.gallery.library import iter_media, resolve_relative

FIRST_BATCH = 120
BATCH = 128
PREFETCH_THRESHOLD = 5
MEDIA = "/api/tools/gallery/media/"
DOWNLOAD = "/api/tools/gallery/download/"


def _normalized(path: str) -> str:
    return path.replace("\\", "/").casefold().lstrip("./")


class GalleryBrowse:
    """Reads the folder in small batches while the user looks at the files.

    ``catalog`` holds every file found so far, ``feed`` those that match the
    current query. Files are known to the browser only by random names.
    """

    def __init__(self, find_root: Callable[[], Path | None]) -> None:
        self._find_root = find_root
        self.lock = threading.RLock()
        self.generation = 0
        self.root: Path | None = None
        self.catalog: list[dict[str, Any]] = []
        self.feed = Feed()
        self.query = ""
        self.error: str | None = None
        self.loading = False
        self._scanner: Iterator[dict[str, Any]] | None = None
        self._files: dict[str, str] = {}
        self._tokens: dict[str, str] = {}

    @property
    def active(self) -> bool:
        return self.root is not None

    @property
    def has_more(self) -> bool:
        return self._scanner is not None

    def status(self) -> dict[str, Any]:
        with self.lock:
            return {
                "query": self.query,
                "count": len(self.feed.items),
                "loading": self.loading,
                "error": self.error,
                "generation": self.generation,
                "exhausted": not self.has_more,
                "estimated_total": len(self.feed.items),
            }

    # --- Actions of the user ---

    def start(self, query: str = "") -> None:
        root = self._find_root()
        if root is None:
            raise Problem("Choose the folder with your pictures and videos under Settings first.")
        with self.lock:
            self.generation += 1
            self.root, self.query = root, query.strip()
            self.catalog, self.feed = [], Feed()
            self._files, self._tokens = {}, {}
            self._scanner, self.loading, self.error = iter_media(root), False, None
            generation = self.generation
        self._read_batch(generation, FIRST_BATCH)
        self._describe_empty()
        if self.query:
            self._read_more()

    def set_query(self, query: str) -> None:
        self._require_active()
        with self.lock:
            self.query = query.strip()
            self.feed = Feed(item for item in self.catalog if self._matches(item))
        self._describe_empty()
        self._read_more()

    def random(self) -> int:
        """Show all files again and return the position of a random one."""
        self._require_active()
        with self.lock:
            if self.query:
                self.query = ""
                self.feed = Feed(self.catalog)
            return secrets.randbelow(len(self.feed.items)) if self.feed.items else -1

    def fill(self, position: int) -> None:
        """Read more if the user is close to the last file, or while searching."""
        with self.lock:
            close = len(self.feed.items) - 1 - position <= PREFETCH_THRESHOLD
        if self.query or close:
            self._read_more()

    def resolve(self, paths: list[Any]) -> list[dict[str, Any]]:
        """Turn saved file names back into addresses for this browser."""
        self._require_active()
        items: list[dict[str, Any]] = []
        for relative in paths:
            path = resolve_relative(self.root, relative) if is_safe_relative(relative) else None
            if path is not None:
                items.append(self._describe({"id": f"saved-{len(items)}", "name": path.name,
                                             "relative": relative, "source": "local",
                                             "mime": type_for_name(path.name)}))  # fmt: skip
        return items

    def file(self, token: str) -> str | None:
        """Return the relative path behind a name that this browser received."""
        with self.lock:
            return self._files.get(token)

    # --- Reading ---

    def _require_active(self) -> None:
        if not self.active:
            raise Problem("Open your files first.", code="not_active")

    def _matches(self, item: dict[str, Any]) -> bool:
        query = _normalized(self.query)
        relative = _normalized(str(item["relative"]))
        return relative.startswith(query) if query.endswith("/") else query in relative

    def _describe(self, item: dict[str, Any]) -> dict[str, Any]:
        relative = str(item["relative"])
        with self.lock:
            token = self._tokens.get(relative)
            if token is None:
                token = self._tokens[relative] = secrets.token_urlsafe(18)
                self._files[token] = relative
        return {**item, "url": MEDIA + token, "download_url": DOWNLOAD + token}

    def _describe_empty(self) -> None:
        with self.lock:
            self.error = None
            if not self.feed.items and not self.has_more:
                self.error = (
                    "No file matches your search."
                    if self.catalog
                    else "There are no supported pictures or videos in this folder."
                )

    def _read_batch(self, generation: int, size: int) -> None:
        with self.lock:
            scanner = self._scanner
            if generation != self.generation or scanner is None:
                return
        found, finished = [], False
        for _ in range(size):
            item = next(scanner, None)
            if item is None:
                finished = True
                break
            found.append(item)
        with self.lock:
            if generation != self.generation:
                return
            described = [self._describe(item) for item in found]
            self.catalog.extend(described)
            self.feed.items.extend(item for item in described if self._matches(item))
            if finished:
                self._scanner = None

    def _read_more(self) -> None:
        with self.lock:
            if self._scanner is None or self.loading:
                return
            self.loading = True
            generation = self.generation

        def work() -> None:
            try:
                self._read_batch(generation, BATCH)
            finally:
                with self.lock:
                    if generation == self.generation:
                        self.loading = False
                        self._describe_empty()

        threading.Thread(target=work, daemon=True, name="gallery-read").start()
