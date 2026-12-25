# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Calendar files, repeating dates and time zones, also those that somebody made to do harm."""

from __future__ import annotations

import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from veil.addons.calendar import ics, rules, zones
from veil.core.errors import Problem

START = datetime(2026, 1, 5, 9, 0)  # A Monday.


def days(
    rule: str, start: datetime = START, first: str = "2026-01-01", last: str = "2026-12-31"
) -> list[str]:
    read = rules.with_end(rules.read_rule(rule, lambda text: f"{text[:4]}-{text[4:6]}-{text[6:8]}"), start)
    assert read is not None
    return [at.strftime("%m-%d") for at in rules.between(read, start, date.fromisoformat(first), date.fromisoformat(last))]  # fmt: skip


# --- The format ---


def test_a_file_keeps_everything_when_it_is_written_again() -> None:
    data = (
        b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nX-OWN;A=\"b:c;d\";E=f:x:y\r\nBEGIN:VEVENT\r\nUID:1\r\n"
        b"SUMMARY:Caf\xc3\xa9\\, then\\nhome\\; late \\\\\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
    )  # fmt: skip
    root = ics.read(data)
    assert ics.write(root.parts[0]) == data
    event = root.parts[0].parts[0]
    assert event.text("SUMMARY") == "Café, then\nhome; late \\"
    assert ics.escaped(event.text("SUMMARY")) == event.first("SUMMARY").value  # type: ignore[union-attr]
    assert root.parts[0].properties[1].parameters == {"A": "b:c;d", "E": "f"}


def test_long_lines_are_broken_between_letters_and_put_together_again() -> None:
    text = "é🙂" * 200
    written = ics.write(ics.calendar([ics.Part("VEVENT", [ics.Property("SUMMARY", text)])], "Größe"))
    assert all(len(line) <= 75 for line in written.split(b"\r\n"))
    for line in written.split(b"\r\n"):
        line.decode("utf-8")
    assert ics.read(written).parts[0].parts[0].text("SUMMARY") == text
    cut = "BEGIN:VCALENDAR\nSUMMARY:é".encode()
    assert ics.read(cut[:-1] + b"\n " + cut[-1:] + b"\nEND:VCALENDAR").parts[0].text("SUMMARY") == "é"


def test_a_text_never_becomes_another_line() -> None:
    event = ics.Part("VEVENT")
    event.put("SUMMARY", ics.escaped("a\r\nATTENDEE:b\rX:1\nEND:VEVENT\x00\x07"))
    event.put("X-RAW", "one\r\nEND:VCALENDAR", other="a\nb")
    (again,) = ics.read(ics.write(ics.calendar([event]))).parts[0].parts
    assert again.text("SUMMARY") == "a\nATTENDEE:b\nX:1\nEND:VEVENT"
    assert [item.name for item in again.properties] == ["SUMMARY", "X-RAW"]


def test_putting_a_property_replaces_all_of_that_name() -> None:
    part = ics.Part("VEVENT", [ics.Property("A", "1"), ics.Property("B", "2"), ics.Property("A", "3")])
    part.put("A", "4")
    assert [(item.name, item.value) for item in part.properties] == [("A", "4"), ("B", "2")]
    part.put("A", "")
    part.put("C", "5")
    assert [(item.name, item.value) for item in part.properties] == [("B", "2"), ("C", "5")]


@pytest.mark.parametrize("data", [
    b"", b"\n\n", b"<html><body>Log in</body></html>", b"hello", b"SUMMARY:x", b"BEGIN:VCARD\nEND:VCARD", b"BEGIN:VCALENDAR", b"BEGIN:VCALENDAR\nEND:VEVENT",
    b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nEND:VCALENDAR", b"END:VCALENDAR", b"\x00\x01\x02", b"BEGIN:VCALENDAR\n" + b"BEGIN:A\n" * 10 + b"END:A\n" * 10 + b"END:VCALENDAR",
    b"BEGIN:VCALENDAR\nSUMMARY:" + b"a" * (ics.MAX_LINE + 1) + b"\nEND:VCALENDAR",
    b"BEGIN:VCALENDAR\nSUMMARY:" + b"a\n " * (ics.MAX_LINE + 1) + b"\nEND:VCALENDAR",
])  # fmt: skip
def test_other_files_are_refused(data: bytes) -> None:
    with pytest.raises(ics.BadCalendar):
        ics.read(data)


def test_huge_files_are_refused_quickly(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ics.BadCalendar, match="too large"):
        ics.read(b"BEGIN:VCALENDAR\n" + b"\n" * ics.MAX_FILE)
    monkeypatch.setattr(ics, "MAX_PARTS", 50)
    with pytest.raises(ics.BadCalendar, match="too many parts"):
        ics.read(b"BEGIN:VCALENDAR\n" + b"BEGIN:VEVENT\nEND:VEVENT\n" * 60 + b"END:VCALENDAR")
    monkeypatch.setattr(ics, "MAX_PROPERTIES", 50)
    with pytest.raises(ics.BadCalendar, match="too many lines"):
        ics.read(b"BEGIN:VCALENDAR\n" + b"A:1\n" * 60 + b"END:VCALENDAR")


def test_a_broken_line_does_not_lose_the_rest() -> None:
    event = ics.read(b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nno value\n;:x\nA;=;B:1\nSUMMARY:ok \xff\nEND:VEVENT\nEND:VCALENDAR").parts[0].parts[0]  # fmt: skip
    assert event.text("SUMMARY") == "ok \ufffd" and event.first("A").parameters == {}  # type: ignore[union-attr]


# --- Repeating ---


@pytest.mark.parametrize(("rule", "expected"), [
    ("FREQ=DAILY;COUNT=3", ["01-05", "01-06", "01-07"]),
    ("FREQ=DAILY;INTERVAL=10;UNTIL=20260126T090000Z", ["01-05", "01-15", "01-25"]),
    ("FREQ=WEEKLY;BYDAY=MO,WE;COUNT=4", ["01-05", "01-07", "01-12", "01-14"]),
    ("FREQ=WEEKLY;INTERVAL=2;BYDAY=TU,SU;WKST=MO;COUNT=4", ["01-05", "01-06", "01-11", "01-20"]),
    ("FREQ=WEEKLY;INTERVAL=2;BYDAY=TU,SU;WKST=SU;COUNT=4", ["01-05", "01-06", "01-18", "01-20"]),
    ("FREQ=MONTHLY;COUNT=3", ["01-05", "02-05", "03-05"]),
    ("FREQ=MONTHLY;BYDAY=1MO;COUNT=3", ["01-05", "02-02", "03-02"]),
    ("FREQ=MONTHLY;BYDAY=-1FR;COUNT=3", ["01-05", "01-30", "02-27"]),
    ("FREQ=MONTHLY;BYMONTHDAY=-1;COUNT=4", ["01-05", "01-31", "02-28", "03-31"]),
    ("FREQ=MONTHLY;BYDAY=FR;BYMONTHDAY=13;COUNT=3", ["01-05", "02-13", "03-13"]),
    ("FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-1;COUNT=3", ["01-05", "01-30", "02-27"]),
    ("FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU", ["01-05", "03-29"]),
    ("FREQ=YEARLY;BYDAY=20MO", ["01-05", "05-18"]),
    ("FREQ=YEARLY;BYMONTHDAY=1;BYMONTH=5,7", ["01-05", "05-01", "07-01"]),
    ("FREQ=DAILY;BYMONTH=2;BYDAY=MO", ["01-05", "02-02", "02-09", "02-16", "02-23"]),
])  # fmt: skip
def test_rules_give_the_right_days(rule: str, expected: list[str]) -> None:
    assert days(rule) == expected


def test_a_month_without_the_day_is_left_out() -> None:
    assert days("FREQ=MONTHLY", datetime(2026, 1, 31, 9)) == ["01-31", "03-31", "05-31", "07-31", "08-31", "10-31", "12-31"]  # fmt: skip
    leap = rules.read_rule("FREQ=YEARLY", str)
    found = rules.between(leap, datetime(2024, 2, 29), date(2025, 1, 1), date(2033, 1, 1))
    assert [at.year for at in found] == [2028, 2032]


@pytest.mark.parametrize("rule", [
    "FREQ=DAILY;INTERVAL=3", "FREQ=WEEKLY;INTERVAL=3;BYDAY=MO,SA;WKST=SU", "FREQ=MONTHLY;INTERVAL=5;BYMONTHDAY=31", "FREQ=YEARLY;INTERVAL=3;BYDAY=1MO",
    "FREQ=MONTHLY;BYDAY=2TU", "FREQ=DAILY;INTERVAL=7;BYMONTH=6",
])  # fmt: skip
def test_looking_at_a_part_gives_the_same_as_looking_at_all(rule: str) -> None:
    read = rules.read_rule(rule, str)
    whole = list(rules.between(read, START, START.date(), date(2060, 1, 1)))
    assert whole == sorted(set(whole))
    for first in (date(2026, 1, 1), date(2031, 7, 9), date(2055, 2, 28)):
        last = first + timedelta(days=400)
        assert list(rules.between(read, START, first, last)) == [
            at for at in whole if first <= at.date() <= last
        ]


@pytest.mark.parametrize("rule", [
    "FREQ=DAILY;BYMONTHDAY=31;BYMONTH=2", "FREQ=MONTHLY;BYMONTHDAY=30;BYMONTH=2", "FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=30", "FREQ=DAILY;INTERVAL=1000;BYMONTH=2;BYMONTHDAY=30",
    "FREQ=WEEKLY;BYMONTH=1;BYSETPOS=300", "FREQ=DAILY;COUNT=5000;INTERVAL=1000", "FREQ=YEARLY;COUNT=5000;BYDAY=MO,TU,WE,TH,FR,SA,SU", "FREQ=MONTHLY;INTERVAL=1000",
    "FREQ=DAILY;COUNT=999999999;INTERVAL=999999999",
])  # fmt: skip
def test_rules_without_an_end_or_without_a_day_cost_nothing(rule: str) -> None:
    started = time.process_time()
    read = rules.with_end(rules.read_rule(rule, str), datetime(1, 1, 1))
    assert read is not None
    for year in (1, 1990, 2026, 2199, 9998):
        assert len(list(rules.between(read, datetime(1, 1, 1), date(year, 1, 1), date(year, 12, 31)))) <= 366
    assert time.process_time() - started < 2


@pytest.mark.parametrize("rule", [
    "", "FREQ=SECONDLY", "FREQ=HOURLY", "FREQ=DAILY;BYHOUR=1,2", "FREQ=DAILY;BYDAY=XX", "FREQ=DAILY;INTERVAL=0", "FREQ=DAILY;INTERVAL=-1", "FREQ=DAILY;COUNT=x",
    "FREQ=MONTHLY;BYMONTHDAY=99", "FREQ=MONTHLY;BYMONTH=-1", "FREQ=WEEKLY;UNTIL=nonsense", "FREQ=MONTHLY;BYMONTHDAY=" + "1," * 200 + "1",
])  # fmt: skip
def test_unknown_rules_are_refused(rule: str) -> None:
    with pytest.raises(rules.Unknown):
        rules.read_rule(rule, lambda text: text)


@pytest.mark.parametrize("given", [
    "daily", {}, {"freq": "hourly"}, {"freq": "daily", "interval": True}, {"freq": "daily", "interval": 1.5}, {"freq": "daily", "count": -1}, {"freq": "daily", "until": "soon"},
    {"freq": "daily", "until": 5}, {"freq": "weekly", "days": "MO"}, {"freq": "weekly", "days": [[0, 8]]}, {"freq": "weekly", "days": [[0]]}, {"freq": "weekly", "days": [["0", 1]]},
    {"freq": "monthly", "month_days": [0]}, {"freq": "monthly", "month_days": "1"}, {"freq": "yearly", "months": [-1]}, {"freq": "yearly", "positions": [None]},
])  # fmt: skip
def test_a_browser_cannot_send_any_rule(given: Any) -> None:
    with pytest.raises(Problem):
        rules.check_rule(given)


@pytest.mark.parametrize("rule", [
    "FREQ=DAILY", "FREQ=WEEKLY;INTERVAL=2;BYDAY=TU,SU;WKST=SU", "FREQ=MONTHLY;COUNT=5;BYDAY=-1FR", "FREQ=YEARLY;BYMONTH=1,3;BYMONTHDAY=-1,5;BYDAY=MO;BYSETPOS=-1,1",
])  # fmt: skip
def test_a_rule_is_written_as_it_was_read(rule: str) -> None:
    read = rules.read_rule(rule, str)
    assert rules.read_rule(rules.write_rule(read, ""), str) == read
    assert rules.write_rule({**read, "count": 0}, "20260101").count("UNTIL=20260101") == 1


# --- Time zones ---

BERLIN = b"""BEGIN:VCALENDAR
BEGIN:VTIMEZONE
TZID:Somewhere of its own
BEGIN:DAYLIGHT
DTSTART:19810329T020000
RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU
TZOFFSETFROM:+0100
TZOFFSETTO:+0200
END:DAYLIGHT
BEGIN:STANDARD
DTSTART:19961027T030000
RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU
TZOFFSETFROM:+0200
TZOFFSETTO:+0100
END:STANDARD
END:VTIMEZONE
END:VCALENDAR"""


@contextmanager
def living_in(zone: str) -> Iterator[None]:
    if sys.platform == "win32":
        pytest.skip("Windows cannot change the zone of one program.")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("TZ", zone)
        time.tzset()
        yield
    time.tzset()


@pytest.fixture
def new_york() -> Iterator[None]:
    with living_in("America/New_York"):
        yield


@pytest.fixture
def tokyo() -> Iterator[None]:
    with living_in("Asia/Tokyo"):
        yield


def test_a_described_zone_is_the_same_as_the_real_one() -> None:
    zone = zones.described(ics.read(BERLIN).parts[0].parts[0])
    assert zone is not None
    for month, day, hours in ((1, 5, 1), (3, 28, 1), (3, 30, 2), (7, 1, 2), (10, 24, 2), (10, 26, 1), (12, 31, 1)):  # fmt: skip
        at = datetime(2026, month, day, 12, tzinfo=zone)
        assert at.utcoffset() == timedelta(hours=hours), (month, day)
        assert at.astimezone(UTC).astimezone(zone) == at
        assert at.astimezone(UTC).astimezone(zone).replace(tzinfo=None) == at.replace(tzinfo=None)


@pytest.mark.parametrize("change", [
    (b"TZOFFSETTO:+0200", b"TZOFFSETTO:+9900"), (b"TZOFFSETTO:+0200", b"X:1"), (b"DTSTART:19810329T020000", b"DTSTART:soon"), (b"FREQ=YEARLY;BYMONTH=3", b"FREQ=SECONDLY;BYMONTH=3"),
])  # fmt: skip
def test_a_senseless_zone_is_no_zone(change: tuple[bytes, bytes]) -> None:
    assert zones.described(ics.read(BERLIN.replace(*change, 1)).parts[0].parts[0]) is None
    assert zones.described(ics.Part("VTIMEZONE")) is None


def test_a_zone_that_changes_every_day_costs_nothing() -> None:
    data = BERLIN.replace(b"RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU", b"RRULE:FREQ=DAILY")
    started = time.process_time()
    zones.described(ics.read(data).parts[0].parts[0])
    assert time.process_time() - started < 2


@pytest.mark.parametrize("name", ["../../etc/passwd", "/etc/passwd", "Europe/../../x", "", "C:\\x", "a" * 5000, "Europe/Berlin\x00", "."])  # fmt: skip
def test_a_name_of_a_zone_never_opens_another_file(name: str) -> None:
    assert zones.known(name) is None


def test_names_of_zones() -> None:
    assert zones.known("UTC") is UTC
    if zones.known("Europe/Berlin") is None:
        pytest.skip("This computer has no list of zones.")
    assert str(zones.known("/example.org/20260101_1/Europe/Berlin")) == "Europe/Berlin"
    assert zones.known("Europe/Nowhere") is None


def test_times_elsewhere_are_shown_by_the_clock_here(new_york: None) -> None:
    berlin = zones.described(ics.read(BERLIN).parts[0].parts[0])
    assert zones.to_local(datetime(2026, 7, 1, 15), berlin) == datetime(2026, 7, 1, 9)
    assert zones.to_local(datetime(2026, 3, 20, 15), berlin) == datetime(
        2026, 3, 20, 10
    )  # Only one of both changed.
    assert zones.from_local(datetime(2026, 7, 1, 9), berlin) == datetime(2026, 7, 1, 15)
    assert zones.to_local(datetime(2026, 7, 1, 15), UTC) == datetime(2026, 7, 1, 11)
    assert zones.to_local(datetime(2026, 7, 1, 15), None) == datetime(2026, 7, 1, 15)
    assert zones.to_local(datetime(1, 1, 1), berlin).year == 1
    assert zones.local_name() == "America/New_York"


def test_this_zone_is_described_for_others(new_york: None) -> None:
    part = zones.describe("Mine", None, 2026)
    zone = zones.described(ics.read(ics.write(ics.calendar([part]))).parts[0].parts[0])
    assert zone is not None
    for at in (datetime(2026, month, day, 12) for month in range(1, 13) for day in (1, 8, 15, 28)):
        assert zones.to_local(at, zone) == at
    assert ics.write(part).count(b"BYDAY=2SU") == 1 and ics.write(part).count(b"BYDAY=1SU") == 1


@pytest.mark.parametrize("name", ["Europe/Berlin", "America/New_York", "Australia/Sydney", "Asia/Kolkata", "America/Sao_Paulo"])  # fmt: skip
def test_known_zones_are_described_for_others(name: str) -> None:
    real = zones.known(name)
    if real is None:
        pytest.skip("This computer has no list of zones.")
    zone = zones.described(zones.describe(name, real, 2026))
    assert zone is not None
    at = datetime(2026, 1, 1, 0, 30)
    while at.year == 2026:
        assert at.replace(tzinfo=zone).utcoffset() == at.replace(tzinfo=real).utcoffset() or at.replace(tzinfo=real, fold=1).utcoffset() != at.replace(tzinfo=real).utcoffset(), at  # fmt: skip
        at += timedelta(hours=1)


def test_a_zone_without_changes_is_described_too(tokyo: None) -> None:
    zone = zones.described(zones.describe("Mine", None, 2026))
    assert zone is not None and zone.utcoffset(datetime(2026, 7, 1)) == timedelta(hours=9)
