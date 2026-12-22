# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Strict read-only local media index for Local mode.

The configured directory is the only authority. The module never writes files,
never exposes absolute filesystem paths, and rejects symlink escapes.
"""

from __future__ import annotations

import hashlib
import mimetypes
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

ALLOWED_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".webp",
    ".bmp",
    ".avif",
    ".mp4",
    ".webm",
    ".mkv",
    ".mov",
    ".m4v",
    ".avi",
}


def read_config(path: Path) -> Path | None:
    """Return the configured absolute directory, or None when disabled/invalid."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    value = next((line.strip() for line in lines if line.strip() and not line.lstrip().startswith("#")), "")
    if not value:
        return None
    candidate = Path(value).expanduser()
    if not candidate.is_absolute():
        return None
    try:
        root = candidate.resolve(strict=True)
    except OSError:
        return None
    return root if root.is_dir() else None


def _inside(root: Path, candidate: Path) -> bool:
    try:
        candidate.relative_to(root)
        return True
    except ValueError:
        return False


def is_media(path: Path) -> bool:
    try:
        return path.is_file() and path.suffix.lower() in ALLOWED_EXTENSIONS
    except OSError:
        return False


def opaque_id(root: Path, relative: str) -> str:
    return hashlib.sha256((str(root) + "\0" + relative).encode("utf-8", "surrogatepass")).hexdigest()[:32]


def iter_media(root: Path) -> Iterator[dict[str, Any]]:
    """Yield metadata for every supported media file under root, read-only.

    Directory traversal is incremental so Local mode can become interactive quickly
    even when the configured tree contains a very large number of files.
    """
    root = root.resolve(strict=True)
    stack = [root]
    while stack:
        directory = stack.pop()
        try:
            entries = sorted(os.scandir(directory), key=lambda e: e.name.casefold(), reverse=True)
        except OSError:
            continue
        for entry in entries:
            try:
                if entry.is_symlink():
                    continue
                path = Path(entry.path)
                if entry.is_dir(follow_symlinks=False):
                    stack.append(path)
                    continue
                if not entry.is_file(follow_symlinks=False):
                    continue
                if path.suffix.lower() not in ALLOWED_EXTENSIONS:
                    continue
                resolved = path.resolve(strict=True)
                if not _inside(root, resolved):
                    continue
                relative = resolved.relative_to(root).as_posix()
                yield {
                    "id": "local-" + opaque_id(root, relative),
                    "name": resolved.name,
                    "relative": relative,
                    "tags": ["local", resolved.suffix.lower().lstrip(".")],
                    "source": "local",
                    "mime": mimetypes.guess_type(resolved.name)[0] or "application/octet-stream",
                }
            except OSError:
                continue


def index_media(root: Path) -> list[dict[str, Any]]:
    """Compatibility helper: eagerly consume the incremental local iterator."""
    return list(iter_media(root))


def resolve_relative(root: Path | None, relative: str) -> Path | None:
    if root is None or not relative or relative.startswith("/") or "\x00" in relative:
        return None
    try:
        root = root.resolve(strict=True)
        candidate = (root / relative).resolve(strict=True)
    except OSError:
        return None
    if not _inside(root, candidate) or not is_media(candidate):
        return None
    return candidate
