# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Unpacks the package of an addon, a ZIP file, and checks everything in it before Veil uses anything."""

from __future__ import annotations

import hashlib
import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from veil.core.community.sources import MAX_PACKAGE
from veil.core.errors import Problem
from veil.core.manifest import FILE, MAX_MANIFEST, Manifest, parse_manifest
from veil.security.unpack import BadArchive, unpack_zip

MAX_FILES = 500
MAX_UNPACKED = 40 * 1024**2
MAX_BACKEND = 1024**2
MAX_STEPS = 1024**2
DAMAGED = "This file is damaged, or it is no addon for Veil."
# What a page can load. Everything else in the folder of the page is refused, so nobody wonders why it is missing.
PAGE_TYPES: Mapping[str, str] = {
    ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml",
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
    ".avif": "image/avif", ".woff2": "font/woff2", ".mp3": "audio/mpeg", ".ogg": "audio/ogg", ".wav": "audio/wav",
}  # fmt: skip


@dataclass(frozen=True)
class Package:
    """An unpacked addon. ``files`` tells the size and SHA-256 of each file, by its path with /."""

    folder: Path
    manifest: Manifest
    files: Mapping[str, tuple[int, str]]

    @property
    def page_folder(self) -> str:
        return self.manifest.entry_frontend.rpartition("/")[0]

    def read(self, name: str) -> bytes | None:
        """Return a file, or None if there is none. Raises a Problem if it is not the one that was installed."""
        known = self.files.get(name)
        if known is None:
            return None
        try:
            data = self.folder.joinpath(*name.split("/")).read_bytes()
        except OSError:
            data = b""
        if (len(data), hashlib.sha256(data).hexdigest()) != known:
            raise Problem("The files of this addon were changed or are missing. Install it again.", status=409, code="damaged")  # fmt: skip
        return data

    def page_file(self, name: str) -> tuple[bytes, str] | None:
        """Return a file of the page and its type. Nothing outside the folder of the page is public."""
        media_type = PAGE_TYPES.get(Path(name).suffix.lower())
        data = self.read(f"{self.page_folder}/{name}") if media_type else None
        return (data, media_type) if data is not None and media_type else None

    def is_complete(self) -> bool:
        try:
            return all(self.folder.joinpath(*name.split("/")).stat().st_size == size for name, (size, _) in self.files.items())  # fmt: skip
        except OSError:
            return False


def open_package(file: Path, folder: Path, check: Callable[[], None] = lambda: None) -> Package:
    """Unpack into ``folder``, which must be new. Nothing is left there if something is wrong."""
    if file.stat().st_size > MAX_PACKAGE:
        raise Problem("This addon is too large.")
    try:
        unpack_zip(file, folder, check, most=MAX_FILES, room=MAX_UNPACKED)
        description = folder / FILE
        if not description.is_file() or description.stat().st_size > MAX_MANIFEST:
            raise Problem(DAMAGED)
        manifest = parse_manifest(description.read_bytes())
        files = {}
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                data = path.read_bytes()
                files[path.relative_to(folder).as_posix()] = len(data), hashlib.sha256(data).hexdigest()
        package = Package(folder, manifest, files)
        for name in (manifest.entry_frontend, manifest.entry_backend, *manifest.migrations):
            if name and name not in files:
                raise Problem(f"“{manifest.name}” is not complete: {name} is missing.")
        if manifest.entry_backend and files[manifest.entry_backend][0] > MAX_BACKEND:
            raise Problem(f"The program of “{manifest.name}” is larger than 1 MB.")
        if sum(files[name][0] for name in manifest.migrations) > MAX_STEPS:
            raise Problem(f"The steps for the database of “{manifest.name}” are larger than 1 MB.")
        return package
    except BadArchive as exc:
        shutil.rmtree(folder, ignore_errors=True)
        raise Problem(DAMAGED) from exc
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
