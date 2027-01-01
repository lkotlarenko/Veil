# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How much memory this computer has left, so that large work can say no before it starts."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

_AVAILABLE = re.compile(r"^MemAvailable:\s+(\d+) kB$", re.MULTILINE)
_TOTAL = re.compile(r"^MemTotal:\s+(\d+) kB$", re.MULTILINE)


def free_memory() -> int | None:
    """Return the bytes that a program can still get. On macOS, half of all memory. None if nobody knows."""
    if sys.platform == "win32":
        from veil.core import windows

        return windows.free_memory()
    if sys.platform == "linux":
        try:
            found = _AVAILABLE.search(Path("/proc/meminfo").read_text("ascii", "replace"))
        except OSError:
            return None
        return int(found.group(1)) * 1024 if found else None
    try:
        return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // 2
    except (OSError, ValueError):
        return None


def total_memory() -> int | None:
    """Return all memory of this computer, or None where ``free_memory`` only guesses, so that nobody compares the two."""
    if sys.platform == "win32":
        from veil.core import windows

        return windows.total_memory()
    if sys.platform == "linux":
        try:
            found = _TOTAL.search(Path("/proc/meminfo").read_text("ascii", "replace"))
        except OSError:
            return None
        return int(found.group(1)) * 1024 if found else None
    return None
