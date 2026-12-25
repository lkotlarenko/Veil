# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How one person uses Veil. All of it stays in the space of that person, and can be forgotten or switched off.

Veil only counts how often somebody opens an addon on which day, and how many of its tasks ended well. No names, words, files or times
of the day are kept. Everything else is worked out when somebody looks, and never by itself.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Callable, Mapping
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.figures import Figures
from veil.core.folders import Folders
from veil.core.i18n import t
from veil.core.jobs import SUCCEEDED, Job
from veil.core.stands import Stand

log = logging.getLogger("veil")

MIGRATIONS: tuple[Migration, ...] = (
    (
        "CREATE TABLE statistics (day INTEGER NOT NULL, kind TEXT NOT NULL, addon TEXT NOT NULL, times INTEGER NOT NULL,"
        " PRIMARY KEY (day, kind, addon)) WITHOUT ROWID",
        "CREATE TABLE statistics_choice (only INTEGER PRIMARY KEY CHECK (only = 1), counts INTEGER NOT NULL)",
    ),
)
OPENED, DONE = "opened", "done"
FAVOURITES = 3  # So many tools can get ready while somebody opens Veil.
FAVOURITE_DAYS = 28  # Older use says little about tomorrow.
PAUSE = 60.0  # Going back and forth between two addons counts once a minute.
KEPT_DAYS = 400
RANGES = (7, 30, 365)  # Days.
WEEK = 7
MAX_FILES = 100_000  # Files whose size is read for one look.
PATIENCE = 2.0  # Seconds for all of them. Then the answer says that there is more.


class Statistics:
    """All methods may be called by any thread. ``stands`` returns the addons that are switched on."""

    def __init__(self, database: Database, folders: Folders, stands: Callable[[], Mapping[str, Stand]],
                 clock: Callable[[], float] = time.time) -> None:  # fmt: skip
        self._database = database
        self._folders = folders
        self._stands = stands
        self._clock = clock
        self._lock = threading.Lock()
        self._last: dict[str, float] = {}

    def _today(self) -> int:
        return date.fromtimestamp(self._clock()).toordinal()

    # --- Counting ---

    @property
    def counts(self) -> bool:
        rows = self._database.read("SELECT counts FROM statistics_choice")
        return bool(rows[0]["counts"]) if rows else True

    def switch(self, on: bool) -> None:
        """Without counting, nothing is kept from before either."""
        self._database.write(
            "INSERT INTO statistics_choice (only, counts) VALUES (1, ?) ON CONFLICT (only) DO UPDATE SET counts = excluded.counts",
            int(on),
        )
        if not on:
            self.forget()

    def forget(self) -> None:
        with self._lock:
            self._last.clear()
            self._database.write("DELETE FROM statistics")

    def _count(self, kind: str, addon: str) -> None:
        today = self._today()
        with self._database.transaction():
            self._database.write(
                "INSERT INTO statistics (day, kind, addon, times) VALUES (?, ?, ?, 1)"
                " ON CONFLICT (day, kind, addon) DO UPDATE SET times = times + 1", today, kind, addon,
            )  # fmt: skip
            self._database.write("DELETE FROM statistics WHERE day <= ?", today - KEPT_DAYS)

    def opened(self, addon: str) -> None:
        if addon not in self._stands():
            raise Problem("This addon does not exist any more.", status=404)
        with self._lock:
            now = self._clock()
            if not self.counts or 0 <= now - self._last.get(addon, -PAUSE) < PAUSE:
                return
            self._last[addon] = now
            self._count(OPENED, addon)

    def job_ended(self, job: Job, _seconds: float) -> None:
        if job.state == SUCCEEDED and job.addon in self._stands():
            with self._lock:
                if self.counts:
                    self._count(DONE, job.addon)

    # --- Looking ---

    def use(self, days: int) -> dict[str, Any]:
        """How often which addon was opened. A long time is shown in weeks."""
        if days not in RANGES:
            raise Problem("Choose one of the ranges.")
        today = self._today()
        first = today - days + 1
        width = WEEK if days > 60 else 1
        first -= (first - today - 1) % width  # Whole weeks, and the last one ends today.
        steps = [0] * ((today - first) // width + 1)
        tools: dict[str, dict[str, int]] = {OPENED: {}, DONE: {}}
        for row in self._database.read(
            "SELECT day, kind, addon, times FROM statistics WHERE day >= ? AND day <= ?", first, today
        ):
            if row["kind"] not in tools:
                continue
            counts = tools[row["kind"]]
            counts[row["addon"]] = counts.get(row["addon"], 0) + row["times"]
            if row["kind"] == OPENED:
                steps[(row["day"] - first) // width] += row["times"]
        start = date.fromordinal(first)
        return {
            "counts": self.counts, "days": days, "ranges": list(RANGES), "step": "week" if width == WEEK else "day",
            "points": [{"name": (start + timedelta(days=index * width)).isoformat(), "value": count} for index, count in enumerate(steps)],
            "opened": self._named(tools[OPENED]), "done": self._named(tools[DONE]),
        }  # fmt: skip

    def favourites(self) -> list[str]:
        """The addons that were opened most in the last weeks, the most used first."""
        rows = self._database.read(
            "SELECT addon, SUM(times) AS n FROM statistics WHERE kind = ? AND day > ? GROUP BY addon ORDER BY n DESC, addon",
            OPENED, self._today() - FAVOURITE_DAYS,
        )  # fmt: skip
        stands = self._stands()
        return [row["addon"] for row in rows if row["addon"] in stands][:FAVOURITES]

    def _named(self, counts: Mapping[str, int]) -> list[dict[str, Any]]:
        """The most used addons first. Those that are switched off or gone are not named."""
        stands = self._stands()
        found = [
            {"id": name, "name": stands[name].name, "icon": stands[name].icon, "times": count}
            for name, count in counts.items() if name in stands
        ]  # fmt: skip
        return sorted(found, key=lambda item: (-item["times"], item["name"]))

    def room(self) -> dict[str, Any]:
        """How much of the disk the things of this person need."""
        meter = Meter()
        folders, stands = self._folders, self._stands()
        items = []
        for stand in stands.values():
            size = meter.measure(folders.files / stand.id)
            about = ", ".join(files.label for files in stand.about.own_files)
            items.append(
                {"id": stand.id, "name": stand.name, "icon": stand.icon, "text": about, "size": size}
            )
        data = folders.data
        database = sum(_size_of(data / f"veil.db{end}") for end in ("", "-wal", "-shm"))
        others = (
            ("database", t("Texts, lists and settings"), "database", t("What you write and choose, in one database"), database),
            ("jobs", t("Finished tasks"), "list-checks", t("Files that are ready to be downloaded, also backups. They are deleted after a while"), meter.measure(folders.cache / "jobs")),
            ("previews", t("Previews"), "image", t("Small pictures that can be made again at any time"), meter.measure(folders.cache, without="jobs")),
        )  # fmt: skip
        items += [
            {"id": "", "key": key, "name": name, "icon": icon, "text": text, "size": size}
            for key, name, icon, text, size in others
        ]
        media = []
        for stand, figures in self._figures():
            if figures.media and figures.media.files:
                media.append({"id": stand.id, "name": stand.name, "icon": stand.icon, "files": figures.media.files, "size": figures.media.size})  # fmt: skip
        return {
            "items": sorted((item for item in items if item["size"]), key=lambda item: -item["size"]),
            "media": media, "complete": meter.complete,
        }  # fmt: skip

    def habits(self) -> list[dict[str, Any]]:
        """What the addons can tell about learning and other habits."""
        return [
            {"id": stand.id, "name": stand.name, "icon": stand.icon, **figures.public()}
            for stand, figures in self._figures()
            if figures.tells
        ]

    def _figures(self) -> list[tuple[Stand, Figures]]:
        found = []
        for stand in self._stands().values():
            if not stand.about.tells_figures:
                continue
            try:
                figures = stand.figures()
            except Exception:
                log.exception("The numbers of %s are missing", stand.id)
                continue
            if figures is not None:
                found.append((stand, figures))
        return found


def _size_of(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


class Meter:
    """Adds up the sizes of files, without following links, and only for a moment."""

    def __init__(self, files: int = MAX_FILES, patience: float = PATIENCE) -> None:
        self._left = files
        self._until = time.monotonic() + patience
        self.complete = True

    def measure(self, folder: Path, without: str = "") -> int:
        size, folders = 0, [folder]
        while folders:
            try:
                with os.scandir(folders.pop()) as entries:
                    for entry in entries:
                        if self._left <= 0 or time.monotonic() > self._until:
                            self.complete = False
                            return size
                        self._left -= 1
                        if entry.is_dir(follow_symlinks=False):
                            if entry.name != without:
                                folders.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            size += entry.stat(follow_symlinks=False).st_size
            except OSError:
                continue  # It has just gone.
        return size
