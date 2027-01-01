# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The folders that somebody chose for an addon by other people. It can look and read, and never learns where they are."""

from __future__ import annotations

import hashlib
import os
import stat
from collections import OrderedDict
from collections.abc import Collection, Mapping
from pathlib import Path
from typing import Any

from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.folder_index import readable
from veil.core.media_types import kind_of
from veil.security.paths import resolve_inside

MAX_ENTRIES = 5000  # In one answer.
MAX_KNOWN = 50_000


class GuestFolders:
    """Names every file with a code. A code only works after the folder was listed, and the same file always gets the same one."""

    def __init__(self, addon: str, names: Collection[str], context: AddonContext) -> None:
        self._addon = addon
        self._names = tuple(names)
        self._context = context
        self._known: OrderedDict[str, tuple[Path, str]] = OrderedDict()

    def _roots(self) -> list[Path]:
        """Asked every time, so that a folder which somebody takes away is gone at once."""
        return [folder for name in self._names for folder in self._context.folders(name)]

    def _code(self, root: Path, relative: str) -> str:
        code = hashlib.sha256(f"{self._addon}\0{root}\0{relative}".encode("utf-8", "surrogateescape")).hexdigest()[:32]  # fmt: skip
        self._known[code] = root, relative
        self._known.move_to_end(code)
        while len(self._known) > MAX_KNOWN:
            self._known.popitem(last=False)
        return code

    def _find(self, code: object, *, folder: bool) -> tuple[Path, str, Path]:
        root, relative = self._known.get(code if isinstance(code, str) else "", (None, ""))
        if root is None:
            raise Problem("List the folder again first.", status=404, code="list_again")
        if root not in self._roots():
            raise Problem("Nobody lets this addon read this folder any more.", status=403)
        path = root if folder and not relative else resolve_inside(root, relative, folder=folder)
        if path is None:
            raise Problem("The file no longer exists.", status=404)
        return root, relative, path

    def list(self, given: Mapping[str, Any]) -> dict[str, Any]:
        """One folder, without what is in those inside of it. Without an id, the chosen folders themselves."""
        if given.get("folder") is None:
            shown = [{"id": self._code(root, ""), "name": self._context.folder_name(root)} for root in dict.fromkeys(self._roots())]  # fmt: skip
            return {"folders": shown, "files": [], "more": False}
        root, inside, path = self._find(given["folder"], folder=True)
        folders: list[dict[str, Any]] = []
        files: list[dict[str, Any]] = []
        more = False
        try:
            with os.scandir(path) as entries:
                for entry in entries:
                    if entry.name.startswith(".") or entry.is_symlink():
                        continue
                    if len(folders) + len(files) >= MAX_ENTRIES:
                        more = True
                        break
                    relative = f"{inside}/{entry.name}" if inside else entry.name
                    if entry.is_dir(follow_symlinks=False):
                        folders.append({"id": self._code(root, relative), "name": readable(entry.name)})
                    elif kind := kind_of(entry.name):
                        info = entry.stat(follow_symlinks=False)
                        if stat.S_ISREG(info.st_mode):
                            files.append({"file": self._code(root, relative), "name": readable(entry.name), "kind": kind, "size": info.st_size, "changed": info.st_mtime})  # fmt: skip
        except OSError as exc:
            raise Problem("This folder cannot be read.") from exc
        folders.sort(key=lambda item: str(item["name"]).casefold())
        files.sort(key=lambda item: str(item["name"]).casefold())
        return {"folders": folders, "files": files, "more": more}

    def path(self, code: object) -> Path:
        return self._find(code, folder=False)[2]
