# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Read-only index of the local folder. Real paths never leave this module."""

from __future__ import annotations

import hashlib
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from veil_media.media_types import type_for_name
from veil_media.security.paths import resolve_inside


def _opaque_id(root: Path, relative: str) -> str:
    return hashlib.sha256(f"{root}\0{relative}".encode("utf-8", "surrogatepass")).hexdigest()[:32]


def iter_media(root: Path) -> Iterator[dict[str, Any]]:
    """Yield every supported file under ``root``, one folder at a time.

    Symbolic links are skipped, so the walk cannot leave the folder.
    """
    root = root.resolve(strict=True)
    stack = [root]
    while stack:
        directory = stack.pop()
        try:
            with os.scandir(directory) as found:
                entries = sorted(found, key=lambda entry: entry.name.casefold(), reverse=True)
        except OSError:
            continue
        for entry in entries:
            try:
                if entry.is_dir(follow_symlinks=False):
                    stack.append(Path(entry.path))
                    continue
                mime = type_for_name(entry.name)
                if mime is None or not entry.is_file(follow_symlinks=False):
                    continue
            except OSError:
                continue
            relative = Path(entry.path).relative_to(root).as_posix()
            yield {
                "id": "local-" + _opaque_id(root, relative),
                "name": entry.name,
                "relative": relative,
                "tags": ["local", Path(entry.name).suffix.lower().lstrip(".")],
                "source": "local",
                "mime": mime,
            }


def resolve_relative(root: Path | None, relative: object) -> Path | None:
    """Return the media file at ``relative`` if it is really inside ``root``."""
    path = resolve_inside(root, relative) if root is not None else None
    return path if path is not None and type_for_name(path.name) else None
