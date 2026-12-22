# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The only place where a path from a client becomes a real file."""

from __future__ import annotations

import os
import re
import stat
from pathlib import Path
from typing import BinaryIO

_DRIVE = re.compile(r"^[A-Za-z]:")
MAX_PATH_LENGTH = 4096


def is_safe_relative(value: object) -> bool:
    """Check a path as text, before the filesystem or the network is touched.

    On Windows, merely looking up ``\\\\server\\share`` sends the user's
    credentials to that server, so this must run first.
    """
    if not isinstance(value, str) or not value or len(value) > MAX_PATH_LENGTH or "\0" in value:
        return False
    if value.startswith(("/", "\\", "~")) or _DRIVE.match(value):
        return False
    if os.name == "nt" and ":" in value:
        return False
    return ".." not in re.split(r"[/\\]", value)


def resolve_inside(root: Path, relative: object) -> Path | None:
    """Return the regular file at ``relative`` if it really is inside ``root``."""
    if not is_safe_relative(relative):
        return None
    try:
        real_root = root.resolve(strict=True)
        candidate = (real_root / str(relative)).resolve(strict=True)
        if candidate.is_relative_to(real_root) and candidate.is_file():
            return candidate
    except (OSError, RuntimeError, ValueError):
        pass
    return None


def open_regular(path: Path) -> tuple[BinaryIO, os.stat_result]:
    """Open a resolved path. Fail if it was swapped for a link or a device."""
    flags = (
        os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    )
    descriptor = os.open(path, flags)
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise OSError("not a regular file")
        return os.fdopen(descriptor, "rb"), info
    except BaseException:
        os.close(descriptor)
        raise
