# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Events of calendar files: read, repeated and written again."""

from __future__ import annotations

import time
from datetime import date, datetime

import pytest

from tests.helpers import living_in
from veil.addons.calendar import events, ics
from veil.addons.calendar.events import Event

NOW = datetime(2026, 3, 9, 12, 0)


def file(*lines: str, before: str = "") -> bytes:
    return f"BEGIN:VCALENDAR\nVERSION:2.0\nX-WR-CALNAME:  My\\, calendar \n{before}BEGIN:VEVENT\nUID:1\n{chr(10).join(lines)}\nEND:VEVENT\nEND:VCALENDAR\n".encode()  # fmt: skip


def one(*lines: str, before: str = "") -> Event:
    (event,) = events.load(file(*lines, before=before)).events
    return event


def shown(event: Event, first: str = "2026-03-01", last: str = "2026-03-31") -> list[str]:
    return [event.name(at) for at in event.repeats(date.fromisoformat(first), date.fromisoformat(last))]


@pytest.mark.parametrize(("lines", "start", "finish", "all_day", "zone"), [
    (["DTSTART:20260310T090000", "DTEND:20260310T103000"], "2026-03-10T09:00", "2026-03-10T10:30", False, ""),
    (["DTSTART:20260310T090000Z", "DURATION:P1DT1H30M"], "2026-03-10T09:00", "2026-03-11T10:30", False, "UTC"),
    (["DTSTART;VALUE=DATE:20260310", "DTEND;VALUE=DATE:20260313"], "2026-03-10T00:00", "2026-03-12T00:00", True, ""),
    (["DTSTART;VALUE=DATE:20260310"], "2026-03-10T00:00", "2026-03-10T00:00", True, ""),
    (["DTSTART;VALUE=DATE:20260310", "DURATION:P1W"], "2026-03-10T00:00", "2026-03-16T00:00", True, ""),
    (["DTSTART:20260310T090000", "DTEND:20260301T090000"], "2026-03-10T09:00", "2026-03-10T09:00", False, ""),
    (["DTSTART;TZID=Nowhere:20260310T090000"], "2026-03-10T09:00", "2026-03-10T09:00", False, ""),
])  # fmt: skip
def test_times(lines: list[str], start: str, finish: str, all_day: bool, zone: str) -> None:
    event = one("SUMMARY:x", *lines)
    assert (event.start.isoformat()[:16], event.finish.isoformat()[:16], event.all_day, event.zone) == (start, finish, all_day, zone)  # fmt: skip


def test_the_words_of_an_event() -> None:
    loaded = events.load(file("SUMMARY:Lunch\\n with <b>Ada</b>", "LOCATION:Main St 1\\, Town", "DESCRIPTION:a\\nb", "DTSTART:20260310T090000"))  # fmt: skip
    (event,) = loaded.events
    assert (loaded.name, event.title, event.place, event.note) == ("My, calendar", "Lunch with <b>Ada</b>", "Main St 1, Town", "a\nb")  # fmt: skip


def test_single_days_are_left_out_added_and_replaced() -> None:
    data = file(
        "SUMMARY:Class", "DTSTART:20260302T090000", "DTEND:20260302T100000", "RRULE:FREQ=WEEKLY;UNTIL=20260330T080000Z",
        "EXDATE:20260309T090000", "EXDATE;VALUE=DATE:20260316", "RDATE:20260304T110000", "END:VEVENT", "BEGIN:VEVENT", "UID:1", "SUMMARY:Class outside",
        "RECURRENCE-ID:20260323T090000", "DTSTART:20260324T150000",
    )  # fmt: skip
    main, other = events.load(data).events
    assert shown(main)[:3] == ["2026-03-02T09:00", "2026-03-04T11:00", "2026-03-23T09:00"]
    assert (other.moment, other.title, other.rule) == ("2026-03-23T09:00", "Class outside", None)


def test_a_cancelled_repeat_is_left_out() -> None:
    lines = ("DTSTART:20260302T090000", "RRULE:FREQ=WEEKLY", "END:VEVENT", "BEGIN:VEVENT", "UID:1", "STATUS:CANCELLED", "RECURRENCE-ID:20260309T090000", "DTSTART:20260309T090000")  # fmt: skip
    (event,) = events.load(file(*lines)).events
    assert "2026-03-09T09:00" not in shown(event) and len(shown(event)) == 4
    assert events.load(file("STATUS:CANCELLED", "DTSTART:20260302T090000")).events == []


def test_the_end_of_a_rule_is_a_moment() -> None:
    """A repeat on the last day only counts if it begins before the end."""
    assert (
        shown(one("DTSTART:20260310T090000Z", "RRULE:FREQ=DAILY;UNTIL=20260312T085959Z"))[-1]
        == "2026-03-11T09:00"
    )
    assert (
        shown(one("DTSTART:20260310T090000Z", "RRULE:FREQ=DAILY;UNTIL=20260312T090000Z"))[-1]
        == "2026-03-12T09:00"
    )
    assert shown(one("DTSTART;VALUE=DATE:20260310", "RRULE:FREQ=DAILY;UNTIL=20260312"))[-1] == "2026-03-12"


def test_long_events_are_found_from_their_middle() -> None:
    event = one("DTSTART;VALUE=DATE:20260201", "DTEND;VALUE=DATE:20260401")
    assert shown(event, "2026-03-10", "2026-03-10") == ["2026-02-01"]
    assert event.span() == ("2026-01-31", "2026-04-01")
    assert one("DTSTART:20260201T100000", "RRULE:FREQ=DAILY").span()[1] == events.NEVER


def test_reminders_are_read_and_mails_are_kept() -> None:
    alarm = "BEGIN:VALARM\nACTION:{}\nTRIGGER{}\nEND:VALARM".format
    event = one(
        "DTSTART:20260310T090000", alarm("DISPLAY", ":-PT15M"), alarm("AUDIO", ":-P1D"), alarm("DISPLAY", ":PT9H"), alarm("EMAIL", ":-PT5M"),
        alarm("DISPLAY", ";RELATED=END:-PT5M"), alarm("DISPLAY", ";VALUE=DATE-TIME:20260309T080000Z"), alarm("DISPLAY", ":-P90D"), "X-OWN;A=b:c", "ATTENDEE:mailto:a@example.org",
    )  # fmt: skip
    assert event.reminders == (-540, 15, 1440)
    assert event.raw.count("BEGIN:VALARM") == 4 and "X-OWN;A=b:c" in event.raw and "ATTENDEE" in event.raw


def test_what_was_read_is_written_again() -> None:
    data = file(
        "SUMMARY:Caf\u00e9\\; x", "LOCATION:Here", "DESCRIPTION:a\\nb", "DTSTART;TZID=Own:20260302T090000", "DTEND;TZID=Own:20260302T100000", "RRULE:FREQ=WEEKLY;UNTIL=20260330T070000Z",
        "EXDATE;TZID=Own:20260309T090000", "RDATE;TZID=Own:20260304T110000", "X-OWN:1", "BEGIN:VALARM", "ACTION:DISPLAY", "TRIGGER:-PT15M", "END:VALARM", "BEGIN:VALARM", "ACTION:EMAIL", "TRIGGER:-PT5M", "END:VALARM",
        "END:VEVENT", "BEGIN:VEVENT", "UID:1", "RECURRENCE-ID;TZID=Own:20260316T090000", "DTSTART;TZID=Own:20260317T090000", "SUMMARY:Later",
        before="BEGIN:VTIMEZONE\nTZID:Own\nBEGIN:STANDARD\nDTSTART:19700101T000000\nTZOFFSETFROM:+0200\nTZOFFSETTO:+0200\nEND:STANDARD\nEND:VTIMEZONE\n",
    )  # fmt: skip
    first = events.load(data)
    assert list(first.zones) == ["Own"] and first.events[0].zone == "Own" and first.left == 0
    again = events.load(events.write(first.events, first.zones, NOW, first.name))
    assert (again.events, again.zones, again.name) == (first.events, first.zones, first.name)


@pytest.mark.parametrize("zone", ["", "America/New_York", "UTC"])
def test_an_event_of_this_computer_has_the_same_time_everywhere(zone: str) -> None:
    with living_in(zone):
        _same_time_everywhere(zone)


def _same_time_everywhere(zone: str) -> None:
    event = Event("1", "Here", datetime(2026, 7, 1, 9), datetime(2026, 7, 1, 10), rule=one("DTSTART:20260701T090000", "RRULE:FREQ=DAILY;COUNT=3").rule)  # fmt: skip
    data = events.write([event], {}, NOW)
    assert b"COUNT=3" in data
    if zone:  # Everybody knows UTC, so nothing has to be described.
        assert (b"BEGIN:VTIMEZONE" in data, b"DTSTART:20260701T090000Z" in data) == (
            zone != "UTC",
            zone == "UTC",
        )
    (again,) = events.load(data).events
    assert (again.start, again.finish, again.rule) == (event.start, event.finish, event.rule)
    day = Event("2", "Day", datetime(2026, 7, 1), datetime(2026, 7, 2), all_day=True)
    data = events.write([day], {}, NOW)
    assert b"VTIMEZONE" not in data and b"DTEND;VALUE=DATE:20260703" in data
    assert events.load(data).events == [day]


@pytest.mark.parametrize("lines", [
    [], ["DTSTART:"], ["DTSTART:tomorrow"], ["DTSTART:00010101T000000"], ["DTSTART:99990101T000000"], ["DTSTART:20261301T000000"], ["DTSTART:20260101T990000"],
    ["DTSTART:20260101T090000", "RRULE:FREQ=SECONDLY"], ["DTSTART:20260101T090000", "DURATION:forever"], ["DTSTART:20260101T090000", "DURATION:P99999D"],
    ["DTSTART:20260101T090000", "EXDATE:x"], ["DTSTART:20260101T090000", "RRULE:FREQ=DAILY", "EXDATE:" + ",".join(["20260101T090000"] * 3000)], ["DTSTART:20260101T090000", "RECURRENCE-ID:x"],
])  # fmt: skip
def test_events_without_sense_are_left_out(lines: list[str]) -> None:
    loaded = events.load(file(*lines))
    assert (loaded.events, loaded.left) == ([], 1) or lines[1:] == ["EXDATE:x"]


def test_thousands_of_endless_rules_end_soon(monkeypatch: pytest.MonkeyPatch) -> None:
    many = "END:VEVENT\nBEGIN:VEVENT\nDTSTART:19000101T090000\nRRULE:FREQ=DAILY;COUNT=5000;BYMONTH=2;BYMONTHDAY=30\n"
    started = time.process_time()
    loaded = events.load(
        b"BEGIN:VCALENDAR\nBEGIN:VEVENT\n" + many.encode() * 25_000 + b"END:VEVENT\nEND:VCALENDAR"
    )
    # It takes 8 seconds here and up to 16 on the computers of GitHub. The first number shows that the limit works.
    assert loaded.left > 20_000 and time.process_time() - started < 40


def test_too_many_events_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(events, "MAX_EVENTS", 10)
    many = "".join(f"BEGIN:VEVENT\nUID:{number}\nDTSTART:20260101\nEND:VEVENT\n" for number in range(11))
    with pytest.raises(ics.BadCalendar):
        events.load(f"BEGIN:VCALENDAR\n{many}END:VCALENDAR".encode())


def test_events_with_the_same_name_replace_each_other_and_others_get_one() -> None:
    data = b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:1\nSUMMARY:a\nDTSTART:20260101\nEND:VEVENT\nBEGIN:VEVENT\nUID:1\nSUMMARY:b\nDTSTART:20260101\nEND:VEVENT\nBEGIN:VEVENT\nDTSTART:20260101\nEND:VEVENT\nEND:VCALENDAR"  # fmt: skip
    first, second = events.load(data).events
    assert first.title == "b" and len(second.uid) == 64 and events.load(data).events[1].uid == second.uid
