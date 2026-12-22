# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Private files and folders, readable only by the current user."""

from __future__ import annotations

import os
import secrets
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

Result = TypeVar("Result")
WINDOWS = sys.platform == "win32"
PATIENCE = 3.0  # Seconds
PAUSE = 0.05


def make_private(path: Path) -> None:
    """Remove access for other users. Windows folders keep their inherited rules."""
    if os.name == "posix":
        path.chmod(0o700 if path.is_dir() else 0o600)


def private_folder(path: Path) -> Path:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    make_private(path)
    return path


def patiently(action: Callable[[], Result]) -> Result:
    """Do something with a file. Windows refuses that while another program, such as a virus scanner, has it open."""
    deadline = time.monotonic() + PATIENCE
    while True:
        try:
            return action()
        except PermissionError:
            if not WINDOWS or time.monotonic() > deadline:
                raise
        time.sleep(PAUSE)


def replace(source: Path, target: Path) -> None:
    """Put a complete file or folder in its place, in one step."""
    patiently(lambda: source.replace(target))


def write_private(path: Path, data: bytes) -> None:
    """Replace ``path`` in one step. The content is never readable by other users."""
    temporary = path.with_name(f"{path.name}.{secrets.token_hex(8)}.tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
