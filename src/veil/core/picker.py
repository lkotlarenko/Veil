# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lets the owner choose a folder by clicking. The page only sees names and random ids."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sys
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any

from veil.core.errors import Problem

MAX_KNOWN = 5000
MAX_SHOWN = 500


class FolderPicker:
    """Remembers which folder is behind an id until Veil ends."""

    def __init__(self) -> None:
        self._key = secrets.token_bytes(32)
        self._known: OrderedDict[str, Path] = OrderedDict()
        self._lock = threading.Lock()

    def describe(self, path: Path) -> dict[str, str]:
        """Return an id and a name that say nothing about the rest of the path."""
        text = str(path).encode("utf-8", "surrogatepass")
        folder_id = hmac.new(self._key, text, hashlib.sha256).hexdigest()[:32]
        with self._lock:
            self._known[folder_id] = path
            self._known.move_to_end(folder_id)
            while len(self._known) > MAX_KNOWN:
                self._known.popitem(last=False)
        name = path.name.encode("utf-8", "replace").decode() or str(path)
        return {"id": folder_id, "name": name}

    def find(self, folder_id: object) -> Path:
        with self._lock:
            path = self._known.get(folder_id) if isinstance(folder_id, str) else None
        if path is None:
            raise Problem("This list is out of date. Please choose the folder again.")
        return path

    def open(self, folder_id: str) -> dict[str, Any]:
        """Return the folders inside one folder, or good places to start."""
        if not folder_id:
            return {
                "name": "",
                "parent": None,
                "folders": [self.describe(path) for path in places()],
                "more": False,
            }
        path = self.find(folder_id)
        try:
            with os.scandir(path) as entries:
                found = [Path(entry.path) for entry in entries if _is_shown(entry)]
        except OSError:
            raise Problem("This folder cannot be opened.") from None
        found.sort(key=lambda item: item.name.casefold())
        starts = path in places() or path.parent == path
        return {
            **self.describe(path),
            "parent": "" if starts else self.describe(path.parent)["id"],
            "folders": [self.describe(item) for item in found[:MAX_SHOWN]],
            "more": len(found) > MAX_SHOWN,
        }


def _is_shown(entry: os.DirEntry[str]) -> bool:
    try:
        return not entry.name.startswith((".", "$")) and entry.is_dir()
    except OSError:
        return False


def places() -> list[Path]:
    """Return the user's own folder and every drive."""
    home = Path.home()
    found = [home, *(home / name for name in ("Pictures", "Videos", "Movies", "Downloads"))]
    if sys.platform == "win32":
        found += [Path(f"{letter}:\\") for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"]
    else:
        parents = [Path("/Volumes")] if sys.platform == "darwin" else _linux_drives()
        for parent in parents:
            try:
                found += sorted(item for item in parent.iterdir() if item.is_dir())
            except OSError:
                continue
    return list(dict.fromkeys(path for path in found if path.is_dir()))


def _linux_drives() -> list[Path]:
    user = Path.home().name
    return [Path("/run/media") / user, Path("/media") / user, Path("/mnt")]
