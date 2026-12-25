# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""All calendars and what is in them, whether they are only here or also elsewhere."""

from __future__ import annotations

import json
import secrets
import sqlite3
import time
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, tzinfo
from itertools import islice
from typing import Any

from veil.addons.calendar import ics, zones
from veil.addons.calendar.events import Event, moment, read_moment
from veil.addons.calendar.rules import check_rule, midnight, with_end
from veil.addons.calendar.schema import (
    COLOURS,
    EARLIEST,
    FIRST_YEAR,
    LAST_YEAR,
    LATEST,
    MAX_CALENDARS,
    MAX_EVENTS,
    MAX_NAME,
    MAX_NOTE,
    MAX_PLACE,
    MAX_REMINDERS,
    MAX_SHOWN,
    MAX_TITLE,
)
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import N, number_text, t

NEW, CHANGED, DELETED = "new", "changed", "deleted"  # What a server does not know yet.
ALL, ONE, LATER = "all", "one", "later"
MAX_SEARCHED = 20_000  # Events in which a search looks.
MAX_ZONES = 200  # That are kept in memory.
_GONE = N("This event no longer exists.")
_COLUMNS = "uid, moment, title, place, note, all_day, start, finish, zone, rule, skipped, more, reminders, first, last, raw"


@dataclass(frozen=True)
class Calendar:
    id: int
    source: int  # 0 for one that is only in Veil.
    kind: str  # local, ics or dav.
    name: str
    colour: str
    shown: bool
    remind: bool
    writable: bool
    place: str
    mark: str

    def public(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in ("id", "source", "kind", "name", "colour", "shown", "remind", "writable")}  # fmt: skip


class Book:
    """All methods may be called by any thread."""

    def __init__(self, database: Database, clock: Callable[[], float] = time.time) -> None:
        self._database = database
        self._clock = clock
        self._zones: dict[tuple[int, str], tzinfo | None] = {}

    def now(self) -> datetime:
        return datetime.fromtimestamp(self._clock())

    # --- Calendars ---

    def calendars(self) -> list[Calendar]:
        rows = self._database.read(
            "SELECT c.*, s.kind AS kind FROM calendar_calendars c LEFT JOIN calendar_sources s ON s.id = c.source ORDER BY c.source IS NOT NULL, c.source, c.id"
        )
        return [_calendar(row) for row in rows]

    def calendar(self, calendar_id: int) -> Calendar:
        rows = self._database.read(
            "SELECT c.*, s.kind AS kind FROM calendar_calendars c LEFT JOIN calendar_sources s ON s.id = c.source WHERE c.id = ?", calendar_id
        )  # fmt: skip
        if not rows:
            raise Problem("This calendar no longer exists.", status=404)
        return _calendar(rows[0])

    def add_calendar(self, name: object, colour: object, *, source: int = 0, place: str = "", writable: bool = True, remind: bool = True) -> Calendar:  # fmt: skip
        name, colour = _name(name), check_colour(colour)
        with self._database.transaction():
            if self._database.read("SELECT COUNT(*) AS n FROM calendar_calendars")[0]["n"] >= MAX_CALENDARS:
                raise Problem(t("Veil keeps up to {most} calendars.", most=MAX_CALENDARS))
            self._database.write(
                "INSERT INTO calendar_calendars (source, name, colour, shown, remind, writable, place, mark) VALUES (?, ?, ?, 1, ?, ?, ?, '')",
                source or None, name, colour, remind, writable, place,
            )  # fmt: skip
            return self.calendar(self._database.read("SELECT last_insert_rowid() AS id")[0]["id"])

    def change_calendar(self, calendar_id: int, data: dict[str, Any]) -> Calendar:
        old = self.calendar(calendar_id)
        name = _name(data["name"]) if "name" in data else old.name
        colour = check_colour(data["colour"]) if "colour" in data else old.colour
        shown, remind = data.get("shown", old.shown) is True, data.get("remind", old.remind) is True
        self._database.write(
            "UPDATE calendar_calendars SET name = ?, colour = ?, shown = ?, remind = ? WHERE id = ?", name, colour, shown, remind, old.id
        )  # fmt: skip
        return self.calendar(old.id)

    def remove_calendar(self, calendar_id: int) -> None:
        if self.calendar(calendar_id).source:
            raise Problem(
                "This calendar belongs to a connection. Remove the connection instead, or hide the calendar."
            )
        self._database.write("DELETE FROM calendar_calendars WHERE id = ?", calendar_id)
        self._zones = {}

    def count(self, calendar_id: int) -> int:
        return int(self._database.read("SELECT COUNT(*) AS n FROM calendar_events WHERE calendar = ? AND moment = ''", calendar_id)[0]["n"])  # fmt: skip

    # --- Zones ---

    def described(self, calendar_id: int) -> dict[str, str]:
        return {row["name"]: row["described"] for row in self._database.read("SELECT * FROM calendar_zones WHERE calendar = ?", calendar_id)}  # fmt: skip

    def keep_zones(self, calendar_id: int, described: dict[str, str]) -> None:
        for name, text in described.items():
            self._database.write(
                "INSERT INTO calendar_zones VALUES (?, ?, ?) ON CONFLICT DO UPDATE SET described = excluded.described", calendar_id, name, text
            )  # fmt: skip
        if described:
            self._zones = {}

    def zone_of(self, event: Event) -> tzinfo | None:
        if not event.zone:
            return None
        key = (event.calendar, event.zone)
        if key not in self._zones:
            rows = self._database.read("SELECT described FROM calendar_zones WHERE calendar = ? AND name = ?", *key)  # fmt: skip
            found = None
            if rows:
                file = b"BEGIN:VCALENDAR\r\n" + rows[0]["described"].encode("utf-8") + b"END:VCALENDAR\r\n"
                found = zones.described(ics.read(file).parts[0].parts[0])
            self._zones = {**(self._zones if len(self._zones) < MAX_ZONES else {}), key: found or zones.known(event.zone)}  # fmt: skip
        return self._zones[key]

    def here(self, event: Event, at: datetime) -> datetime:
        """A time of an event by the clock on this wall."""
        return at if event.all_day else zones.to_local(at, self.zone_of(event))

    # --- Reading events ---

    def one(self, event_id: int) -> Event:
        rows = self._database.read("SELECT * FROM calendar_events WHERE id = ?", event_id)
        if not rows:
            raise Problem(_GONE, status=404)
        return _event(rows[0])

    def of(self, calendar_id: int, uid: str) -> list[Event]:
        """An event and the repeats that differ from it."""
        return [_event(row) for row in self._database.read("SELECT * FROM calendar_events WHERE calendar = ? AND uid = ? ORDER BY moment", calendar_id, uid)]  # fmt: skip

    def all(self, calendar_id: int) -> list[Event]:
        return [_event(row) for row in self._database.read("SELECT * FROM calendar_events WHERE calendar = ? ORDER BY id", calendar_id)]  # fmt: skip

    def _replaced(self, calendar_id: int, uid: str) -> set[str]:
        return {row["moment"] for row in self._database.read("SELECT moment FROM calendar_events WHERE calendar = ? AND uid = ? AND moment != ''", calendar_id, uid)}  # fmt: skip

    def starts(self, event: Event, first: date, last: date) -> Iterator[datetime]:
        """Every start of an event, by its own clock, without the repeats that were replaced."""
        replaced = self._replaced(event.calendar, event.uid) if (event.rule or event.more) and not event.moment else set()  # fmt: skip
        return (at for at in event.repeats(first, last) if event.name(at) not in replaced)

    def between(self, first: date, last: date) -> tuple[list[dict[str, Any]], bool]:
        """Everything that people want to see between two days, and whether there is more than Veil shows."""
        rows = self._database.read(
            "SELECT e.* FROM calendar_events e JOIN calendar_calendars c ON c.id = e.calendar WHERE c.shown = 1 AND e.last >= ? AND e.first <= ? ORDER BY e.start, e.id",
            first.isoformat(), last.isoformat(),
        )  # fmt: skip
        found: list[dict[str, Any]] = []
        for event in map(_event, rows):
            for at in self.starts(event, first, last):
                item = self.shown(event, at)
                if item["finish"][:10] < first.isoformat() or item["start"][:10] > last.isoformat():
                    continue
                if len(found) >= MAX_SHOWN:
                    return found, True
                found.append(item)
        return found, False

    def shown(self, event: Event, at: datetime) -> dict[str, Any]:
        """One repeat, as a page needs it."""
        start, finish = self.here(event, at), self.here(event, at + event.length)
        return {
            "id": event.id, "moment": event.moment or (event.name(at) if event.rule or event.more else ""), "calendar": event.calendar, "title": event.title,
            "place": event.place, "all_day": event.all_day, "start": moment(start, event.all_day), "finish": moment(max(start, finish), event.all_day),
            "repeats": bool(event.rule or event.more or event.moment),
        }  # fmt: skip

    def detail(self, event_id: int, at: str) -> dict[str, Any]:
        """Everything about one event, or about one of its repeats."""
        event = self.one(event_id)
        start = event.start
        if at and not event.moment:
            start = self._repeat(event, at)
        main = next(iter(self.of(event.calendar, event.uid)), event)
        return {
            **self.shown(event, start), "note": event.note, "reminders": list(event.reminders), "rule": main.rule if not event.moment else None,
            "zone": event.zone if event.zone and self.here(event, start) != start else "", "single": bool(event.moment),
        }  # fmt: skip

    def _repeat(self, event: Event, at: str) -> datetime:
        try:
            start = read_moment(at)
        except ValueError:
            raise Problem(_GONE, status=404) from None
        day = start.date()
        if start.tzinfo or start not in set(event.repeats(day, day)):
            raise Problem(_GONE, status=404)
        return start

    def search(self, fits: Callable[..., bool], limit: int) -> list[Event]:
        """Events whose words fit, those that still come first."""
        today = self.now().date().isoformat()
        rows = self._database.read(
            "SELECT e.id, e.title, e.place, substr(e.note, 1, 500) AS note FROM calendar_events e JOIN calendar_calendars c ON c.id = e.calendar"
            " WHERE c.shown = 1 ORDER BY e.last < ?, CASE WHEN e.last < ? THEN '' ELSE e.start END, e.start DESC LIMIT ?",
            today, today, MAX_SEARCHED,
        )  # fmt: skip
        found = (row["id"] for row in rows if fits(row["title"], row["place"], row["note"]))
        return [self.one(event_id) for event_id in islice(found, limit)]

    # --- Changing events ---

    def put(self, calendar_id: int, events: Iterable[Event]) -> None:
        """Save events under their names. Needs a transaction if there are several."""
        for event in events:
            first, last = event.span()
            self._database.write(
                f"INSERT INTO calendar_events (calendar, {_COLUMNS}) VALUES ({', '.join('?' * 17)})"  # noqa: S608 - fixed names
                f" ON CONFLICT (calendar, uid, moment) DO UPDATE SET {', '.join(f'{name} = excluded.{name}' for name in _COLUMNS.split(', ')[2:])}",
                calendar_id, event.uid, event.moment, event.title, event.place, event.note, event.all_day, _text(event.start), _text(event.finish),
                event.zone, json.dumps(event.rule) if event.rule else "", json.dumps(event.skipped), json.dumps(event.more), json.dumps(event.reminders),
                first, last, event.raw,
            )  # fmt: skip

    def drop(self, calendar_id: int, uid: str) -> None:
        self._database.write("DELETE FROM calendar_events WHERE calendar = ? AND uid = ?", calendar_id, uid)

    def replace_uid(self, calendar_id: int, uid: str, events: list[Event]) -> None:
        """Make an event and its repeats exactly these."""
        kept = {event.moment for event in events}
        for old in self.of(calendar_id, uid):
            if old.moment not in kept:
                self._database.write("DELETE FROM calendar_events WHERE id = ?", old.id)
        self.put(calendar_id, events)

    def _room(self, calendar_id: int, more: int = 1) -> None:
        if self.count(calendar_id) + more > MAX_EVENTS:
            raise Problem(t("One calendar has room for {most} events.", most=number_text(MAX_EVENTS)))

    def _writable(self, calendar_id: int) -> Calendar:
        calendar = self.calendar(calendar_id)
        if not calendar.writable:
            raise Problem("This calendar can only be read. Choose another one.")
        return calendar

    def _touch(self, calendar: Calendar, uid: str, what: str) -> None:
        """Remember what a server has to learn."""
        if calendar.kind != "dav":
            return
        rows = self._database.read("SELECT waiting FROM calendar_objects WHERE calendar = ? AND uid = ?", calendar.id, uid)  # fmt: skip
        if not rows:
            if what != DELETED:
                self._database.write("INSERT INTO calendar_objects VALUES (?, ?, '', '', ?)", calendar.id, uid, NEW)  # fmt: skip
        elif rows[0]["waiting"] == NEW and what == DELETED:
            self._database.write(
                "DELETE FROM calendar_objects WHERE calendar = ? AND uid = ?", calendar.id, uid
            )
        elif rows[0]["waiting"] != NEW:
            self._database.write("UPDATE calendar_objects SET waiting = ? WHERE calendar = ? AND uid = ?", what, calendar.id, uid)  # fmt: skip

    def save(self, data: dict[str, Any]) -> dict[str, Any]:
        """Add or change an event. ``scope`` tells whether one repeat, this and all later ones, or all are meant."""
        given = self._checked(data)
        with self._database.transaction():
            calendar = self._writable(_whole(data.get("calendar")))
            if not data.get("id"):
                self._room(calendar.id)
                event = replace(given, uid=new_uid(), rule=with_end(given.rule, given.start))
                self.put(calendar.id, [event])
                self._touch(calendar, event.uid, NEW)
                return self._saved(calendar, event)
            old = self.one(_whole(data["id"]))
            home = self._writable(old.calendar)
            scope = data.get("scope", ALL)
            if old.moment or scope == ONE:
                if home.id != calendar.id:
                    raise Problem("A single repeat stays in the calendar of the others.")
                return self._save_one(home, old, given, str(data.get("moment", "")))
            at = self._repeat(old, str(data["moment"])) if data.get("moment") else old.start
            earlier = next(iter(self.starts(old, old.start.date(), at.date())), at)
            if scope == LATER and earlier < at:
                return self._save_later(home, calendar, old, given, at)
            return self._save_all(home, calendar, old, given, at)

    def _saved(self, calendar: Calendar, event: Event) -> dict[str, Any]:
        saved = next(item for item in self.of(calendar.id, event.uid) if item.moment == event.moment)
        return self.shown(saved, saved.start)

    def _in_zone(self, old: Event, given: Event) -> Event:
        """Keep the zone of an event as long as it makes sense, so that a meeting elsewhere stays at its time there."""
        zone = self.zone_of(old)
        if given.all_day or old.all_day or zone is None or _rhythm(given.rule) != _rhythm(old.rule):
            return given
        return replace(given, start=zones.from_local(given.start, zone), finish=zones.from_local(given.finish, zone), zone=old.zone)  # fmt: skip

    def _save_one(self, calendar: Calendar, old: Event, given: Event, at: str) -> dict[str, Any]:
        name = old.moment or old.name(self._repeat(old, at))
        # The place of a repeat in its series is told by the clock of the series.
        event = replace(
            self._in_zone(replace(old, rule=None), replace(given, rule=None)),
            uid=old.uid,
            moment=name,
            raw=old.raw,
        )
        if event.all_day != ("T" not in name):
            # Other programs only understand a single repeat of the same kind. So it becomes an event of its own.
            self._leave_out(calendar, old, name)
            event = replace(event, uid=new_uid(), moment="")
            self._touch(calendar, event.uid, NEW)
        self.put(calendar.id, [event])
        self._touch(calendar, old.uid, CHANGED)
        return self._saved(calendar, event)

    def _save_all(
        self, home: Calendar, calendar: Calendar, old: Event, given: Event, at: datetime
    ) -> dict[str, Any]:
        event = self._in_zone(old, given)
        others = [item for item in self.of(home.id, old.uid) if item.moment]
        skipped, more = old.skipped, old.more
        if (
            event.all_day == old.all_day
            and event.zone == old.zone
            and _rhythm(event.rule) == _rhythm(old.rule)
        ):
            # Whoever moves one repeat moves all of them by the same time.
            shift = event.start - at
            event = replace(event, start=old.start + shift, finish=old.start + shift + event.length)

            def moved(text: str) -> str:
                return moment(read_moment(text) + shift, event.all_day)

            skipped, more = tuple(map(moved, skipped)), tuple(map(moved, more))
            others = [replace(item, moment=moved(item.moment)) for item in others]
        else:
            others, skipped, more = [], (), ()
        event = replace(event, uid=old.uid, raw=old.raw, skipped=skipped, more=more, rule=with_end(event.rule, event.start))  # fmt: skip
        if home.id != calendar.id:
            self._room(calendar.id)
            described = self.described(home.id)
            self.keep_zones(
                calendar.id, {event.zone: described[event.zone]} if event.zone in described else {}
            )
            self.drop(home.id, old.uid)
            self._touch(home, old.uid, DELETED)
            if self.of(calendar.id, event.uid):
                event = replace(event, uid=new_uid())
            others = [replace(item, uid=event.uid) for item in others]
        self.replace_uid(calendar.id, event.uid, [event, *others])
        self._touch(calendar, event.uid, CHANGED if home.id == calendar.id else NEW)
        return self._saved(calendar, event)

    def _save_later(self, home: Calendar, calendar: Calendar, old: Event, given: Event, at: datetime) -> dict[str, Any]:  # fmt: skip
        """The series ends the day before, and a new one begins."""
        event = self._in_zone(old, given)
        rule = event.rule
        if rule and rule["count"] and old.rule and rule["count"] == old.rule["count"]:
            before = sum(1 for start in replace(old, skipped=(), more=()).repeats(old.start.date(), at.date()) if start < at)  # fmt: skip
            rule = {**rule, "count": max(1, rule["count"] - before)}
        self._cut(home, old, at)
        self._room(calendar.id)
        described = self.described(home.id)
        self.keep_zones(calendar.id, {event.zone: described[event.zone]} if event.zone in described else {})
        event = replace(event, uid=new_uid(), raw=old.raw, rule=with_end(rule, event.start))
        self.put(calendar.id, [event])
        self._touch(calendar, event.uid, NEW)
        return self._saved(calendar, event)

    def _cut(self, calendar: Calendar, old: Event, at: datetime) -> None:
        """Let a series end before one of its repeats."""
        name = old.name(at)
        if old.rule:
            until = (at.date() - timedelta(days=1)).isoformat()
            rule = {**old.rule, "count": 0, "until": min(old.rule["until"] or until, until)}
        else:
            rule = None
        self.put(calendar.id, [replace(old, rule=rule, more=tuple(text for text in old.more if text < name))])
        for item in self.of(calendar.id, old.uid):
            if item.moment >= name:
                self._database.write("DELETE FROM calendar_events WHERE id = ?", item.id)
        self._touch(calendar, old.uid, CHANGED)

    def _leave_out(self, calendar: Calendar, event: Event, name: str) -> None:
        """Take one repeat away, whether it was changed before or not."""
        self._database.write("DELETE FROM calendar_events WHERE calendar = ? AND uid = ? AND moment = ?", calendar.id, event.uid, name)  # fmt: skip
        for main in self.of(calendar.id, event.uid):
            if not main.moment:
                self.put(calendar.id, [replace(main, skipped=tuple(dict.fromkeys((*main.skipped, name))))])

    def remove(self, event_id: int, at: str, scope: str) -> None:
        with self._database.transaction():
            event = self.one(event_id)
            calendar = self._writable(event.calendar)
            if event.moment or (scope == ONE and at):
                self._leave_out(calendar, event, event.moment or event.name(self._repeat(event, at)))
                if any(True for item in self.of(calendar.id, event.uid)):
                    return self._touch(calendar, event.uid, CHANGED)
            elif scope == LATER and at and (start := self._repeat(event, at)) > next(iter(self.starts(event, event.start.date(), start.date())), start):  # fmt: skip
                return self._cut(calendar, event, start)
            self.drop(calendar.id, event.uid)
            self._touch(calendar, event.uid, DELETED)

    def _checked(self, data: dict[str, Any]) -> Event:
        """Read what a page sent. Its times are those on this wall."""
        title, place = " ".join(_line(data, "title", MAX_TITLE).split()), _line(data, "place", MAX_PLACE)
        if not title:
            raise Problem("Enter a title.")
        all_day = data.get("all_day") is True
        start, finish = _time(data.get("start"), all_day), _time(data.get("finish"), all_day)
        if finish < start:
            raise Problem("It ends before it begins. Choose a later end.")
        if finish - start > timedelta(days=366 * 5):
            raise Problem("This takes longer than five years. Choose an earlier end.")
        reminders = data.get("reminders", [])
        if not isinstance(reminders, list) or len(reminders) > MAX_REMINDERS or any(type(item) is not int or not EARLIEST <= item <= LATEST for item in reminders):  # fmt: skip
            raise Problem(t("Choose up to {most} reminders.", most=MAX_REMINDERS))
        rule = check_rule(data.get("rule"))
        if rule and rule["until"] and date.fromisoformat(rule["until"]) < start.date():
            raise Problem("It stops repeating before it begins. Choose a later last day.")
        return Event(
            uid="", title=title, start=start, finish=finish, all_day=all_day, place=place, note=_line(data, "note", MAX_NOTE), rule=rule,
            reminders=tuple(sorted(set(reminders))),
        )  # fmt: skip


def new_uid() -> str:
    return f"{secrets.token_hex(16)}@veil"


def _rhythm(rule: dict[str, Any] | None) -> dict[str, Any] | None:
    """What a rule means, without the last day that was worked out from the number of repeats."""
    return {**rule, "until": "" if rule["count"] else rule["until"], "days": [tuple(pair) for pair in rule["days"]]} if rule else None  # fmt: skip


def _line(data: dict[str, Any], name: str, limit: int) -> str:
    value = data.get(name, "")
    if not isinstance(value, str) or len(value) > limit:
        raise Problem(
            t("This text is too long. There is room for {limit} letters.", limit=number_text(limit))
        )
    return value.strip()


def _name(value: object) -> str:
    name = " ".join(value.split()) if isinstance(value, str) else ""
    if not name or len(name) > MAX_NAME:
        raise Problem(t("Enter a name with up to {most} letters.", most=MAX_NAME))
    return name


def check_colour(value: object) -> str:
    if value not in COLOURS:
        raise Problem("Choose one of the colours.")
    return str(value)


def _whole(value: object) -> int:
    return value if type(value) is int and 0 < value < 2**53 else 0


def _time(value: object, all_day: bool) -> datetime:
    try:
        at = datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        at = None
    if at is None or at.tzinfo or not FIRST_YEAR <= at.year <= LAST_YEAR:
        raise Problem(
            t(
                "Choose a day between {first_year} and {last_year}.",
                first_year=FIRST_YEAR,
                last_year=LAST_YEAR,
            )
        )
    return midnight(at.date()) if all_day else at.replace(second=0, microsecond=0)


def _text(at: datetime) -> str:
    return at.isoformat(timespec="minutes")


def _calendar(row: sqlite3.Row) -> Calendar:
    return Calendar(
        row["id"], row["source"] or 0, row["kind"] or "local", row["name"], row["colour"], bool(row["shown"]), bool(row["remind"]),
        bool(row["writable"]), row["place"], row["mark"],
    )  # fmt: skip


def _event(row: sqlite3.Row) -> Event:
    rule = json.loads(row["rule"]) if row["rule"] else None
    if rule:
        rule["days"] = [tuple(pair) for pair in rule["days"]]
    return Event(
        uid=row["uid"], moment=row["moment"], title=row["title"], place=row["place"], note=row["note"], all_day=bool(row["all_day"]),
        start=read_moment(row["start"]), finish=read_moment(row["finish"]), zone=row["zone"], rule=rule, skipped=tuple(json.loads(row["skipped"])),
        more=tuple(json.loads(row["more"])), reminders=tuple(json.loads(row["reminders"])), raw=row["raw"], id=row["id"], calendar=row["calendar"],
    )  # fmt: skip
