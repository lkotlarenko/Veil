# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What addons by other people say and show elsewhere in Veil: notifications, dates, search, statistics, and shared things.

An addon writes it down once, and Veil answers with that when somebody looks. So no program of an addon ever runs because a calendar
opens or somebody searches, and no addon learns about it.
"""

from __future__ import annotations

import json
import math
import re
import time
from collections import deque
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, Any

from veil.core.calendar_feeds import DatedItem
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.figures import Columns, Figures, Number, Point
from veil.core.finding import Found, Query, best_first
from veil.core.i18n import number_text, t
from veil.core.measures import by_day
from veil.core.notifications.notes import Note, NoteError, Reminder
from veil.core.sharing import COPY, READ, Parcel, SharedItem

if TYPE_CHECKING:
    from veil.core.contract import AddonContext
    from veil.core.jobs import Job
    from veil.core.manifest import Manifest

MAX_NOTES = 30  # In an hour. Nobody wants to hear more from one addon.
MAX_REMINDERS, MAX_AHEAD = 100, 2 * 366 * 86400.0
MAX_DATES, MAX_FINDABLE, MAX_NUMBERS, MAX_AMOUNT = 2000, 5000, 1000, 1e12
MAX_ITEMS, MAX_DATA, MAX_TEXT, MAX_LINES = 100, 1024**2, 100_000, 200
MAX_AWAKE = 3600
SHARED_KIND = "item"
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
_PATH = re.compile(r"([\w-][\w.~-]*(/[\w-][\w.~-]*)*)?", re.ASCII)
_TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d")
_ICON = re.compile(r"[a-z0-9-]{0,40}")

Given = Mapping[str, Any]
Function = Callable[[Given, Collection[str], "Job | None"], Any]


class TellTables:
    """The tables, for all addons of one person."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def forget(self, addon: str) -> None:
        for table in ("reminders", "dates", "findable", "numbers", "shared"):
            self.database.write(f"DELETE FROM community_{table} WHERE addon = ?", addon)  # noqa: S608 - fixed names


@dataclass(frozen=True)
class _Entry:
    """Reads one object that an addon gave, and refuses what does not fit."""

    given: Given

    def text(self, name: str, most: int, *, needed: bool = False, lines: bool = False) -> str:
        value = self.given.get(name)
        value = "" if value is None else value
        if not isinstance(value, str) or len(value) > most or (needed and not value.strip()):
            raise Problem(t("“{name}” is a text with up to {most} characters.", name=name, most=number_text(most)))  # fmt: skip
        return value if lines else " ".join(value.split())

    def fits(self, name: str, pattern: re.Pattern[str], *, needed: bool = False) -> str:
        value = self.text(name, 200, needed=needed)
        if not pattern.fullmatch(value) and (value or needed):
            raise Problem(t("“{name}” has signs that are not possible here.", name=name))
        return value


def _entries(given: Given, name: str, most: int) -> list[_Entry]:
    items = given.get(name)
    if not isinstance(items, list) or len(items) > most or not all(isinstance(item, dict) for item in items):
        raise Problem(t("“{name}” is a list with up to {most} entries.", name=name, most=number_text(most)))
    return [_Entry(item) for item in items]


def _day(value: object) -> date:
    try:
        if isinstance(value, str) and len(value) == 10:
            return date.fromisoformat(value)
    except ValueError:
        pass
    raise Problem("A day looks like 2026-03-09.")


def _amount(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value) or abs(value) > MAX_AMOUNT:  # fmt: skip
        raise Problem("This is no number that Veil can use.")
    return float(value)


class Told:
    """What one addon told, for one person."""

    def __init__(self, addon: str, manifest: Manifest, context: AddonContext, tables: TellTables,
                 clock: Callable[[], float] = time.time) -> None:  # fmt: skip
        self._addon = addon
        self._manifest = manifest
        self._context = context
        self._database = tables.database
        self._clock = clock
        self._said: deque[float] = deque(maxlen=MAX_NOTES)
        self.awake_until = 0.0  # By the steady clock.
        self.functions: dict[str, tuple[str, Function]] = {
            "notify": ("notifications", self._notify), "remind": ("notifications", self._remind),
            "reminders.cancel": ("notifications", self._cancel), "reminders.list": ("notifications", self._reminders),
            "dates.set": ("dates", self._set_dates), "search.set": ("search", self._set_findable),
            "measures.set": ("measures", self._set_numbers), "measures.add": ("measures", self._add_number),
            "sharing.put": ("sharing", self._put), "sharing.remove": ("sharing", self._remove),
            "sharing.list": ("sharing", self._listed), "sharing.received": ("sharing", self._received),
            "stay_awake": ("stay_awake", self._stay_awake),
        }  # fmt: skip

    # --- Notifications ---

    def _note(self, given: Given, key: str) -> dict[str, Any]:
        entry = _Entry(given)
        if given.get("topic") not in {topic.id for topic in self._manifest.notifications}:
            raise Problem("This kind of notification is not in the description of the addon.")
        return {
            "topic": str(given["topic"]), "title": entry.text("title", 120, needed=True), "text": entry.text("text", 300),
            "private": entry.text("private", 300), "path": entry.fits("path", _PATH), "key": key,
        }  # fmt: skip

    def _notify(self, given: Given, files: Collection[str], job: Job | None) -> bool:
        note = Note(**self._note(given, _Entry(given).fits("key", _ID)))
        now = self._clock()
        if len(self._said) == MAX_NOTES and 0 <= now - self._said[0] < 3600:
            raise Problem("This addon has said a lot already. Try again in an hour.", status=429)
        self._said.append(now)
        try:
            return self._context.notify(note)
        except NoteError as exc:
            raise Problem("This notification is not possible.") from exc

    def _remind(self, given: Given, files: Collection[str], job: Job | None) -> None:
        """Say something later, also if the addon rests by then. The same key replaces what was planned."""
        key = _Entry(given).fits("key", _ID, needed=True)
        note, at, now = self._note(given, key), _amount(given.get("at")), self._clock()
        if not now < at <= now + MAX_AHEAD:
            raise Problem("A reminder is for a moment in the next two years.")
        self._tidy(now)
        rows = self._database.read("SELECT COUNT(*) AS n FROM community_reminders WHERE addon = ? AND key != ?", self._addon, key)  # fmt: skip
        if rows[0]["n"] >= MAX_REMINDERS:
            raise Problem(t("An addon can plan up to {most} reminders.", most=MAX_REMINDERS))
        self._database.write("INSERT OR REPLACE INTO community_reminders VALUES (?, ?, ?, ?)", self._addon, key, at, json.dumps(note))  # fmt: skip
        self._plan(note, at)

    def _plan(self, note: Mapping[str, Any], at: float) -> None:
        try:
            self._context.remind(Reminder(**note, at=at, actions=()))
        except NoteError as exc:
            raise Problem("This notification is not possible.") from exc

    def _tidy(self, now: float) -> None:
        self._database.write("DELETE FROM community_reminders WHERE addon = ? AND at <= ?", self._addon, now)

    def _cancel(self, given: Given, files: Collection[str], job: Job | None) -> None:
        key = _Entry(given).fits("key", _ID, needed=True)
        self._database.write("DELETE FROM community_reminders WHERE addon = ? AND key = ?", self._addon, key)
        self._context.cancel_reminder(key)

    def _reminders(self, given: Given, files: Collection[str], job: Job | None) -> list[dict[str, Any]]:
        self._tidy(self._clock())
        rows = self._database.read("SELECT key, at, about FROM community_reminders WHERE addon = ? ORDER BY at, key", self._addon)  # fmt: skip
        return [{**json.loads(row["about"]), "at": row["at"]} for row in rows]

    def plan(self, now: float) -> None:
        """Plan everything again that is still to come, such as after somebody switched notifications on."""
        known = {topic.id for topic in self._manifest.notifications}
        for row in self._database.read("SELECT at, about FROM community_reminders WHERE addon = ? AND at > ?", self._addon, now):  # fmt: skip
            note = json.loads(row["about"])
            if note["topic"] in known:  # A new version may not have it any more.
                self._plan(note, row["at"])

    # --- Dates ---

    def _set_dates(self, given: Given, files: Collection[str], job: Job | None) -> None:
        """Replace everything that one feed shows."""
        feed = given.get("feed")
        if feed not in {one.id for one in self._manifest.dates}:
            raise Problem("These dates are not in the description of the addon.")
        rows = []
        for item in _entries(given, "items", MAX_DATES):
            about = {
                "title": item.text("title", 120, needed=True), "time": item.fits("time", _TIME), "until": item.fits("until", _TIME),
                "text": item.text("text", 200), "path": item.fits("path", _PATH), "icon": item.fits("icon", _ICON), "done": item.given.get("done") is True,
            }  # fmt: skip
            rows.append((_day(item.given.get("day")).isoformat(), json.dumps(about)))
        with self._database.transaction():
            self._database.write("DELETE FROM community_dates WHERE addon = ? AND feed = ?", self._addon, feed)  # fmt: skip
            for day, text in rows:
                self._database.write("INSERT INTO community_dates VALUES (?, ?, ?, ?)", self._addon, feed, day, text)  # fmt: skip

    def dated(self, feed: str, first: date, last: date) -> list[DatedItem]:
        rows = self._database.read(
            "SELECT day, about FROM community_dates WHERE addon = ? AND feed = ? AND day BETWEEN ? AND ?",
            self._addon, feed, first.isoformat(), last.isoformat(),
        )  # fmt: skip
        return [DatedItem(day=date.fromisoformat(row["day"]), **json.loads(row["about"])) for row in rows]

    # --- Search ---

    def _set_findable(self, given: Given, files: Collection[str], job: Job | None) -> None:
        """Replace everything that the search finds of this addon."""
        rows = {}
        for item in _entries(given, "items", MAX_FINDABLE):
            path = item.fits("path", _PATH, needed=True)
            rows[path] = (item.text("title", 120, needed=True), item.text("text", 200), item.text("words", 1000), path, item.fits("icon", _ICON))  # fmt: skip
        with self._database.transaction():
            self._database.write("DELETE FROM community_findable WHERE addon = ?", self._addon)
            for row in rows.values():
                self._database.write("INSERT INTO community_findable VALUES (?, ?, ?, ?, ?, ?)", self._addon, *row)  # fmt: skip

    def find(self, query: Query) -> list[Found]:
        rows = self._database.read("SELECT * FROM community_findable WHERE addon = ?", self._addon)
        found = [Found(row["title"], row["path"], row["text"], row["icon"]) for row in rows if query.fits(row["title"], row["text"], row["words"])]  # fmt: skip
        return best_first(found, query)[: query.limit]

    # --- Statistics ---

    def _measure(self, given: Given) -> str:
        name = given.get("measure")
        if name not in {one.id for one in self._manifest.measures}:
            raise Problem("This number is not in the description of the addon.")
        return str(name)

    def _set_numbers(self, given: Given, files: Collection[str], job: Job | None) -> None:
        """Say the values of some days. ``null`` takes one away."""
        measure, days = self._measure(given), given.get("days")
        if not isinstance(days, dict) or len(days) > MAX_NUMBERS:
            raise Problem(t("Give up to {most} days at once.", most=number_text(MAX_NUMBERS)))
        rows = [(_day(day).isoformat(), None if value is None else _amount(value)) for day, value in days.items()]  # fmt: skip
        with self._database.transaction():
            for day, value in rows:
                if value is None:
                    self._database.write("DELETE FROM community_numbers WHERE addon = ? AND measure = ? AND day = ?", self._addon, measure, day)  # fmt: skip
                else:
                    self._database.write("INSERT OR REPLACE INTO community_numbers VALUES (?, ?, ?, ?)", self._addon, measure, day, value)  # fmt: skip

    def _add_number(self, given: Given, files: Collection[str], job: Job | None) -> None:
        """Add to the value of a day, usually today."""
        measure, amount = self._measure(given), _amount(given.get("amount", 1))
        day = _day(given["day"]) if given.get("day") is not None else date.fromtimestamp(self._clock())
        self._database.write(
            "INSERT INTO community_numbers VALUES (?, ?, ?, ?) ON CONFLICT (addon, measure, day) DO UPDATE SET value = value + excluded.value",
            self._addon, measure, day.isoformat(), amount,
        )  # fmt: skip

    def measured(self, measure: str, first: date, last: date) -> dict[date, float]:
        rows = self._database.read(
            "SELECT day, value AS n FROM community_numbers WHERE addon = ? AND measure = ? AND day BETWEEN ? AND ?",
            self._addon, measure, first.isoformat(), last.isoformat(),
        )  # fmt: skip
        return by_day(rows)

    def figures(self) -> Figures | None:
        """A card with the last thirty days: one result for each number, and the first of them as a chart."""
        today = date.fromtimestamp(self._clock())
        days = [date.fromordinal(today.toordinal() - back) for back in range(29, -1, -1)]
        numbers, columns = [], None
        for measure in self._manifest.measures:
            values = self.measured(measure.id, days[0], today)
            if not values:
                continue
            result = sum(values.values()) / (len(values) if measure.mean else 1)
            shown = number_text(round(result, measure.digits or None))
            label = str(t(measure.label))
            numbers.append(Number(label, f"{shown} {measure.unit}".strip()))
            if columns is None:
                columns = Columns(label, [Point(day.isoformat(), values.get(day)) for day in days], measure.unit)  # fmt: skip
        return Figures(numbers=numbers, columns=columns) if numbers else None

    # --- Sharing ---

    def _put(self, given: Given, files: Collection[str], job: Job | None) -> dict[str, Any]:
        """Prepare something that this person may share, or change it. Nobody gets it before the person chooses who."""
        entry = _Entry(given)
        item, title = entry.fits("id", _ID, needed=True), entry.text("title", 120, needed=True)
        about: dict[str, Any] = {"detail": entry.text("detail", 200), "text": entry.text("text", MAX_TEXT, lines=True), "data": given.get("data")}  # fmt: skip
        for name in ("facts", "pairs"):
            rows = given.get(name) or []
            if (
                not isinstance(rows, list) or len(rows) > MAX_LINES
                or any(not isinstance(row, list) or len(row) != 2 or any(not isinstance(text, str) or len(text) > 1000 for text in row) for row in rows)
            ):  # fmt: skip
                raise Problem(t("“{name}” is a list with up to {most} pairs of texts.", name=name, most=MAX_LINES))  # fmt: skip
            about[name] = rows
        kept = json.dumps(about, ensure_ascii=False, allow_nan=False)
        if len(kept.encode()) > MAX_DATA:
            raise Problem("What an addon shares can have up to 1 MB.")
        with self._database.transaction():
            rows = self._database.read("SELECT id, title, about FROM community_shared WHERE addon = ? AND got = 0", self._addon)  # fmt: skip
            old = next((row for row in rows if row["id"] == item), None)
            if old is None and len(rows) >= MAX_ITEMS:
                raise Problem(t("An addon can prepare up to {most} things to share.", most=MAX_ITEMS))
            self._database.write(
                "INSERT INTO community_shared VALUES (?, 0, ?, ?, ?, ?) ON CONFLICT (addon, got, id) DO UPDATE SET title = excluded.title, about = excluded.about",
                self._addon, item, title, kept, self._clock(),
            )  # fmt: skip
        if old and (old["title"], old["about"]) != (title, kept):
            self._context.tell_pages()  # Whoever looks at it sees the change.
        return {"id": item, "title": title}

    def _remove(self, given: Given, files: Collection[str], job: Job | None) -> None:
        """Take away something that was prepared or received. Others lose it at once."""
        item, got = _Entry(given).fits("id", _ID, needed=True), given.get("received") is True
        self._database.write("DELETE FROM community_shared WHERE addon = ? AND got = ? AND id = ?", self._addon, got, item)  # fmt: skip

    def _listed(self, given: Given, files: Collection[str], job: Job | None) -> list[dict[str, Any]]:
        rows = self._database.read("SELECT id, title, created FROM community_shared WHERE addon = ? AND got = 0 ORDER BY created DESC, id", self._addon)  # fmt: skip
        return [dict(row) for row in rows]

    def _received(self, given: Given, files: Collection[str], job: Job | None) -> list[dict[str, Any]]:
        """Copies that other people gave to this person. Their data may come from anybody."""
        rows = self._database.read("SELECT * FROM community_shared WHERE addon = ? AND got = 1 ORDER BY created DESC, id LIMIT 100", self._addon)  # fmt: skip
        return [{"id": row["id"], "title": row["title"], "created": row["created"], "data": json.loads(row["about"])["data"]} for row in rows]  # fmt: skip

    def shared_item(self, item: str) -> SharedItem | None:
        rows = self._database.read("SELECT * FROM community_shared WHERE addon = ? AND got = 0 AND id = ?", self._addon, item)  # fmt: skip
        if not rows:
            return None
        about = json.loads(rows[0]["about"])
        return SharedItem(
            rows[0]["title"], mark=str(rows[0]["created"]), detail=about["detail"], text=about["text"], facts=about["facts"], pairs=about["pairs"],
            modes=(READ, COPY) if about["data"] is not None else (READ,),
        )  # fmt: skip

    def pack(self, item: str) -> Parcel:
        rows = self._database.read("SELECT * FROM community_shared WHERE addon = ? AND got = 0 AND id = ?", self._addon, item)  # fmt: skip
        if not rows:
            raise Problem("This is not there any more.", status=404)
        return Parcel({"title": rows[0]["title"], "data": json.loads(rows[0]["about"])["data"]})

    def unpack(self, parcel: Parcel, name: str) -> None:
        """Keep a copy until the page of this addon does something with it."""
        with self._database.transaction():
            count = self._database.read("SELECT COUNT(*) AS n FROM community_shared WHERE addon = ? AND got = 1", self._addon)  # fmt: skip
            if count[0]["n"] >= MAX_ITEMS:
                raise Problem("There are too many copies in this addon already. Open it and remove some of them.")  # fmt: skip
            about = json.dumps({"data": parcel.data["data"]}, ensure_ascii=False)
            self._database.write("INSERT INTO community_shared VALUES (?, 1, ?, ?, ?, ?)", self._addon, name, parcel.data["title"], about, self._clock())  # fmt: skip
        self._context.tell_pages()

    # --- Rest ---

    def _stay_awake(self, given: Given, files: Collection[str], job: Job | None) -> None:
        """Ask Veil to keep the addon loaded for some seconds. The last word counts, and zero ends it."""
        seconds = _amount(given.get("seconds"))
        if not 0 <= seconds <= MAX_AWAKE:
            raise Problem(t("“{name}” is a number from {least} to {most}.", name="seconds", least=0, most=MAX_AWAKE))  # fmt: skip
        self.awake_until = time.monotonic() + seconds

    def may_rest(self) -> bool:
        return time.monotonic() >= self.awake_until
