# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Calendar: keeping, changing and finding events, reminders, files and dates of other addons."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from tests.conftest import Serve
from tests.helpers import PASSWORD, finish
from tests.test_inputs import upload
from veil.addons.calendar import book as book_module
from veil.addons.calendar.addon import CalendarAddon
from veil.addons.calendar.book import Book
from veil.addons.calendar.countdowns import Countdown, Countdowns
from veil.addons.calendar.schema import MAX_COUNTDOWNS, MIGRATIONS
from veil.addons.meds.addon import MedsAddon
from veil.app import Application
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.folders import Folders
from veil.core.notifications.notes import Reminder

START = datetime(2026, 3, 9, 12, 0)  # A Monday.
API = "/api/addons/calendar"
WEEKLY = {"freq": "weekly", "interval": 1, "days": [[0, 1]]}


class Clock:
    def __init__(self) -> None:
        self.at = START

    def __call__(self) -> float:
        return self.at.timestamp()

    def move(self, **by: float) -> None:
        self.at += timedelta(**by)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def app(folders: Folders, clock: Clock, monkeypatch: pytest.MonkeyPatch) -> Iterator[Application]:
    for addon in (CalendarAddon, MedsAddon):
        usual = addon.__init__
        monkeypatch.setattr(addon, "__init__", lambda self, context, usual=usual: usual(self, context, clock))
    found = Application(folders, addons=[CalendarAddon, MedsAddon], announce=lambda code: None)
    found.owner.set(PASSWORD)
    yield found
    found.close()


@pytest.fixture
def addon(app: Application) -> CalendarAddon:
    found = app.addons.addons["calendar"]
    assert isinstance(found, CalendarAddon)
    return found


@pytest.fixture
def book(addon: CalendarAddon) -> Book:
    return addon.book


def add(book: Book, title: str = "Class", start: str = "2026-03-09T09:00", finish: str = "2026-03-09T10:00", **more: Any) -> dict[str, Any]:  # fmt: skip
    return book.save({"calendar": 1, "title": title, "start": start, "finish": finish, **more})


def change(book: Book, shown: dict[str, Any], **more: Any) -> dict[str, Any]:
    """What the form of a page sends."""
    detail = book.detail(shown["id"], shown["moment"])
    names = ("id", "moment", "calendar", "title", "place", "note", "all_day", "start", "finish", "reminders")
    return book.save({**{name: detail[name] for name in names}, "rule": detail["rule"], **more})


def seen(book: Book, first: str = "2026-03-01", last: str = "2026-03-31") -> list[str]:
    found, more = book.between(date.fromisoformat(first), date.fromisoformat(last))
    assert not more
    return sorted(f"{item['start'][5:]} {item['title']}" for item in found)


def at(book: Book, day: str) -> dict[str, Any]:
    (item,) = (item for item in book.between(date.fromisoformat(day), date.fromisoformat(day))[0])
    return item


# --- Events ---


def test_an_event_is_kept_as_it_was_entered(book: Book) -> None:
    saved = add(book, " Lunch  with Ada ", place=" Main St ", note="Bring\nthe book", reminders=[60, 15, 15])
    detail = book.detail(saved["id"], "")
    assert (detail["title"], detail["place"], detail["note"], detail["reminders"]) == ("Lunch with Ada", "Main St", "Bring\nthe book", [15, 60])  # fmt: skip
    assert (detail["start"], detail["finish"], detail["rule"], detail["moment"]) == ("2026-03-09T09:00", "2026-03-09T10:00", None, "")  # fmt: skip
    days = add(book, "Trip", "2026-03-30", "2026-04-02", all_day=True)
    assert (days["start"], days["finish"]) == ("2026-03-30", "2026-04-02")
    assert (
        seen(book, "2026-04-02", "2026-04-02") == ["03-30 Trip"]
        and seen(book, "2026-04-03", "2026-04-03") == []
    )


@pytest.mark.parametrize("wrong", [
    {"title": " "}, {"title": 5}, {"title": "x" * 501}, {"note": "x" * 20_001}, {"start": "soon"}, {"start": None}, {"finish": "2026-03-09T08:59"}, {"start": "1850-01-01T00:00"},
    {"start": "2026-03-09T09:00+01:00"}, {"finish": "2199-01-01T00:00"}, {"reminders": "15"}, {"reminders": [1.5]}, {"reminders": [10**6]}, {"reminders": list(range(6))},
    {"rule": {"freq": "hourly"}}, {"rule": {"freq": "daily", "until": "2026-03-08"}}, {"calendar": 99}, {"calendar": "1"}, {"calendar": True}, {"id": 99}, {"id": "x"}, {"id": 2**70},
])  # fmt: skip
def test_wrong_events_are_refused(book: Book, wrong: dict[str, Any]) -> None:
    with pytest.raises(Problem):
        book.save({"calendar": 1, "title": "x", "start": "2026-03-09T09:00", "finish": "2026-03-09T10:00", **wrong})  # fmt: skip
    assert seen(book) == []


# --- Repeats ---


def test_only_one_repeat_is_changed(book: Book) -> None:
    add(book, rule=WEEKLY)
    changed = change(book, at(book, "2026-03-16"), scope="one", title="Exam", start="2026-03-17T14:00", finish="2026-03-17T15:00")  # fmt: skip
    assert seen(book) == ["03-09T09:00 Class", "03-17T14:00 Exam", "03-23T09:00 Class", "03-30T09:00 Class"]
    change(book, changed, title="Long exam")
    assert seen(book)[1] == "03-17T14:00 Long exam"
    book.remove(changed["id"], changed["moment"], "one")
    assert seen(book) == ["03-09T09:00 Class", "03-23T09:00 Class", "03-30T09:00 Class"]


def test_all_repeats_move_by_the_same_time(book: Book) -> None:
    add(book, rule=WEEKLY)
    change(book, at(book, "2026-03-16"), scope="one", title="Exam")
    book.remove(at(book, "2026-03-23")["id"], "2026-03-23T09:00", "one")
    moved = change(book, at(book, "2026-03-30"), scope="all", title="Course", start="2026-03-30T10:30", finish="2026-03-30T12:00")  # fmt: skip
    assert seen(book) == ["03-09T10:30 Course", "03-16T09:00 Exam", "03-30T10:30 Course"]
    assert moved["finish"] == "2026-03-09T12:00"


def test_another_rhythm_forgets_what_was_different(book: Book) -> None:
    add(book, rule=WEEKLY)
    change(book, at(book, "2026-03-16"), scope="one", title="Exam")
    change(book, at(book, "2026-03-09"), scope="all", rule={"freq": "monthly"})
    assert seen(book, last="2026-05-31") == ["03-09T09:00 Class", "04-09T09:00 Class", "05-09T09:00 Class"]


def test_this_and_all_later_ones(book: Book) -> None:
    add(book, rule={**WEEKLY, "count": 5})
    change(book, at(book, "2026-03-30"), scope="one", title="Exam")
    change(book, at(book, "2026-03-23"), scope="later", title="Course", start="2026-03-23T11:00", finish="2026-03-23T12:00")  # fmt: skip
    assert seen(book, last="2026-06-30") == ["03-09T09:00 Class", "03-16T09:00 Class", "03-23T11:00 Course", "03-30T11:00 Course", "04-06T11:00 Course"]  # fmt: skip
    book.remove(at(book, "2026-03-30")["id"], "2026-03-30T11:00", "later")
    assert seen(book, last="2026-06-30") == ["03-09T09:00 Class", "03-16T09:00 Class", "03-23T11:00 Course"]
    book.remove(
        at(book, "2026-03-09")["id"], "2026-03-09T09:00", "later"
    )  # From the first one on, that is all.
    assert seen(book) == ["03-23T11:00 Course"]
    assert len(book.all(1)) == 1


def test_removing_everything(book: Book) -> None:
    add(book, rule=WEEKLY)
    exam = change(book, at(book, "2026-03-16"), scope="one", title="Exam")
    book.remove(at(book, "2026-03-09")["id"], "2026-03-09T09:00", "all")
    assert seen(book) == [] and book.all(1) == []
    with pytest.raises(Problem, match="no longer"):
        book.detail(exam["id"], "")


@pytest.mark.parametrize("moment", ["2026-03-10T09:00", "2026-03-16", "nonsense", "2026-03-16T09:00+00:00", "9999-12-31T00:00"])  # fmt: skip
def test_a_repeat_that_does_not_exist(book: Book, moment: str) -> None:
    saved = add(book, rule=WEEKLY)
    for action in (lambda: book.detail(saved["id"], moment), lambda: book.remove(saved["id"], moment, "one")):
        with pytest.raises(Problem, match="no longer"):
            action()
    assert len(seen(book)) == 4


def test_an_event_moves_to_another_calendar(book: Book) -> None:
    other = book.add_calendar("Work", "blue")
    add(book, rule=WEEKLY)
    change(book, at(book, "2026-03-16"), scope="one", title="Exam")
    change(book, at(book, "2026-03-09"), scope="all", calendar=other.id)
    assert book.all(1) == [] and len(book.all(other.id)) == 2 and "03-16T09:00 Exam" in seen(book)
    with pytest.raises(Problem, match="stays"):
        change(book, at(book, "2026-03-16"), calendar=1)


def test_a_meeting_elsewhere_keeps_its_zone(book: Book) -> None:
    from veil.addons.calendar import events

    data = b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:far\nSUMMARY:Call\nDTSTART:20260311T150000Z\nDTEND:20260311T160000Z\nRRULE:FREQ=WEEKLY\nEND:VEVENT\nEND:VCALENDAR"  # fmt: skip
    book.put(1, events.load(data).events)
    here = at(book, "2026-03-11")
    start = datetime.fromisoformat(here["start"]) + timedelta(hours=1)
    change(book, here, scope="all", title="Long call", start=start.isoformat(), finish=(start + timedelta(hours=2)).isoformat())  # fmt: skip
    (event,) = book.all(1)
    assert (event.zone, event.start, event.finish) == ("UTC", datetime(2026, 3, 11, 16), datetime(2026, 3, 11, 18))  # fmt: skip


# --- Calendars ---


def test_calendars_are_named_hidden_and_removed(book: Book, clock: Clock) -> None:
    assert [calendar.name for calendar in book.calendars()] == ["My calendar"]
    work = book.add_calendar(" Work ", "blue")
    add(book, "Meeting", calendar=work.id)
    assert book.change_calendar(work.id, {"shown": False}).name == "Work" and seen(book) == []
    changed = book.change_calendar(work.id, {"shown": True, "colour": "red", "name": "Job"})
    assert (changed.name, changed.colour, changed.shown) == ("Job", "red", True) and len(seen(book)) == 1
    book.remove_calendar(work.id)
    assert seen(book) == []
    for wrong in ({"name": ""}, {"name": "x" * 101}, {"colour": "#ff0000"}, {"colour": None}):
        with pytest.raises(Problem):
            book.change_calendar(1, wrong)


def test_calendars_have_limits(book: Book, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(book_module, "MAX_CALENDARS", 1)
    with pytest.raises(Problem, match="up to 1"):
        book.add_calendar("Work", "blue")
    monkeypatch.setattr(book_module, "MAX_EVENTS", 1)
    saved = add(book, rule=WEEKLY)
    with pytest.raises(Problem, match="room"):
        add(book)
    with pytest.raises(Problem, match="room"):
        change(book, {**saved, "moment": "2026-03-16T09:00"}, scope="later")
    monkeypatch.setattr(book_module, "MAX_SHOWN", 3)
    found, more = book.between(date(2026, 3, 1), date(2026, 12, 31))
    assert len(found) == 3 and more


# --- Reminders ---


def reminders(app: Application) -> list[Reminder]:
    return [Reminder(topic=row["topic"], title=row["title"], key=row["key"], at=row["at"]) for row in app.database.read("SELECT * FROM notifications_reminders ORDER BY at")]  # fmt: skip


@pytest.fixture
def telling(app: Application, addon: CalendarAddon) -> list[Any]:
    """Whatever the addon wants to say at a time."""
    planned: list[Any] = []
    addon.context.remind = lambda reminder: planned.append(reminder) or True  # type: ignore[method-assign,func-returns-value]
    addon.context.cancel_reminder = lambda key: planned.append(None)  # type: ignore[method-assign]
    return planned


def test_the_next_reminder_is_planned(
    addon: CalendarAddon, book: Book, clock: Clock, telling: list[Any]
) -> None:
    add(book, "Over", reminders=[15])
    add(book, "Course", "2026-03-09T18:00", "2026-03-09T19:00", rule=WEEKLY, reminders=[15, 1440])
    add(book, "Trip", "2026-03-11", "2026-03-12", all_day=True, reminders=[-540, 360])
    expected = ["03-09 17:45", "03-10 18:00", "03-11 09:00", "03-15 18:00", "03-16 17:45"]
    for text in expected:
        addon.plan_reminders(clock())
        due = datetime.fromtimestamp(telling[-1].at)
        assert due.strftime("%m-%d %H:%M") == text
        clock.at = due
        note = addon.reminder_due(telling[-1])
        assert note is not None and note.title == "Something is coming up"
    book.remove(at(book, "2026-03-16")["id"], "", "all")
    addon.plan_reminders(clock())
    assert telling[-1] is None


def test_what_a_reminder_says(addon: CalendarAddon, book: Book, clock: Clock, telling: list[Any]) -> None:
    add(book, "Dentist", "2026-03-09T13:00", "2026-03-09T14:00", reminders=[15])
    addon.plan_reminders(clock())
    planned = telling[-1]
    clock.at = datetime.fromtimestamp(planned.at)
    note = addon.reminder_due(planned)
    assert note is not None and (note.title, note.text, note.private) == ("Something is coming up", "In 15 minutes", "Dentist")  # fmt: skip
    assert note.path.startswith("event/") and ":" not in note.path
    add(book, "Lunch", "2026-03-09T12:55", "2026-03-09T13:30", reminders=[10])
    addon.context.settings.set("titles", True)
    note = addon.reminder_due(planned)
    assert note is not None and (note.title, note.text, note.private) == ("Lunch, Dentist", "2 events. The first one: in 10 minutes", "")  # fmt: skip
    clock.move(hours=1)  # Veil was off for a while.
    note = addon.reminder_due(planned)
    assert note is not None and note.text == "2 events. The first one: now"
    clock.move(hours=3)
    assert addon.reminder_due(planned) is None
    book.change_calendar(1, {"remind": False})
    addon.plan_reminders(clock())
    assert telling[-1] is None


# --- Files ---


def test_a_file_becomes_a_calendar_and_a_calendar_a_file(app: Application, addon: CalendarAddon, serve: Serve) -> None:  # fmt: skip
    browser = serve(app)
    browser.login()
    data = b"BEGIN:VCALENDAR\nX-WR-CALNAME:Birthdays\nBEGIN:VEVENT\nUID:a\nSUMMARY:Ada\nDTSTART;VALUE=DATE:20250310\nRRULE:FREQ=YEARLY\nEND:VEVENT\nBEGIN:VTODO\nUID:b\nEND:VTODO\nEND:VCALENDAR"  # fmt: skip
    file = upload(browser, "birthdays.ics", data).json["file"]
    assert file["kind"] == "calendar"
    job = finish(app.jobs, browser.post(f"{API}/import", {"files": [file["ref"]]}).json["job"]["id"])
    assert (job.result["events"], job.result["left"], job.result["name"]) == (1, 1, "Birthdays")
    items = browser.get(f"{API}/range?first=2026-03-01&last=2026-03-31").json["events"]
    assert [(item["title"], item["start"]) for item in items] == [("Ada", "2026-03-10")]
    exported = browser.get(f"{API}/export?calendar={job.result['calendar']}").json
    assert exported["name"] == "Birthdays.ics" and "RRULE:FREQ=YEARLY" in exported["text"]
    file = upload(browser, "again.ics", exported["text"].encode()).json["file"]
    finish(app.jobs, browser.post(f"{API}/import", {"files": [file["ref"]], "calendar": 1}).json["job"]["id"])
    assert addon.book.count(1) == 1
    single = browser.get(f"{API}/export?event={items[0]['id']}").json
    assert single["name"] == "Ada.ics" and single["text"].count("BEGIN:VEVENT") == 1


@pytest.mark.parametrize("data", [b"hello", b"<html></html>", b"BEGIN:VCALENDAR\nEND:VCALENDAR", b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nEND:VEVENT\nEND:VCALENDAR"])  # fmt: skip
def test_other_files_change_nothing(
    app: Application, addon: CalendarAddon, serve: Serve, data: bytes
) -> None:
    browser = serve(app)
    browser.login()
    file = upload(browser, "x.ics", data).json["file"]
    job = finish(app.jobs, browser.post(f"{API}/import", {"files": [file["ref"]]}).json["job"]["id"])
    assert job.state == "failed" and len(addon.book.calendars()) == 1


# --- Others ---


def test_dates_of_other_tools_only_appear_when_somebody_wants_them(app: Application, serve: Serve) -> None:
    meds = app.addons.addons["meds"]
    assert isinstance(meds, MedsAddon)
    meds.cabinet.save({"name": "Ibuprofen", "strength": 400, "unit": "mg", "form": "tablet", "colour": "teal", "note": "", "stock": None, "low": 0, "remind": False,
                       "plan": {"kind": "times", "times": [{"at": "20:00", "amount": 1}], "days": {"kind": "all"}, "from": "2026-03-01", "until": ""}})  # fmt: skip
    browser = serve(app)
    browser.login()
    where = f"{API}/range?first=2026-03-09&last=2026-03-10"
    assert browser.get(where).json["events"] == []
    offered = browser.get(f"{API}/state").json["overlays"]
    assert {(item["source"], item["feed"], item["colour"]) for item in offered} == {("meds", "doses", ""), ("meds", "refills", ""), ("veil", "backups", "")}  # fmt: skip
    browser.post(f"{API}/overlay", {"source": "meds", "feed": "doses", "colour": "pink"})
    (first, _) = browser.get(where).json["events"]
    assert (first["title"], first["start"], first["colour"], first["href"], first["id"]) == ("Ibuprofen 400 mg", "2026-03-09T20:00", "pink", "meds/day/2026-03-09", 0)  # fmt: skip
    browser.post(f"{API}/overlay", {"source": "meds", "feed": "doses", "colour": ""})
    assert browser.get(where).json["events"] == []
    for wrong in ({"source": "meds", "feed": "x", "colour": "pink"}, {"source": "x", "feed": "doses", "colour": "pink"}):  # fmt: skip
        assert browser.post(f"{API}/overlay", wrong).status == 404
    assert (
        browser.post(f"{API}/overlay", {"source": "meds", "feed": "doses", "colour": "url(x)"}).status == 400
    )


@pytest.mark.parametrize("query", ["first=2026-01-01&last=2028-01-01", "first=2026-01-02&last=2026-01-01", "first=x&last=y", "", "first=0001-01-01&last=0001-01-02"])  # fmt: skip
def test_nobody_can_ask_for_everything(app: Application, serve: Serve, query: str) -> None:
    browser = serve(app)
    browser.login()
    assert browser.get(f"{API}/range?{query}").status in {400, 404}


def test_the_search_and_the_homepage(
    app: Application, addon: CalendarAddon, book: Book, serve: Serve
) -> None:
    from veil.core.finding import Query

    assert addon.glance("next") is None
    add(book, "Holiday", "2026-03-01", "2026-03-20", all_day=True)
    glance = addon.glance("next")
    assert glance is not None and (glance.value, glance.text) == ("Continues", "Holiday")
    add(book, "Café with Ada", "2026-03-09T14:00", "2026-03-09T15:00", rule=WEEKLY, place="Old town")
    glance = addon.glance("next")
    assert glance is not None and (glance.value, glance.text, glance.path) == ("In 2 hours", "Café with Ada", "day/2026-03-09")  # fmt: skip
    (found,) = addon.find_items(Query.of("cafe town"))
    assert (found.title, found.text) == ("Café with Ada", "March 9, 2026")
    assert addon.find_items(Query.of("nothing")) == []
    book.change_calendar(1, {"shown": False})
    assert addon.find_items(Query.of("cafe")) == [] and addon.glance("next") is None


def test_every_page_hears_of_changes(app: Application, serve: Serve) -> None:
    browser = serve(app)
    browser.login()
    told: list[Any] = []
    app.addons.addons["calendar"].context.tell_pages = lambda data=None: told.append(data)  # type: ignore[method-assign]
    saved = browser.post(f"{API}/save", {"calendar": 1, "title": "x", "start": "2026-03-09T09:00", "finish": "2026-03-09T10:00"}).json["event"]  # fmt: skip
    assert browser.get(f"{API}/event/{saved['id']}?at=").json["event"]["title"] == "x"
    assert browser.post(f"{API}/remove", {"id": saved["id"]}).status == 200 and len(told) == 2
    assert browser.get(f"{API}/event/{saved['id']}?at=").status == 404


# --- Countdowns ---


@pytest.mark.parametrize(
    ("day", "yearly", "today", "goal"),
    [
        ("2026-12-24", False, "2026-03-09", "2026-12-24"),
        ("2020-01-05", False, "2026-03-09", "2020-01-05"),
        ("1990-03-09", True, "2026-03-09", "2026-03-09"),
        ("1990-03-08", True, "2026-03-09", "2027-03-08"),
        ("2000-02-29", True, "2026-01-01", "2026-02-28"),
        ("2000-02-29", True, "2027-12-01", "2028-02-29"),
        ("2030-05-01", True, "2026-03-09", "2030-05-01"),
    ],
)
def test_when_a_countdown_ends(day: str, yearly: bool, today: str, goal: str) -> None:
    assert Countdown(1, "x", day, yearly).goal(date.fromisoformat(today)).isoformat() == goal


def test_countdowns_are_kept_and_limited(tmp_path: Path) -> None:
    database = Database(tmp_path / "x.db")
    database.migrate({"tool/calendar": MIGRATIONS})
    kept = Countdowns(database)
    kept.save(0, {"name": "  Summer \n holidays ", "day": "2026-07-20"})
    kept.save(0, {"name": "Birthday", "day": "1990-03-11", "yearly": True})
    kept.save(0, {"name": "Over", "day": "2026-03-01"})
    found = kept.next(date(2026, 3, 9))
    assert found is not None and (found[0].name, found[1]) == ("Birthday", 2)
    assert kept.all()[0].name == "Summer holidays"
    kept.save(1, {"name": "Sea", "day": "2026-03-10"})
    kept.remove(2)
    assert [one.name for one in kept.all()] == ["Sea", "Over"]
    for wrong in ({"name": "", "day": "2026-07-20"}, {"name": "x", "day": "soon"}, {"name": "x"}, {"name": "x", "day": "0001-01-01"}):  # fmt: skip
        with pytest.raises(Problem):
            kept.save(0, wrong)
    with pytest.raises(Problem, match="no longer there"):
        kept.save(99, {"name": "x", "day": "2026-07-20"})
    for _ in range(MAX_COUNTDOWNS - 2):
        kept.save(0, {"name": "x", "day": "2026-07-20"})
    with pytest.raises(Problem, match="up to"):
        kept.save(0, {"name": "x", "day": "2026-07-20"})
    database.close()
