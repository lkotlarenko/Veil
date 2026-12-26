# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Asks the tag reader about files, and keeps the covers that it makes."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from veil.addons.tunes.lyrics import MAX_LRC, Line, decode, read_lrc
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N
from veil.core.jobs import Job
from veil.core.media.cache import PictureCache
from veil.core.media.pictures import ask_for_picture
from veil.core.workers import WorkerPool
from veil.security.paths import resolve_inside

SCRIPT = Path(__file__).resolve().with_name("tag_worker.py")
MEMORY = 768 * 1024**2
TIMEOUT = 30.0
MAX_CACHE = 512 * 1024**2
SMALL, LARGE = 320, 900
# What people and programs call the picture of an album, in the folder with its songs.
BESIDE = tuple(f"{name}{ending}" for name in ("cover", "folder", "front", "album") for ending in (".jpg", ".jpeg", ".png", ".webp"))  # fmt: skip
NO_COVER = N("This song has no picture.")
PROBLEMS = {b"": N("This file could not be opened. It may be damaged."), b"?broken": N("This file is damaged or has no sound."),
            b"?missing": NO_COVER}  # fmt: skip


class Tags:
    def __init__(self, context: AddonContext) -> None:
        self.cache = PictureCache(context.cache / "covers", MAX_CACHE)
        self._pool = WorkerPool(SCRIPT, parallel=max(1, min(3, (os.cpu_count() or 2) - 1)), memory=MEMORY)

    def close(self) -> None:
        self._pool.close()

    def _ask(self, task: dict[str, Any], job: Job | None = None) -> bytes:
        return ask_for_picture(self._pool, task, job, TIMEOUT, PROBLEMS)

    def read(self, path: Path, job: Job | None = None) -> dict[str, Any]:
        return dict(json.loads(self._ask({"do": "read", "path": str(path)}, job)))

    def cover(self, path: Path, key: str, beside: Path | None, *, large: bool) -> Path:
        """Return a small copy of the picture in a song, or of the one next to it. ``key`` changes with the song."""
        edge = LARGE if large else SMALL
        target = self.cache.place(f"{key}\0{beside or ''}\0{edge}")
        if not target.is_file():
            task = {"do": "shrink", "path": str(beside)} if beside else {"do": "cover", "path": str(path)}
            self.cache.write(target, self._ask({**task, "edge": edge}))
        return target

    def shrink(self, picture: Path, key: str, *, large: bool) -> Path:
        """The same for a picture that was just downloaded."""
        return self.cover(picture, key, picture, large=large)

    def lyrics(self, root: Path, relative: str) -> tuple[list[Line], str]:
        """Return the words of a song: from the file next to it, or from the song itself."""
        stem = relative.rpartition(".")[0]
        for ending in (".lrc", ".txt"):
            beside = resolve_inside(root, stem + ending)
            if beside is not None and beside.stat().st_size <= MAX_LRC:
                with beside.open("rb") as file:
                    lines, text = read_lrc(decode(file.read(MAX_LRC)))
                if lines or text:
                    return lines, text
        path = resolve_inside(root, relative)
        if path is None:
            return [], ""
        try:
            found = json.loads(self._ask({"do": "lyrics", "path": str(path)}))
        except Problem:
            return [], ""
        if found["lines"]:
            return [(at / 1000, words) for at, words in found["lines"]], ""
        return read_lrc(found["text"])

    def chapters(self, path: Path) -> list[dict[str, Any]]:
        try:
            return list(json.loads(self._ask({"do": "chapters", "path": str(path)})))
        except Problem:
            return []
