# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Time zones of appointments. An empty name is the one of this computer.

Linux and macOS know all zones by name. Windows does not, and some programs use names of their own. Then the description
counts that calendar files bring along (VTIMEZONE).
"""

from __future__ import annotations

import os
import re
import zoneinfo
from bisect import bisect_right
from datetime import UTC, date, datetime, timedelta, tzinfo
from pathlib import Path

from veil.addons.calendar import ics
from veil.addons.calendar.rules import DAYS, Unknown, between, read_rule, write_rule

MAX_NAME = 120
_OFFSET = re.compile(r"([+-])([01]\d|2[0-3])([0-5]\d)([0-5]\d)?")
_KEY = re.compile(r"[A-Za-z0-9_+-]{1,40}(/[A-Za-z0-9_+-]{1,40}){0,3}")
_PLACE = re.compile(r"zoneinfo/(?:posix/|right/)?([A-Za-z0-9_+/-]+)$")
FIRST, LAST = date(1970, 1, 1), date(2100, 12, 31)


class DescribedZone(tzinfo):
    """A zone with the changes that a calendar file lists."""

    def __init__(self, name: str, changes: list[tuple[datetime, timedelta]], before: timedelta) -> None:
        self._name = name
        self._times = [at for at, _ in changes]  # By the clock on the wall.
        self._offsets = [before, *(offset for _, offset in changes)]

    def utcoffset(self, at: datetime | None) -> timedelta:
        return self._offsets[bisect_right(self._times, at.replace(tzinfo=None))] if at else self._offsets[-1]

    def dst(self, at: datetime | None) -> timedelta:
        return timedelta(0)

    def tzname(self, at: datetime | None) -> str:
        return self._name

    def fromutc(self, at: datetime) -> datetime:
        """Two rounds are enough, because a change is never longer than the time between two of them."""
        plain = at.replace(tzinfo=None)
        wall = plain + self.utcoffset(plain)
        return (plain + self.utcoffset(wall)).replace(tzinfo=self)


def _offset(text: str) -> timedelta:
    match = _OFFSET.fullmatch(text.strip())
    if not match:
        raise ValueError("offset")
    size = timedelta(hours=int(match[2]), minutes=int(match[3]), seconds=int(match[4] or 0))
    return -size if match[1] == "-" else size


def described(part: ics.Part) -> tzinfo | None:
    """Read VTIMEZONE. Returns nothing if it makes no sense."""
    changes: list[tuple[datetime, timedelta]] = []
    before: tuple[datetime, timedelta] | None = None
    try:
        for change in part.parts[:200]:
            offset, old = _offset(change.text("TZOFFSETTO")), _offset(change.text("TZOFFSETFROM"))
            start = datetime.strptime(change.text("DTSTART")[:15], "%Y%m%dT%H%M%S")
            times = [start]
            if rule := change.first("RRULE"):
                read = read_rule(rule.value, lambda text: f"{text[:4]}-{text[4:6]}-{text[6:8]}")
                times = list(between(read, start, max(FIRST, start.date()), LAST))
            for item in change.every("RDATE")[:200]:
                times += [datetime.strptime(text[:15], "%Y%m%dT%H%M%S") for text in item.value.split(",")[:200]]  # fmt: skip
            changes += [(at, offset) for at in times[:500]]
            if before is None or start < before[0]:
                before = start, old
    except (ValueError, Unknown, OverflowError):
        return None
    if before is None:
        return None
    changes.sort(key=lambda change: change[0])
    return DescribedZone(part.text("TZID")[:MAX_NAME], changes, before[1])


def known(name: str) -> tzinfo | None:
    """A zone that this computer knows by its name."""
    if name.upper() in {"UTC", "GMT", "Z", "ETC/UTC"}:
        return UTC
    name = name.rsplit("//", 1)[-1].lstrip("/")
    # Some programs put their own address in front, such as /example.org/20260101/Europe/Berlin.
    for start in range(min(4, name.count("/") + 1)):
        key = "/".join(name.split("/")[start:])
        if _KEY.fullmatch(key):
            try:
                return zoneinfo.ZoneInfo(key)
            except (zoneinfo.ZoneInfoNotFoundError, ValueError, OSError):
                continue
    return None


def local_name() -> str:
    """What the zone of this computer is called, if that is easy to find out."""
    for place in (os.environ.get("TZ", "").lstrip(":"), _linked()):
        if place and _KEY.fullmatch(place) and known(place) is not None:
            return place
    return ""


def _linked() -> str:
    try:
        match = _PLACE.search(os.path.realpath(Path("/etc/localtime")))
    except OSError:
        return ""
    return match[1] if match else ""


def to_local(at: datetime, zone: tzinfo | None) -> datetime:
    """The same moment by the clock on this wall. Without a zone, it is such a time already."""
    if zone is None:
        return at
    try:
        return at.replace(tzinfo=zone).astimezone().replace(tzinfo=None)
    except (OverflowError, OSError, ValueError):
        return at


def from_local(at: datetime, zone: tzinfo | None) -> datetime:
    if zone is None:
        return at
    try:
        return at.astimezone(zone).replace(tzinfo=None)
    except (OverflowError, OSError, ValueError):
        return at


# --- Describing a zone for others ---


def _clock_offset(at: datetime, zone: tzinfo | None) -> timedelta:
    """How far a clock is ahead of UTC. Without a zone, it is the one on this wall."""
    return (at.replace(tzinfo=zone) if zone else at).astimezone(zone).utcoffset() or timedelta(0)


def _written(offset: timedelta) -> str:
    minutes = int(offset.total_seconds() // 60)
    return f"{'-' if minutes < 0 else '+'}{abs(minutes) // 60:02}{abs(minutes) % 60:02}"


def describe(name: str, zone: tzinfo | None, year: int) -> ics.Part:
    """VTIMEZONE, worked out by looking at the clock through one year. Every change repeats on the same weekday of its month."""
    part = ics.Part("VTIMEZONE", [ics.Property("TZID", name)])
    year = min(max(year, 1971), 2037)
    day, end = datetime(year, 1, 1), datetime(year + 1, 1, 1)
    while day < end:
        old, new = _clock_offset(day, zone), _clock_offset(day + timedelta(days=1), zone)
        if old != new:
            quarters = (day + timedelta(minutes=15 * step) for step in range(1, 97))
            at = next(moment for moment in quarters if _clock_offset(moment, zone) != old)
            # The time that the old clock shows: going forward, Python only notices the change after the hour that never happens.
            part.parts.append(_change(at - max(new - old, timedelta(0)), old, new))
        day += timedelta(days=1)
    if not part.parts:
        offset = _clock_offset(day, zone)
        part.parts.append(_change(datetime(1970, 1, 1), offset, offset))
    return part


def _change(at: datetime, old: timedelta, new: timedelta) -> ics.Part:
    change = ics.Part("DAYLIGHT" if new > old else "STANDARD")
    if old != new:
        # Clocks change on the first to fourth, or on the last such day of a month.
        place = -1 if (at + timedelta(days=7)).month != at.month else (at.day - 1) // 7 + 1
        rule = read_rule(f"FREQ=YEARLY;BYMONTH={at.month};BYDAY={place}{DAYS[at.isoweekday() - 1]}", str)
        at = next(between(rule, at.replace(year=1970, month=1, day=1), date(1970, 1, 2), date(1970, 12, 31)))
        change.put("RRULE", write_rule(rule, ""))
    change.put("DTSTART", at.strftime("%Y%m%dT%H%M%S"))
    change.put("TZOFFSETFROM", _written(old))
    change.put("TZOFFSETTO", _written(new))
    return change
