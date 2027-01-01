# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Keeps small pictures and other files that can be made again at any time."""

from __future__ import annotations

import hashlib
import secrets
import threading
from pathlib import Path

from veil.core.errors import Problem
from veil.security.files import private_folder

MAX_CACHE = 1024**3
CLEAN_EVERY = 64 * 1024**2


class PictureCache:
    def __init__(self, folder: Path, limit: int = MAX_CACHE, ending: str = ".webp") -> None:
        self._folder = folder
        self._limit = limit  # 0 means no limit.
        self._ending = ending
        self._lock = threading.Lock()
        self._written = 0

    def place(self, key: str) -> Path:
        """Return where the picture for this key belongs. ``key`` changes when the picture changes."""
        name = hashlib.sha256(key.encode("utf-8", "surrogatepass")).hexdigest()
        return self._folder / name[:2] / f"{name}{self._ending}"

    def write(self, target: Path, data: bytes) -> None:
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
        self._count(len(data))

    def take(self, target: Path, made: Path) -> None:
        """Move a finished file in here. It has to be on the same disk, such as in the folder of a job."""
        size = made.stat().st_size
        private_folder(self._folder)
        private_folder(target.parent)
        made.replace(target)
        self._count(size)

    def _count(self, size: int) -> None:
        with self._lock:
            self._written += size
            clean, self._written = self._written >= CLEAN_EVERY, self._written % CLEAN_EVERY
        if clean:
            self.clean()

    def is_nearly_full(self) -> bool:
        """Whether more pictures would soon push out others. This looks at all files, so do not ask often."""
        used = 0
        for file in self._folder.glob("*/*"):
            try:
                used += file.stat().st_size
            except OSError:
                continue
        return used > self._limit * 0.8

    def clean(self, limit: int = 0) -> None:
        """Delete the oldest pictures until a tenth of the space is free again."""
        limit = limit or self._limit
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
