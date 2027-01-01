# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Calendar in a real browser: the four views, the form, all calendars, and every kind of input."""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from datetime import date, datetime
from typing import Any

import pytest

from tests.browser import (  # type: ignore[attr-defined]
    CHECK_DESIGN,
    FAKE_PAD,
    OpenPage,
    Pad,
    playwright,
)
from tests.calendar_servers import HOST, PASSWORD, USER, CalendarServer, event
from tests.helpers import wait_for
from veil.addons.calendar.addon import CalendarAddon
from veil.addons.meds.addon import MedsAddon
from veil.app import Application

expect = playwright.expect
DESKTOP = {"viewport": {"width": 1280, "height": 800}}
PHONE = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
START = datetime(2026, 3, 9, 12, 0)  # A Monday.
DAY = "2026-03-09"
LONG = "A meeting with quite a long name that has no room in one line on a small screen"


@pytest.fixture
def calendar(filled: Application) -> CalendarAddon:
    """It is always noon on a Monday."""
    addon = filled.addons.addons["calendar"]
    assert isinstance(addon, CalendarAddon)
    addon._clock = addon.book._clock = addon.sync._clock = START.timestamp
    return addon


def add(addon: CalendarAddon, title: str, start: str = f"{DAY}T09:00", finish: str = f"{DAY}T10:00", **more: Any) -> int:  # fmt: skip
    return int(addon.book.save({"calendar": 1, "title": title, "start": start, "finish": finish, **more})["id"])  # fmt: skip


def titles(calendar: CalendarAddon, first: str = "2026-03-01", last: str = "2026-04-30") -> list[str]:
    found, _ = calendar.book.between(date.fromisoformat(first), date.fromisoformat(last))
    return sorted(f"{item['start']} {item['title']}" for item in found)


def fill_book(calendar: CalendarAddon) -> int:
    work = calendar.book.add_calendar("Work and everything around it", "purple").id
    add(calendar, "Holiday by the sea", "2026-03-11", "2026-03-13", all_day=True)
    for number, title in enumerate((LONG, "Lunch", "Call", "Review", "Fifth")):
        add(calendar, title, f"{DAY}T09:{number}0", f"{DAY}T10:30", calendar=work, place="Old town hall")
    add(calendar, "Early", f"{DAY}T05:30", f"{DAY}T05:45")
    add(calendar, "Night train", f"{DAY}T22:00", "2026-03-10T07:00")
    return add(calendar, LONG, f"{DAY}T15:00", f"{DAY}T16:00", rule={"freq": "weekly", "interval": 2, "days": [[0, 1], [0, 4]]}, reminders=[15, 1440], place="https://meet.example.org/a", note="Bring\nthe papers")  # fmt: skip


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_every_page_is_easy_to_read(open_page: OpenPage, calendar: CalendarAddon, theme: str, size: dict[str, Any]) -> None:  # fmt: skip
    first = fill_book(calendar)
    calendar.context.database.write("INSERT INTO calendar_overlays VALUES ('meds', 'doses', 'pink')")
    page = open_page(f"#/calendar/month/{DAY}", color_scheme=theme, **size)
    for place, seen in (
        (f"month/{DAY}", "Monday, March 9"), (f"week/{DAY}", "Lunch"), (f"day/{DAY}", "Early"), (f"agenda/{DAY}", "Holiday by the sea"), (f"event/{first}/{DAY}T15:00", "Every 2 weeks on Monday and Thursday"),
        (f"edit/{first}/{DAY}T15:00", "The day before"), ("new", "Repeats"), ("calendars", "Dates from your tools"), ("connect/dav", "Name of your account"), ("connect/ics", "What you call it"), ("dates/until", "Which day?"),
    ):  # fmt: skip
        page.goto(page.url.split("#")[0] + f"#/calendar/{place}")
        text = "1 day before" if place.startswith("edit") else seen
        expect(page.locator("main").get_by_text(text).first).to_be_visible()
        assert page.evaluate(CHECK_DESIGN) == [], place
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), place


def test_a_new_event_with_everything(open_page: OpenPage, calendar: CalendarAddon) -> None:
    calendar.book.add_calendar("Work", "blue")
    page = open_page(f"#/calendar/month/{DAY}", expect="400", **PHONE)
    page.get_by_role("button", name=re.compile("^Tuesday, March 31, 2026")).click()
    expect(page.get_by_role("heading", name="Tuesday, March 31")).to_be_visible()
    page.get_by_role("button", name="New event").click()
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_role("alert").filter(has_text="title")).to_be_visible()
    page.get_by_label("Title").fill("Rent")
    page.get_by_role("button", name=re.compile("^At ")).click()
    dialog = page.get_by_role("dialog", name="At")
    dialog.get_by_role("textbox").fill("23:30")
    dialog.get_by_role("button", name="Use this time").click()
    expect(page.get_by_role("button", name=re.compile("^Ends"))).to_contain_text("Apr 1, 2026")
    expect(page.get_by_role("button", name=re.compile("^Until"))).to_contain_text("12:30")
    page.get_by_role("button", name="Monthly").click()
    page.get_by_role("button", name="On the last day").click()
    page.get_by_role("button", name="After a number of times").click()
    page.get_by_role("spinbutton", name="Number of times").fill("3")
    page.get_by_role("button", name="Add a reminder").click()
    page.get_by_role("button", name="1 hour before").click()
    page.get_by_role("button", name="Calendar", exact=True).last.click()
    page.get_by_role("dialog").get_by_role("button", name="Work").click()
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_role("link", name=re.compile("Rent"))).to_be_visible()
    assert titles(calendar, last="2026-12-31") == ["2026-03-31T23:30 Rent", "2026-04-30T23:30 Rent", "2026-05-31T23:30 Rent"]  # fmt: skip
    (saved,) = calendar.book.all(2)
    assert saved.reminders == (60,)


def test_a_day_that_moves_takes_its_end_along(open_page: OpenPage, calendar: CalendarAddon) -> None:
    page = open_page(f"#/calendar/new/{DAY}/10:00", **DESKTOP)
    page.get_by_label("Title").fill("Course")
    page.get_by_role("button", name="Weekly").click()
    expect(page.get_by_role("button", name="Monday", exact=True)).to_have_attribute("aria-pressed", "true")
    page.get_by_role("button", name=re.compile("^Begins")).click()
    page.get_by_role("button", name=re.compile("Wednesday, March 11")).click()
    expect(page.get_by_role("button", name=re.compile("^Ends"))).to_contain_text("Mar 11")
    expect(page.get_by_role("button", name="Wednesday", exact=True)).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_role("button", name="Monday", exact=True)).to_have_attribute("aria-pressed", "false")
    page.get_by_role("switch", name="All day").check()
    page.get_by_role("button", name="Save").click()
    wait_for(lambda: titles(calendar, last="2026-03-18") == ["2026-03-11 Course", "2026-03-18 Course"])


def test_one_repeat_changes_and_others_go(open_page: OpenPage, calendar: CalendarAddon) -> None:
    add(calendar, "Class", rule={"freq": "weekly"})
    page = open_page("#/calendar/week/2026-03-16", **DESKTOP)
    page.get_by_role("link", name=re.compile("^Class")).click()
    expect(page.get_by_text("Every week on Monday")).to_be_visible()
    page.get_by_role("button", name="Change").click()
    page.get_by_label("Title").fill("Exam")
    page.get_by_role("button", name="Save").click()
    page.get_by_role("button", name="Only this one").click()
    expect(page.get_by_role("link", name=re.compile("^Exam"))).to_be_visible()
    page.get_by_role("button", name="Later", exact=True).click()
    page.get_by_role("link", name=re.compile("^Class")).click()
    page.get_by_role("button", name="Delete").click()
    page.get_by_role("button", name="This and all later ones").click()
    expect(page.get_by_text("Mar 22 – Mar 28, 2026")).to_be_visible()
    expect(page.get_by_role("link", name=re.compile("^Class"))).to_have_count(0)
    assert titles(calendar) == [f"{DAY}T09:00 Class", "2026-03-16T09:00 Exam"]


def test_how_often_is_said_in_words(open_page: OpenPage, calendar: CalendarAddon) -> None:
    page = open_page(f"#/calendar/month/{DAY}", **DESKTOP)
    expect(page.locator(".ca-period")).to_have_text("March 2026")
    for rule, text in (
        ({"freq": "daily", "count": 3}, "Every day, 3 times"), ({"freq": "weekly"}, "Every week on Monday"), ({"freq": "weekly", "interval": 2, "days": [[0, 1], [0, 5]]}, "Every 2 weeks on Monday and Friday"),
        ({"freq": "monthly"}, "Every month on day 9"), ({"freq": "monthly", "days": [[2, 1]]}, "Every month on the second Monday"), ({"freq": "monthly", "month_days": [-1]}, "Every month on the last day"),
        ({"freq": "yearly", "until": "2030-01-01"}, "Every year on March 9, until January 1, 2030"), ({"freq": "monthly", "days": [[0, 1], [0, 2]], "positions": [1]}, "Every month, on days that another program chose"),
    ):  # fmt: skip
        number = add(calendar, "x", rule=rule)
        page.goto(page.url.split("#")[0] + f"#/calendar/event/{number}/{DAY}T09:00")
        expect(page.get_by_text(text, exact=True)).to_be_visible()


def test_the_way_through_time(open_page: OpenPage, calendar: CalendarAddon) -> None:
    add(calendar, "Far away", "2026-05-20T09:00", "2026-05-20T10:00")
    page = open_page(f"#/calendar/month/{DAY}", **DESKTOP)
    heading = page.locator(".ca-period")
    expect(heading).to_have_text("March 2026")
    page.get_by_role("button", name="Later", exact=True).click()
    page.get_by_role("button", name="Later", exact=True).click()
    expect(heading).to_have_text("May 2026")
    page.get_by_role("button", name=re.compile("^Wednesday, May 20, 2026, 1 event")).click()
    page.get_by_role("button", name="Day", exact=True).click()
    expect(heading).to_have_text("Wednesday, May 20, 2026")
    expect(page.get_by_role("link", name=re.compile("^Far away"))).to_be_visible()
    page.get_by_role("button", name="Today", exact=True).click()
    expect(heading).to_have_text("Monday, March 9, 2026")
    page.get_by_role("button", name="Agenda").click()
    expect(page.get_by_role("heading", name="Nothing planned")).to_be_visible()
    page.get_by_role("button", name="Show later days").click()
    page.get_by_role("button", name="Show later days").click()
    expect(page.get_by_role("link", name=re.compile("Far away"))).to_be_visible()
    page.goto(page.url.split("#")[0] + "#/")
    page.goto(page.url.split("#")[0] + "#/calendar")
    expect(page.get_by_role("button", name="Agenda")).to_have_attribute("aria-current", "page")
    add(calendar, "From another device")
    calendar.context.tell_pages()
    expect(page.get_by_role("link", name=re.compile("From another device"))).to_be_visible()


def test_an_empty_place_in_the_day_is_a_new_event(open_page: OpenPage, calendar: CalendarAddon) -> None:
    page = open_page(f"#/calendar/day/{DAY}", **DESKTOP)
    column = page.locator(".ca-column")
    box = column.bounding_box()
    assert box
    column.click(position={"x": 100, "y": box["height"] * 2.5 / 11})  # The third hour from 8 on.
    expect(page.get_by_role("button", name=re.compile("^At "))).to_contain_text("10:00")
    page.get_by_role("button", name="Cancel").click()
    expect(column).to_be_visible()


ARRANGE = """async given => {
  const { arrange, hoursOf } = await import('/addons/calendar/layout.js');
  return [arrange(given.map(([from, to], item) => ({ item, from, to })), 3).map(block => [block.items, block.from, block.to, block.column, block.columns]), hoursOf(given.map(([from, to]) => ({ from, to })))];
}"""


def test_events_never_lie_on_top_of_each_other(open_page: OpenPage, calendar: CalendarAddon) -> None:
    page = open_page(f"#/calendar/day/{DAY}")
    script = ARRANGE
    assert page.evaluate(script, [[540, 545], [560, 600], [588, 600]]) == [[[[0], 540, 588, 0, 2], [[1], 560, 608, 1, 2], [[2], 588, 636, 0, 2]], [8, 19]]  # fmt: skip
    blocks, hours = page.evaluate(script, [[60, 600], [60, 120], [60, 120], [70, 130], [300, 360], [1430, 1440]])  # fmt: skip
    assert hours == [1, 24]
    assert sorted(item for block in blocks for item in block[0]) == [0, 1, 2, 3, 4, 5]
    for one in blocks:
        for other in blocks:
            assert one is other or one[2] <= other[1] or other[2] <= one[1] or one[3] != other[3]


def test_text_of_other_people_is_only_text(open_page: OpenPage, calendar: CalendarAddon) -> None:
    bad = "<img src=x onerror=\"document.title='bad'\"><script>document.title='bad'</script>"
    number = add(calendar, bad, place=f"javascript:alert(1) {bad}", note=f"{bad} [x](javascript:alert(1)) https://example.org/a")  # fmt: skip
    calendar.book.change_calendar(1, {"name": bad[:100]})
    page = open_page(f"#/calendar/month/{DAY}", **DESKTOP)
    for place in (f"month/{DAY}", f"week/{DAY}", f"day/{DAY}", f"agenda/{DAY}", f"event/{number}", f"edit/{number}", "calendars"):  # fmt: skip
        page.goto(page.url.split("#")[0] + f"#/calendar/{place}")
        expect(page.locator("main :is(h1, h2, strong, .switch):visible").last).to_be_visible()
        page.wait_for_timeout(100)
        assert page.locator("main :is(img, script, iframe)").count() == 0 and page.title() != "bad"
        links = page.locator("main a").evaluate_all("items => items.map(item => item.protocol)")
        assert set(links) <= {"http:", "https:"}, place


@pytest.fixture
def elsewhere(calendar: CalendarAddon) -> Iterator[CalendarServer]:
    found = CalendarServer()
    calendar.context._services.client = found.client()
    yield found
    found.close()


def test_all_calendars(open_page: OpenPage, calendar: CalendarAddon, elsewhere: CalendarServer, filled: Application) -> None:  # fmt: skip
    elsewhere.files = {"/cal/me/work/a.ics": event("a", "Meeting")}
    add(calendar, "Mine")
    page = open_page("#/calendar/calendars", **PHONE)
    page.get_by_role("button", name="New calendar").click()
    page.get_by_role("textbox", name="Name").fill("Family")
    page.get_by_role("dialog").get_by_role("button", name="Pink").click()
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_role("switch", name="Family")).to_be_checked()
    page.get_by_role("switch", name="My calendar").uncheck()
    wait_for(lambda: not calendar.book.calendar(1).shown)
    page.get_by_role("switch", name="Meds: Doses").check()
    expect(page.get_by_role("button", name=re.compile("^Colour.*Meds"))).to_be_visible()
    page.get_by_role("button", name="Connect an account").click()
    page.get_by_label("Address").fill(HOST)
    page.get_by_label("Name of your account").fill(USER)
    page.get_by_label("Password").fill("wrong")
    page.get_by_role("button", name="Connect", exact=True).click()
    expect(page.get_by_role("alert").filter(has_text="refused the name or the password")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Connect", exact=True).click()
    expect(page.get_by_role("switch", name="Home & garden")).to_be_checked()
    expect(page.get_by_text("Up to date since")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.get_by_role("button", name=re.compile(f"^More.*{HOST}")).click()
    page.get_by_role("button", name="Remove").click()
    page.get_by_role("dialog").get_by_role("button", name="Remove", exact=True).click()
    expect(page.get_by_role("switch", name="Home & garden")).to_have_count(0)
    assert calendar.sync.all() == [] and len(elsewhere.files) == 1


def test_a_file_from_this_device(open_page: OpenPage, calendar: CalendarAddon) -> None:
    page = open_page("#/calendar/calendars", **DESKTOP)
    page.get_by_role("button", name="Add a file").click()
    dialog = page.get_by_role("dialog", name="Add a calendar file")
    dialog.locator("input[type=file]").set_input_files({"name": "club.ics", "mimeType": "text/calendar", "buffer": event("a", "Club night")})  # fmt: skip
    dialog.get_by_role("button", name="Add", exact=True).click()
    expect(dialog.get_by_text("They are in “club”.")).to_be_visible()
    dialog.get_by_role("button", name="Done").click()
    expect(page.get_by_role("switch", name="club")).to_be_checked()
    page.get_by_role("button", name=re.compile("^More.*club")).click()
    page.get_by_role("button", name="Delete").click()
    page.get_by_role("button", name="Delete", exact=True).click()
    expect(page.get_by_role("switch", name="club")).to_have_count(0)


def test_dates_of_a_tool_lead_to_it(
    open_page: OpenPage, calendar: CalendarAddon, filled: Application
) -> None:
    meds = filled.addons.addons["meds"]
    assert isinstance(meds, MedsAddon)
    meds._clock = meds.cabinet._clock = START.timestamp
    meds.cabinet.save({"name": "Ibuprofen", "strength": 400, "unit": "mg", "form": "tablet", "colour": "teal", "note": "", "stock": None, "low": 0, "remind": False,
                       "plan": {"kind": "times", "times": [{"at": "20:00", "amount": 1}], "days": {"kind": "all"}, "from": "2026-03-01", "until": ""}})  # fmt: skip
    calendar.context.database.write("INSERT INTO calendar_overlays VALUES ('meds', 'doses', 'pink')")
    page = open_page(f"#/calendar/day/{DAY}", **DESKTOP)
    page.get_by_role("link", name=re.compile("^Ibuprofen 400 mg")).click()
    expect(page).to_have_url(re.compile(f"#/meds/day/{DAY}$"))


def test_a_day_in_a_note_stands_in_the_calendar(open_page: OpenPage, calendar: CalendarAddon) -> None:
    page = open_page("#/notes/note/new", **PHONE)
    page.get_by_label("Title").fill("Home")
    page.get_by_label("Text", exact=True).fill("- [ ] Pay the rent")
    page.get_by_role("button", name="Day", exact=True).click()
    today = date.today().isoformat()
    page.get_by_role("dialog").locator(f'[data-day="{today}"]').click()
    expect(page.get_by_label("Text", exact=True)).to_have_value(f"- [ ] Pay the rent {today}")
    assert page.evaluate(CHECK_DESIGN) == []
    page.goto(page.url.split("#")[0] + "#/calendar/calendars")
    page.get_by_role("switch", name="Notes: Checklist items").check()
    expect(page.get_by_role("button", name=re.compile("^Colour.*Checklist items"))).to_be_visible()
    page.goto(page.url.split("#")[0] + f"#/calendar/agenda/{today}")
    page.get_by_role("link", name=re.compile("^Pay the rent")).click()
    expect(page).to_have_url(re.compile("#/notes/note/[0-9]+$"))


def test_only_the_keyboard(open_page: OpenPage, calendar: CalendarAddon) -> None:
    add(calendar, "Dentist", "2026-04-02T09:00", "2026-04-02T10:00")
    page = open_page(f"#/calendar/month/{DAY}", **DESKTOP)
    page.get_by_role("button", name=re.compile("^Monday, March 9, 2026")).focus()
    for key in ("ArrowRight", "ArrowRight", "ArrowRight", "ArrowDown", "ArrowDown", "ArrowDown", "Enter"):
        page.keyboard.press(key)
    expect(page.locator(".ca-period")).to_have_text("April 2026")
    expect(page.get_by_role("button", name=re.compile("^Thursday, April 2, 2026, 1 event"))).to_be_focused()
    page.keyboard.press("Tab")
    expect(page.get_by_role("button", name=re.compile("^New.*April 2"))).to_be_focused()
    page.keyboard.press("Tab")
    page.keyboard.press("Enter")
    expect(page.get_by_role("heading", name="Dentist")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator(".ca-period")).to_have_text("April 2026")


@pytest.mark.parametrize("scheme", ["high-contrast", "forced"])
def test_strong_contrast(open_page: OpenPage, calendar: CalendarAddon, scheme: str) -> None:
    fill_book(calendar)
    more = {"forced_colors": "active"} if scheme == "forced" else {"contrast": "more"}
    page = open_page(f"#/calendar/month/{DAY}", **DESKTOP, **more)
    for place in ("month", "week", "day", "calendars"):
        page.goto(
            page.url.split("#")[0] + f"#/calendar/{place}/{DAY}"
            if place != "calendars"
            else page.url.split("#")[0] + "#/calendar/calendars"
        )
        expect(page.locator("main :is(.ca-day, .ca-block, .switch)").first).to_be_visible()
        assert scheme == "forced" or page.evaluate(CHECK_DESIGN) == [], place


def test_only_a_gamepad(open_page: OpenPage, calendar: CalendarAddon) -> None:
    add(calendar, "Class", rule={"freq": "weekly"})
    page = open_page(f"#/calendar/month/{DAY}", **DESKTOP)
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    pad = Pad(page)
    expect(page.get_by_role("button", name=re.compile("^Monday, March 9, 2026"))).to_be_visible()
    pad.press("RB")
    expect(page.locator(".ca-period")).to_have_text("April 2026")
    pad.press("LB")
    expect(page.locator(".ca-period")).to_have_text("March 2026")
    pad.walk_to("Monday, March 9, 2026, 1 event")
    pad.press("DOWN")
    pad.press("A")
    expect(page.get_by_role("heading", name="Monday, March 16")).to_be_visible()
    page.get_by_role("link", name=re.compile("Class")).last.focus()
    pad.press("A")
    pad.walk_to("Change")
    pad.press("A")
    expect(page.get_by_role("heading", name="Change event")).to_be_visible()
    pad.press("B")
    expect(page.get_by_role("heading", name="Event", exact=True)).to_be_visible()
    pad.press("B")
    expect(page.locator(".ca-period")).to_have_text("March 2026")


def pick(page: Any, label: str, day: str) -> None:
    """Choose a day far away: first the year, then the month."""
    page.get_by_role("button", name=re.compile(f"^{re.escape(label)}")).first.click()
    dialog = page.get_by_role("dialog", name=label)
    when = date.fromisoformat(day)
    dialog.locator(".when-month").click()
    while not dialog.get_by_role("button", name=str(when.year), exact=True).count():
        dialog.get_by_role("button", name="Earlier years" if when < START.date() else "Later years").click()
    dialog.get_by_role("button", name=str(when.year), exact=True).click()
    dialog.get_by_role("button", name=when.strftime("%b"), exact=True).click()
    dialog.locator(f"[data-day='{day}']").click()
    expect(dialog).to_have_count(0)


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_the_date_calculators(open_page: OpenPage, calendar: CalendarAddon, size: dict[str, Any]) -> None:
    page = open_page("#/calendar", **size)
    main = page.locator("main")
    page.get_by_role("button", name="Date calculators").click()
    pick(page, "Which day?", "2027-04-10")
    expect(main.get_by_text("One year, One month, One day")).to_be_visible()
    for text in (
        "397 days",
        "56 weeks, 5 days",
        "284 days, public holidays included",
        "9,516 hours",
        "Saturday",
    ):
        expect(main.get_by_text(text)).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="Pin as countdown").click()
    page.get_by_role("textbox", name="Name", exact=True).fill("The big trip")
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    expect(main.get_by_role("button", name="The big trip")).to_contain_text("397 days")
    page.get_by_role("button", name="How old").click()
    pick(page, "Date of birth", "1960-02-29")
    expect(main.get_by_text("66 years, 9 days")).to_be_visible()
    expect(main.get_by_text("It was a")).to_be_visible()
    expect(main.get_by_text("Monday", exact=True)).to_be_visible()
    expect(main.get_by_text("Sunday, February 28, 2027, in 356 days")).to_be_visible()
    page.get_by_role("button", name="Pin the anniversary").click()
    page.get_by_role("textbox", name="Name", exact=True).fill("Grandma")
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    expect(main.get_by_role("button", name="Grandma")).to_contain_text("356 days")
    assert page.evaluate(CHECK_DESIGN) == []
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    shot(page, f"dates-{size['viewport']['width']}")
    page.get_by_role("button", name="Between two days").click()
    pick(page, "From", "2026-01-31")
    pick(page, "To", "2026-03-01")
    expect(main.get_by_text("One month, One day")).to_be_visible()
    page.get_by_role("button", name="Later or earlier").click()
    expect(main.get_by_text("Wednesday, April 8, 2026")).to_be_visible()
    page.get_by_label("How many?").fill("6")
    page.get_by_role("button", name="Months").click()
    page.get_by_role("button", name="Earlier", exact=True).click()
    expect(main.get_by_text("Tuesday, September 9, 2025")).to_be_visible()
    page.get_by_label("How many?").fill("999999")
    page.get_by_role("button", name="Years", exact=True).click()
    expect(main.get_by_text("That is too far away.")).to_be_visible()
    page.get_by_role("button", name="Grandma").click()
    page.get_by_role("dialog").get_by_role("button", name="Remove").click()
    expect(main.get_by_role("button", name="Grandma")).to_have_count(0)
    glance = calendar.glance("countdown")
    assert glance is not None and glance.value == "397 days" and glance.text == "The big trip"


def test_google_calendar_is_explained_step_by_step(open_page: OpenPage, calendar: CalendarAddon, elsewhere: CalendarServer) -> None:  # fmt: skip
    page = open_page("#/calendar/calendars", expect="400", **PHONE)
    page.get_by_role("button", name="Google Calendar").click()
    main = page.locator("main")
    expect(main.get_by_text("Integrate calendar")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    shot(page, "google")
    field = page.get_by_label("Secret address in iCal format")
    field.fill("https://calendar.google.com/calendar/u/0/r?cid=abc")
    page.get_by_role("button", name="Connect", exact=True).click()
    expect(page.get_by_role("alert").filter(has_text="It ends with .ics")).to_be_visible()
    elsewhere.answers = lambda method, path, body: (
        200,
        event("a", "From Google"),
        {"Content-Type": "text/calendar"},
    )
    field.fill("https://calendar.google.com/calendar/ical/me/private-0a1b2c/basic.ics")
    page.get_by_role("button", name="Connect", exact=True).click()
    expect(page.get_by_text("Up to date since")).to_be_visible()
    expect(page.get_by_text("Every hour")).to_be_visible()
    assert "2026-03-10T09:00 From Google" in titles(calendar)
    for path in calendar.context.cache.parent.parent.rglob("*"):
        if path.is_file():
            assert b"private-0a1b2c" not in path.read_bytes(), path.name


def test_math_leads_to_the_date_calculators(open_page: OpenPage, calendar: CalendarAddon) -> None:
    page = open_page("#/math/dates")
    page.get_by_role("link", name="More for dates in Calendar").click()
    expect(page.get_by_role("heading", name="Date calculators")).to_be_visible()


def shot(page: Any, name: str) -> None:
    if folder := os.environ.get("SHOTS"):
        page.screenshot(path=f"{folder}/{name}.png")
