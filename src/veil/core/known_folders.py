# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Where this person keeps the desktop and downloads. Their names are in the language of the system."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from veil.core import windows

_NAMED = re.compile(r'^XDG_([A-Z]+)_DIR="(\$HOME)?(/[^"\n]*)"\s*$', re.MULTILINE)


def linux_folder(home: Path, kind: str, usual: str) -> Path:
    """Ask the file in which Linux keeps the names of such folders. ``kind`` is such as ``DOWNLOAD``."""
    config = Path(os.environ.get("XDG_CONFIG_HOME", ""))
    try:
        text = ((config if config.is_absolute() else home / ".config") / "user-dirs.dirs").read_text("utf-8")
    except (OSError, ValueError):
        text = ""
    for found in _NAMED.finditer(text):
        if found[1] == kind:
            return Path(f"{home}{found[3]}" if found[2] else found[3])
    return home / usual


def desktop_folder() -> Path:
    home = Path.home()
    if sys.platform == "win32":
        return windows.known_folder(windows.DESKTOP) or home / "Desktop"
    return home / "Desktop" if sys.platform == "darwin" else linux_folder(home, "DESKTOP", "Desktop")


def downloads_folder() -> Path:
    """Return the folder for downloads, or the own folder of this person if there is none."""
    home = Path.home()
    if sys.platform == "win32":
        found = windows.known_folder(windows.DOWNLOADS) or home / "Downloads"
    elif sys.platform == "darwin":
        found = home / "Downloads"
    else:
        found = linux_folder(home, "DOWNLOAD", "Downloads")
    return found if found.is_dir() else home
