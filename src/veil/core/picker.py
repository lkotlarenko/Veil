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
from collections.abc import Callable
from pathlib import Path
from typing import Any

from veil.core.errors import Problem
from veil.core.finding import plain
from veil.core.known_folders import downloads_folder
from veil.core.naming import natural
from veil.security.paths import typed_folder

MAX_KNOWN = 5000
MAX_SHOWN = 200  # At once. The page asks for more while somebody scrolls.


class FolderPicker:
    """Remembers which folder is behind an id until Veil ends."""

    def __init__(self, names: Callable[[Path], str] | None = None) -> None:
        """``names`` knows what somebody calls their folders."""
        self._names = names
        self._key = secrets.token_bytes(32)
        self._known: OrderedDict[str, Path] = OrderedDict()
        self._lock = threading.Lock()

    def name_of(self, path: Path) -> str:
        """What this person calls a folder, or its name on the disk."""
        own = self._names(path) if self._names is not None else ""
        return own or path.name.encode("utf-8", "replace").decode() or str(path)

    def describe(self, path: Path, *, real: bool = False) -> dict[str, str]:
        """Return an id and a name that say nothing about the rest of the path. ``real`` asks for the one on the disk."""
        text = str(path).encode("utf-8", "surrogatepass")
        folder_id = hmac.new(self._key, text, hashlib.sha256).hexdigest()[:32]
        with self._lock:
            self._known[folder_id] = path
            self._known.move_to_end(folder_id)
            while len(self._known) > MAX_KNOWN:
                self._known.popitem(last=False)
        name = path.name.encode("utf-8", "replace").decode() or str(path)
        return {"id": folder_id, "name": name if real else self.name_of(path)}

    def find(self, folder_id: object) -> Path:
        with self._lock:
            path = self._known.get(folder_id) if isinstance(folder_id, str) else None
        if path is None:
            raise Problem("This list is out of date. Please choose the folder again.")
        return path

    def open(self, folder_id: str, search: str = "", start: int = 0, near: str = "") -> dict[str, Any]:
        """Return a part of the folders inside one folder, or good places to start.

        ``search`` is a part of their name. The first part always reaches as far as the folder ``near``.
        """
        if not folder_id:
            starts = [self.describe(path, real=True) for path in places()]
            return {"name": "", "parent": None, "folders": starts, "total": len(starts)}
        return self._list(self.find(folder_id), search, start, near)

    def open_address(self, address: object) -> dict[str, Any]:
        """Return the same for a folder whose address the owner typed. They still have to choose it."""
        path = typed_folder(address)
        if path is None or _never(path):
            raise Problem(
                "Veil cannot find this folder. Copy its whole address, or choose it by clicking. Hidden folders and"
                " folders of other computers cannot be used."
            )
        return self._list(path)

    def _list(self, path: Path, search: str = "", start: int = 0, near: str = "") -> dict[str, Any]:
        try:
            with os.scandir(path) as entries:
                found = [Path(entry.path) for entry in entries if _is_shown(entry)]
        except OSError:
            raise Problem("This folder cannot be opened.") from None
        words = plain(search).split()
        found = [item for item in found if all(word in plain(item.name) for word in words)]
        found.sort(key=lambda item: natural(plain(item.name)))
        start, end = max(0, start), max(0, start) + MAX_SHOWN
        with self._lock:
            back = self._known.get(near)
        if start == 0 and back in found:
            end = max(end, found.index(back) + 1)
        starts = path in places() or path.parent == path
        return {
            **self.describe(path, real=True),
            "parent": "" if starts else self.describe(path.parent)["id"],
            "folders": [self.describe(item, real=True) for item in found[start:end]],
            "total": len(found),
        }


def _never(path: Path) -> bool:
    """These are no places for files of people."""
    return sys.platform != "win32" and path.parts[1:2] in {("proc",), ("sys",), ("dev",)}


def _is_shown(entry: os.DirEntry[str]) -> bool:
    try:
        return not entry.name.startswith((".", "$")) and entry.is_dir()
    except OSError:
        return False


def places() -> list[Path]:
    """Return the user's own folder and every drive."""
    home = Path.home()
    found = [home, downloads_folder(), *(home / name for name in ("Pictures", "Videos", "Movies"))]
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
