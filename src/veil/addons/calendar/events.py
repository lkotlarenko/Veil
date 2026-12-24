# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What an event is, how it is read from a calendar file, and how it is written into one."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta, tzinfo
from typing import Any

from veil.addons.calendar import ics, zones
from veil.addons.calendar.rules import Effort, Unknown, between, midnight, read_rule, with_end, write_rule
from veil.addons.calendar.schema import (
    EARLIEST,
    FIRST_YEAR,
    LAST_YEAR,
    LATEST,
    MAX_EVENTS,
    MAX_NAME,
    MAX_NOTE,
    MAX_PLACE,
    MAX_RAW,
    MAX_REMINDERS,
    MAX_TITLE,
    MAX_UID,
)

OWN_ZONE = "Veil local time"  # Where this computer cannot tell the name of its zone.
NEVER = "9999-12-31"
MAX_DATES = 2000  # Single days that are left out or added.
_DURATION = re.compile(r"([+-])?P(?:(\d{1,4})W)?(?:(\d{1,5})D)?(?:T(?:(\d{1,5})H)?(?:(\d{1,6})M)?(?:(\d{1,7})S)?)?")  # fmt: skip
# These are kept in columns. Everything else stays as it is.
_KNOWN = {
    "UID", "SUMMARY", "LOCATION", "DESCRIPTION", "DTSTART", "DTEND", "DURATION", "RRULE", "EXDATE", "RDATE", "RECURRENCE-ID",
    "DTSTAMP", "LAST-MODIFIED",
}  # fmt: skip
Zones = Mapping[str, tzinfo]


@dataclass(frozen=True)
class Event:
    """Times are those of the clock in its ``zone``. An empty zone is the one of this computer.

    ``finish`` is the last day of an event that takes whole days. ``moment`` is empty, or the original start of the one repeat
    that this event replaces.
    """

    uid: str
    title: str
    start: datetime
    finish: datetime
    all_day: bool = False
    place: str = ""
    note: str = ""
    zone: str = ""
    moment: str = ""
    rule: dict[str, Any] | None = None
    skipped: tuple[str, ...] = ()
    more: tuple[str, ...] = ()
    reminders: tuple[int, ...] = ()
    raw: str = ""
    id: int = 0
    calendar: int = 0

    @property
    def length(self) -> timedelta:
        return self.finish - self.start

    def name(self, at: datetime) -> str:
        """How one repeat is called."""
        return moment(at, self.all_day)

    def repeats(self, first: date, last: date) -> Iterator[datetime]:
        """The starts of everything between two days that was not left out, by the clock of the event."""
        days = (self.finish.date() - self.start.date()).days + 1
        begin, end = _shifted(first, -days), _shifted(last, 1)
        if self.rule is None:
            found = [self.start] if begin <= self.start.date() <= end else []
        else:
            found = list(between(self.rule, self.start, begin, end))
        if self.more:
            found += [at for text in self.more if begin <= (at := read_moment(text)).date() <= end]
            found = sorted(set(found))
        left_out = set(self.skipped)
        return (at for at in found if self.name(at) not in left_out)

    def span(self) -> tuple[str, str]:
        """The days between which it can appear, with room for other time zones."""
        last = self.finish.date().isoformat()
        if self.rule:
            until = self.rule["until"]
            last = _shifted(date.fromisoformat(until), self.length.days + 1).isoformat() if until else NEVER
        for text in self.more:
            last = max(last, (read_moment(text) + self.length).date().isoformat())
        first = min([self.start, *(read_moment(text) for text in self.more)]).date()
        return _shifted(first, -1).isoformat(), last if last == NEVER else _shifted(date.fromisoformat(last), 1).isoformat()  # fmt: skip


def _shifted(day: date, days: int) -> date:
    try:
        return day + timedelta(days=days)
    except OverflowError:
        return day


def moment(at: datetime, all_day: bool) -> str:
    return at.date().isoformat() if all_day else at.isoformat(timespec="minutes")


def read_moment(text: str) -> datetime:
    return datetime.fromisoformat(text)


@dataclass
class Loaded:
    """What was in a file. ``left`` counts what Veil could not use."""

    name: str = ""
    events: list[Event] = field(default_factory=list)
    zones: dict[str, str] = field(default_factory=dict)
    left: int = 0


# --- Reading ---


class _Reader:
    def __init__(self, calendar: ics.Part, effort: Effort) -> None:
        self._effort = effort
        self._zones: dict[str, tzinfo] = {}
        self._texts: dict[str, str] = {}
        self.used: dict[str, str] = {}
        for part in [part for part in calendar.parts if part.name == "VTIMEZONE"][:200]:
            if zone := zones.described(part):
                self._zones[part.text("TZID")[: zones.MAX_NAME]] = zone
                self._texts[part.text("TZID")[: zones.MAX_NAME]] = ics.write(part).decode("utf-8")

    def _zone(self, name: str) -> tzinfo | None:
        name = name[: zones.MAX_NAME]
        if name in self._zones:
            self.used[name] = self._texts[name]
            return self._zones[name]
        return zones.known(name)

    def time(self, item: ics.Property, text: str | None = None) -> tuple[datetime, str, bool]:
        """A time, the name of its zone, and whether it is a whole day."""
        text = (item.value if text is None else text).strip()
        if item.parameters.get("VALUE", "").upper() == "DATE" or len(text) == 8:
            return _in_range(datetime.strptime(text[:8], "%Y%m%d")), "", True
        at = _in_range(datetime.strptime(text[:13], "%Y%m%dT%H%M"))
        if text.endswith(("Z", "z")):
            return at, "UTC", False
        name = item.parameters.get("TZID", "")[: zones.MAX_NAME]
        return at, name if name and name != OWN_ZONE and self._zone(name) else "", False

    def _in(self, zone: str, item: ics.Property, text: str | None = None) -> datetime:
        """The same time by the clock of another zone, usually the one of the start."""
        at, own, whole = self.time(item, text)
        if whole or own == zone:
            return at
        return zones.from_local(zones.to_local(at, self._zone(own) if own else None), self._zone(zone) if zone else None)  # fmt: skip

    def event(self, part: ics.Part) -> Event:
        begin = part.first("DTSTART")
        if begin is None:
            raise ValueError("no start")
        start, zone, all_day = self.time(begin)
        finish = start
        if end := part.first("DTEND"):
            finish = self._in(zone, end) - timedelta(days=1 if all_day else 0)
        elif length := part.first("DURATION"):
            finish = _in_range(start + _duration(length.value) - timedelta(days=1 if all_day else 0))
        finish = max(start, midnight(finish.date()) if all_day else finish)
        event = Event(
            uid=_uid(part, begin.value), title=_one_line(part.text("SUMMARY"))[:MAX_TITLE], place=part.text("LOCATION").strip()[:MAX_PLACE],
            note=part.text("DESCRIPTION").strip()[:MAX_NOTE], start=start, finish=finish, all_day=all_day, zone=zone,
        )  # fmt: skip
        if original := part.first("RECURRENCE-ID"):
            event = replace(event, moment=moment(self._in(zone, original), all_day))
        elif rule := part.first("RRULE"):
            read = read_rule(rule.value, lambda text: self._last_day(event, text))
            event = replace(
                event, rule=with_end(read, start, self._effort), skipped=self._dates(part, "EXDATE", event), more=self._dates(part, "RDATE", event),
            )  # fmt: skip
        elif part.first("RDATE"):
            event = replace(event, skipped=self._dates(part, "EXDATE", event), more=(event.name(start), *self._dates(part, "RDATE", event)))  # fmt: skip
        alarms: list[ics.Part] = []
        reminders: set[int] = set()
        for alarm in part.parts:
            minutes = _reminder(alarm)
            if minutes is None or len(reminders) >= MAX_REMINDERS:
                alarms.append(alarm)
            else:
                reminders.add(minutes)
        rest = ics.Part("VEVENT", [item for item in part.properties if item.name not in _KNOWN], alarms)
        raw = ics.write(rest).decode("utf-8") if rest.properties or rest.parts else ""
        return replace(event, reminders=tuple(sorted(reminders)), raw=raw if len(raw) <= MAX_RAW else "")

    def _dates(self, part: ics.Part, name: str, event: Event) -> tuple[str, ...]:
        found: list[str] = []
        for item in part.every(name):
            for text in item.value.split(","):
                if len(found) >= MAX_DATES:
                    raise ValueError("too many dates")
                at = self._in(event.zone, item, text.split("/")[0])
                # Some programs leave out a day instead of a time.
                found.append(moment(at if event.all_day or at.time() != at.min.time() or len(text.strip()) > 8 else datetime.combine(at, event.start.time()), event.all_day))  # fmt: skip
        return tuple(dict.fromkeys(found))

    def _last_day(self, event: Event, text: str) -> str:
        """The last day on which it can begin. The end of a rule is usually told in UTC."""
        at = self._in(event.zone, ics.Property("UNTIL", text))
        whole = len(text.strip()) == 8
        return _shifted(at.date(), 0 if whole or event.all_day or at.time() >= event.start.time() else -1).isoformat()  # fmt: skip


def _in_range(at: datetime) -> datetime:
    if not FIRST_YEAR <= at.year <= LAST_YEAR:
        raise ValueError("year")
    return at


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _uid(part: ics.Part, start: str) -> str:
    uid = part.text("UID").strip()
    if uid and len(uid) <= MAX_UID:
        return uid
    return hashlib.sha256("\n".join((uid, part.text("SUMMARY"), start)).encode()).hexdigest()


def _duration(text: str) -> timedelta:
    match = _DURATION.fullmatch(text.strip().upper())
    if not match or not any(match.groups()[1:]):
        raise ValueError("duration")
    weeks, days, hours, minutes, seconds = (int(value or 0) for value in match.groups()[1:])
    size = timedelta(weeks=weeks, days=days, hours=hours, minutes=minutes, seconds=seconds)
    return -size if match[1] == "-" else size


def _reminder(alarm: ics.Part) -> int | None:
    """Minutes before the start, if it is such a reminder. Mails and the like stay as they are."""
    trigger = alarm.first("TRIGGER")
    if alarm.name != "VALARM" or trigger is None or alarm.text("ACTION").upper() not in {"DISPLAY", "AUDIO"}:
        return None
    if trigger.parameters.get("RELATED", "").upper() == "END":
        return None
    try:
        minutes = int(-_duration(trigger.value).total_seconds() // 60)
    except (ValueError, OverflowError):
        return None
    return minutes if EARLIEST <= minutes <= LATEST else None


def load(data: bytes) -> Loaded:
    """Read a file from anywhere. What cannot be understood is counted and left out."""
    loaded, effort = Loaded(), Effort()
    found: dict[tuple[str, str], Event] = {}
    cancelled: dict[str, set[str]] = {}
    for calendar in ics.read(data).parts:
        if calendar.name != "VCALENDAR":
            continue
        loaded.name = (
            loaded.name or _one_line(calendar.text("X-WR-CALNAME") or calendar.text("NAME"))[:MAX_NAME]
        )
        reader = _Reader(calendar, effort)
        for part in calendar.parts:
            if part.name in {"VTIMEZONE", "VFREEBUSY"}:
                continue
            try:
                if part.name != "VEVENT":
                    raise ValueError("not an event")
                event = reader.event(part)
            except (ValueError, OverflowError, Unknown):
                loaded.left += 1
                continue
            if part.text("STATUS").upper() == "CANCELLED":
                if event.moment:
                    cancelled.setdefault(event.uid, set()).add(event.moment)
                continue
            found[event.uid, event.moment] = event
            if len(found) > MAX_EVENTS:
                raise ics.BadCalendar("there are too many events")
        loaded.zones |= reader.used
    for uid, moments in cancelled.items():
        if main := found.get((uid, "")):
            found[uid, ""] = replace(main, skipped=tuple(dict.fromkeys((*main.skipped, *sorted(moments)))))
    loaded.events = list(found.values())
    return loaded


# --- Writing ---


def _time(at: datetime, event: Event, zone: str) -> tuple[str, dict[str, str]]:
    if event.all_day:
        return at.strftime("%Y%m%d"), {"VALUE": "DATE"}
    text = at.strftime("%Y%m%dT%H%M%S")
    return (f"{text}Z", {}) if zone == "UTC" else (text, {"TZID": zone})


def _part(event: Event, zone: str, stamp: datetime, zone_of: tzinfo | None) -> ics.Part:
    part = ics.read(b"BEGIN:VCALENDAR\r\n" + event.raw.encode("utf-8") + b"END:VCALENDAR\r\n").parts[0].parts[0] if event.raw else ics.Part("VEVENT")  # fmt: skip
    rest, part.properties = part.properties, []

    def put(name: str, at: datetime) -> None:
        text, parameters = _time(at, event, zone)
        part.properties.append(ics.Property(name, text, parameters))

    part.put("UID", ics.escaped(event.uid))
    part.put("DTSTAMP", stamp.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ"))
    put("DTSTART", event.start)
    put("DTEND", event.finish + timedelta(days=1 if event.all_day else 0))
    if event.moment:
        put("RECURRENCE-ID", read_moment(event.moment))
    if event.rule:
        until = event.rule["until"]
        if until and not event.all_day:
            # The end has to be told in UTC, and it is the very last start.
            at = datetime.combine(date.fromisoformat(until), event.start.time())
            until = (at.replace(tzinfo=zone_of) if zone_of else at).astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
        part.put("RRULE", write_rule(event.rule, until.replace("-", "")))
    for name, moments in (("EXDATE", event.skipped), ("RDATE", event.more)):
        for text in moments:
            if name == "EXDATE" or read_moment(text) != event.start:
                put(name, read_moment(text))
    part.put("SUMMARY", ics.escaped(event.title))
    part.put("LOCATION", ics.escaped(event.place))
    part.put("DESCRIPTION", ics.escaped(event.note))
    part.properties += rest
    for minutes in event.reminders:
        sign = "-" if minutes >= 0 else ""
        part.parts.append(ics.Part("VALARM", [ics.Property("ACTION", "DISPLAY"), ics.Property("DESCRIPTION", ics.escaped(event.title) or "-"), ics.Property("TRIGGER", f"{sign}PT{abs(minutes)}M")]))  # fmt: skip
    return part


def write(events: Sequence[Event], described: Mapping[str, str], stamp: datetime, name: str = "") -> bytes:
    """Make a calendar file. ``described`` are the zones that files brought along."""
    parts: list[ics.Part] = []
    wanted: dict[str, ics.Part] = {}
    here = zones.local_name() or OWN_ZONE
    for event in events:
        zone = event.zone or here
        zone_of: tzinfo | None = None
        if event.zone in described:
            wanted[zone] = ics.read(b"BEGIN:VCALENDAR\r\n" + described[event.zone].encode("utf-8") + b"END:VCALENDAR\r\n").parts[0].parts[0]  # fmt: skip
            zone_of = zones.described(wanted[zone])
        elif event.zone:
            zone_of = zones.known(event.zone)
        if not event.all_day and zone not in wanted and zone != "UTC":
            wanted[zone] = zones.describe(zone, zone_of, stamp.year)
        parts.append(_part(event, zone, stamp, zone_of))
    return ics.write(ics.calendar([*wanted.values(), *parts], name))
