# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How one person uses Veil. All of it stays in the space of that person, and can be forgotten or switched off.

Veil only counts how often somebody opens an addon on which day, how many of its tasks ended well, and what an addon lets it count, such as
files that arrived. No names, words, files or times of the day are kept. Everything else is worked out when somebody looks, and never by itself.
"""

from __future__ import annotations

import logging
import math
import os
import threading
import time
from collections.abc import Callable, Mapping
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.figures import Details, Figures
from veil.core.folders import Folders
from veil.core.i18n import t
from veil.core.job import SUCCEEDED, Job
from veil.core.measures import EVER, MONTH, YEAR, Measure, grouped, step_for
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
COUNTED = "of:"  # Before the name of a measure that an addon lets Veil count.
FAVOURITES = 3  # So many tools can get ready while somebody opens Veil.
FAVOURITE_DAYS = 28  # Older use says little about tomorrow.
PAUSE = 60.0  # Going back and forth between two addons counts once a minute.
KEPT_DAYS = 3660  # Ten years.
ALL = "all"
RANGES = {"7": 7, "30": 30, "365": 365, ALL: 0}  # Days.
MOST_WEEKS = 53  # More than that is shown in months or years.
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

    def _count(self, kind: str, addon: str, times: int = 1) -> None:
        today = self._today()
        with self._database.transaction():
            self._database.write(
                "INSERT INTO statistics (day, kind, addon, times) VALUES (?, ?, ?, ?)"
                " ON CONFLICT (day, kind, addon) DO UPDATE SET times = times + excluded.times", today, kind, addon, times,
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

    def happened(self, addon: str, measure: str, times: int) -> None:
        """An addon counts something. That never stops what somebody is doing."""
        with self._lock:
            if self.counts:
                self._count(COUNTED + measure, addon, times)

    # --- Looking ---

    def use(self, span: str) -> dict[str, Any]:
        """How often which addon was opened. A long time is shown in weeks, and an even longer one in months or years."""
        if span not in RANGES:
            raise Problem("Choose one of the ranges.")
        today = self._today()
        days = RANGES[span] or today - self._first_day(today) + 1
        width = WEEK if days > 60 else 1
        first = today - days + 1
        first -= (first - today - 1) % width  # Whole weeks, and the last one ends today.
        by_day: dict[date, float] = {}
        tools: dict[str, dict[str, int]] = {OPENED: {}, DONE: {}}
        for row in self._database.read(
            "SELECT day, kind, addon, times FROM statistics WHERE day >= ? AND day <= ?", first, today
        ):
            if row["kind"] not in tools:
                continue
            counts = tools[row["kind"]]
            counts[row["addon"]] = counts.get(row["addon"], 0) + row["times"]
            if row["kind"] == OPENED:
                day = date.fromordinal(row["day"])
                by_day[day] = by_day.get(day, 0) + row["times"]
        start, end = date.fromordinal(first), date.fromordinal(today)
        if days > MOST_WEEKS * WEEK:
            step = step_for(start, end)
            points = _points(by_day, start, end, step, mean=False)
        else:
            step = "week" if width == WEEK else "day"
            sums = [0.0] * ((today - first) // width + 1)
            for day, times in by_day.items():
                sums[(day.toordinal() - first) // width] += times
            points = [{"name": (start + timedelta(days=index * width)).isoformat(), "value": count} for index, count in enumerate(sums)]  # fmt: skip
        return {
            "counts": self.counts, "range": span, "step": step, "points": points,
            "opened": self._named(tools[OPENED]), "done": self._named(tools[DONE]), "tools": self._tools(tools[OPENED]),
        }  # fmt: skip

    def _first_day(self, today: int) -> int:
        """When counting began."""
        return int(self._database.read("SELECT COALESCE(MIN(day), ?) AS day FROM statistics WHERE day <= ?", today, today)[0]["day"])  # fmt: skip

    def _tools(self, opened: Mapping[str, int]) -> list[dict[str, str]]:
        """The addons that have more to tell: with numbers of their own, or at least opened."""
        return [
            {"id": stand.id, "name": stand.name, "icon": stand.icon}
            for stand in self._stands().values() if stand.about.measures or stand.id in opened
        ]  # fmt: skip

    def tool(self, addon: str, span: str) -> dict[str, Any]:
        """Everything about one addon in some time, and how it was in the time before."""
        if span not in RANGES:
            raise Problem("Choose one of the ranges.")
        stand = self._stands().get(addon)
        if stand is None:
            raise Problem("This addon does not exist any more.", status=404)
        last = date.fromordinal(self._today())
        days = RANGES[span]
        first = last - timedelta(days=days - 1) if days else EVER
        if days == RANGES["365"]:  # Whole months, so that the first column is not smaller than it was.
            first = date(last.year - (last.month < 12), last.month % 12 + 1, 1)
        length = (last - first).days + 1
        since = first - timedelta(days=length) if days else EVER
        values = [
            (measure, self._values(stand, measure, since, last))
            for measure in (*stand.about.measures, *self._usual())
        ]
        details = self._details(stand, first, last)
        if not days:
            first = min((min(found) for _measure, found in values if found), default=last)
        measures = [
            self._measured(measure, found, first, last, before=since if days else None, details=details)
            for measure, found in values if any(day >= first for day in found)
        ]  # fmt: skip
        return {
            "id": stand.id, "name": stand.name, "icon": stand.icon, "range": span, "first": first.isoformat(), "last": last.isoformat(),
            "step": step_for(first, last), "measures": measures, "counts": self.counts, **details.public(),
        }  # fmt: skip

    @staticmethod
    def _usual() -> tuple[Measure, ...]:
        """What Veil counts for every addon."""
        return (Measure(OPENED, t("Opened"), private=True), Measure(DONE, t("Finished tasks"), private=True))

    def _values(self, stand: Stand, measure: Measure, first: date, last: date) -> Mapping[date, float]:
        kind = COUNTED + measure.id if measure.counted else measure.id
        if measure.counted or measure not in stand.about.measures:
            rows = self._database.read(
                "SELECT day, times FROM statistics WHERE addon = ? AND kind = ? AND day BETWEEN ? AND ?",
                stand.id, kind, first.toordinal(), last.toordinal(),
            )  # fmt: skip
            return {date.fromordinal(row["day"]): row["times"] for row in rows}
        try:
            found = stand.measured(measure.id, first, last)
            return {
                day: float(value)
                for day, value in found.items()
                if first <= day <= last and math.isfinite(value)
            }
        except Exception as exc:
            # The text of the error could contain something private.
            log.warning("%s could not tell its numbers: %s", stand.id, type(exc).__name__)
            return {}

    @staticmethod
    def _details(stand: Stand, first: date, last: date) -> Details:
        if not stand.about.measures:
            return Details()
        try:
            return stand.insight(first, last) or Details()
        except Exception as exc:
            log.warning("%s could not tell its details: %s", stand.id, type(exc).__name__)
            return Details()

    @staticmethod
    def _measured(measure: Measure, found: Mapping[date, float], first: date, last: date, *, before: date | None, details: Details) -> dict[str, Any]:  # fmt: skip
        def together(values: list[float]) -> float | None:
            if not values:
                return None if measure.mean else 0.0
            return sum(values) / (len(values) if measure.mean else 1)

        now = {day: value for day, value in found.items() if day >= first}
        return {
            "id": measure.id, "label": t(measure.label), "unit": details.units.get(measure.id, measure.unit), "most": measure.most, "mean": measure.mean,
            "digits": measure.digits, "path": measure.path, "days": len(now), "total": details.totals.get(measure.id, together(list(now.values()))),
            "before": None if before is None or measure.id in details.totals else together([value for day, value in found.items() if day < first]),
            "points": _points(now, first, last, step_for(first, last), mean=measure.mean),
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
            about = ", ".join(t(files.label) for files in stand.about.own_files)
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


def _points(values: Mapping[date, float], first: date, last: date, step: str, *, mean: bool) -> list[dict[str, Any]]:  # fmt: skip
    """Columns for a chart. Their names are as exact as they are wide."""
    letters = 4 if step == YEAR else 7 if step == MONTH else 10
    return [{"name": day.isoformat()[:letters], "value": value} for day, value in grouped(values, first, last, step, mean=mean)]  # fmt: skip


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
