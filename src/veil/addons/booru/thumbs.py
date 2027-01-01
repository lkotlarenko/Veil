# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Small pictures of posts, kept in memory for a while, so that scrolling back asks no site again."""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass

from veil.core.media_types import safe_media_type
from veil.security.outbound import OutboundResponse

MOST = 32 * 1024**2  # Bytes of all of them together.
LARGEST = 1024**2  # A larger one is passed on, and not kept.
KEPT = 600.0  # Seconds. After this long without a new one, all of the memory is free again.
AT_ONCE = 8  # For all sites and devices together.


@dataclass(frozen=True)
class Small:
    data: bytes
    media_type: str


@dataclass(frozen=True)
class Large:
    """The beginning was read already to see how large it is."""

    begin: bytes
    response: OutboundResponse


class _Coming:
    def __init__(self) -> None:
        self.ready = threading.Event()
        self.found: Small | None = None


class Thumbs:
    """All methods may be called by any thread."""

    def __init__(self, most: int = MOST, kept: float = KEPT) -> None:
        self._most, self._time = most, kept
        self._lock = threading.Lock()
        self._kept: OrderedDict[str, tuple[float, Small]] = OrderedDict()
        self._size = 0
        self._coming: dict[str, _Coming] = {}
        self._turns = threading.BoundedSemaphore(AT_ONCE)
        self._end: threading.Timer | None = None

    def get(self, key: str, load: Callable[[], OutboundResponse]) -> Small | Large:
        """Return a picture. Several browsers that want the same one at the same moment ask the site once."""
        with self._lock:
            if found := self._look(key):
                return found
            coming = self._coming.get(key)
            mine = coming is None
            if coming is None:
                coming = self._coming[key] = _Coming()
        if not mine:
            coming.ready.wait()
            if coming.found:
                return coming.found
            return self._read(load)  # It was too large, or did not work. So this one asks for itself.
        try:
            result = self._read(load)
            if isinstance(result, Small):
                coming.found = result
                self._keep(key, result)
            return result
        finally:
            with self._lock:
                self._coming.pop(key, None)
            coming.ready.set()

    def _read(self, load: Callable[[], OutboundResponse]) -> Small | Large:
        with self._turns:
            response = load()
            try:
                parts, size = [], 0
                while size <= LARGEST and (part := response.read(65536)):
                    parts.append(part)
                    size += len(part)
            except BaseException:
                response.close()
                raise
        data = b"".join(parts)
        if size > LARGEST:
            return Large(data, response)
        media_type = safe_media_type(response.media_type, response.url) or "application/octet-stream"
        response.close()
        return Small(data, media_type)

    def _look(self, key: str) -> Small | None:
        found = self._kept.get(key)
        if found is None or found[0] <= time.monotonic():
            return None
        self._kept.move_to_end(key)
        return found[1]

    def _keep(self, key: str, small: Small) -> None:
        with self._lock:
            self._drop(key)
            self._kept[key] = time.monotonic() + self._time, small
            self._size += len(small.data)
            while self._size > self._most:
                self._drop(next(iter(self._kept)))
            if self._end is None and self._kept:
                self._wait(self._time)

    def _drop(self, key: str) -> None:
        if old := self._kept.pop(key, None):
            self._size -= len(old[1].data)

    def _wait(self, seconds: float) -> None:
        self._end = threading.Timer(seconds, self._sweep)
        self._end.daemon = True
        self._end.name = "booru-thumbs"
        self._end.start()

    def _sweep(self) -> None:
        """Once nothing is kept any more, nothing wakes up either."""
        with self._lock:
            now = time.monotonic()
            for key in [key for key, (until, _) in self._kept.items() if until <= now]:
                self._drop(key)
            self._end = None
            if self._kept:
                self._wait(max(1.0, max(until for until, _ in self._kept.values()) - now))

    def close(self) -> None:
        with self._lock:
            self._kept.clear()
            self._size = 0
            if self._end:
                self._end.cancel()
                self._end = None
