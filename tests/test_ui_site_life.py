# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Meds, Calendar and Guide in the demo. What Python and the demo both work out has to be the same."""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, playwright  # type: ignore[attr-defined]
from tests.test_ui_site import Open, site, visit  # noqa: F401 - fixtures
from veil.addons.calendar.book import Book
from veil.addons.calendar.rules import between, check_rule, with_end
from veil.addons.calendar.schema import MIGRATIONS as CALENDAR
from veil.addons.meds.cabinet import Cabinet, wall
from veil.addons.meds.log import Log
from veil.addons.meds.numbers import first_day, insights, summary
from veil.addons.meds.schema import MIGRATIONS as MEDS
from veil.addons.notes.dates import written
from veil.core.database import Database

expect = playwright.expect
NOON = datetime(2026, 3, 11, 12, 0)  # A Wednesday.
PHONE = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    database = Database(tmp_path / "veil.db")
    database.migrate({"tool/calendar": CALENDAR, "tool/meds": MEDS})
    yield database
    database.close()


def at(page: Any, moment: datetime) -> None:
    page.clock.set_fixed_time(moment)


@pytest.mark.parametrize("place", ["meds", "meds/history", "meds/edit/new", "calendar", "calendar/week", "calendar/agenda", "calendar/calendars", "guide", "guide/together"])  # fmt: skip
@pytest.mark.parametrize("size", [{}, PHONE], ids=["desktop", "phone"])
def test_the_pages_fit(visit: Open, place: str, size: dict[str, Any]) -> None:  # noqa: F811
    page = visit(f"#/{place}", **size)
    expect(page.locator("main h1")).to_be_visible()
    page.wait_for_load_state("networkidle")
    assert page.evaluate(CHECK_DESIGN) == []


RULES = [
    {"freq": "daily", "interval": 3}, {"freq": "daily", "days": [[0, 1], [0, 5]], "count": 9}, {"freq": "daily", "month_days": [1, -1]},
    {"freq": "weekly"}, {"freq": "weekly", "interval": 2, "days": [[0, 1], [0, 7]], "week_start": 7, "count": 7}, {"freq": "weekly", "days": [[0, 2]], "months": [3, 4]},
    {"freq": "monthly"}, {"freq": "monthly", "month_days": [-1]}, {"freq": "monthly", "days": [[2, 2]]}, {"freq": "monthly", "days": [[-1, 5]], "count": 5},
    {"freq": "monthly", "days": [[0, 1], [0, 2], [0, 3], [0, 4], [0, 5]], "positions": [-1]}, {"freq": "monthly", "month_days": [13], "days": [[0, 5]]}, {"freq": "monthly", "interval": 5, "until": "2028-01-01"},
    {"freq": "yearly"}, {"freq": "yearly", "months": [2], "days": [[-1, 7]]}, {"freq": "yearly", "days": [[20, 1]]}, {"freq": "yearly", "month_days": [31]}, {"freq": "monthly", "months": [2], "month_days": [30]},
]  # fmt: skip


def test_repeats_are_the_same_days(visit: Open) -> None:  # noqa: F811
    page = visit("#/calendar")
    cases = [
        (rule, start, first, last)
        for rule in RULES for start in ("2026-01-31", "2024-02-29", "2026-03-02")
        for first, last in (("2024-01-01", "2027-06-30"), ("2026-11-15", "2026-12-20"), ("2031-05-01", "2031-07-31"))
    ]  # fmt: skip
    found = page.evaluate(
        """async cases => {
          const { repeats, wholeRule, withEnd } = await import('./demo/repeats.js');
          return cases.map(([rule, start, first, last]) => { const whole = withEnd(wholeRule(rule), start); return [whole.until, [...repeats(whole, start, first, last)]]; });
        }""",
        cases,
    )
    for (rule, start, first, last), (until, days) in zip(cases, found, strict=True):
        begin = datetime.fromisoformat(start)
        whole = with_end(check_rule(rule), begin)
        assert whole
        expected = [str(day.date()) for day in between(whole, begin, date.fromisoformat(first), date.fromisoformat(last))]  # fmt: skip
        assert (until, days) == (whole["until"], expected), (rule, start, first)


def asked(page: Any, tool: str, path: str, data: Any = None) -> Any:
    return page.evaluate(
        "async ([tool, path, data]) => { const { answer } = await import('./demo/api.js'); try { return await answer(`/api/addons/${tool}/${path}`, data ?? undefined); } catch (error) { return `${error}`; } }",
        [tool, path, data],
    )


def test_events_are_kept_like_in_the_program(visit: Open, database: Database) -> None:  # noqa: F811
    page = visit("#/math")
    at(page, NOON)
    asked(page, "calendar", "calendar/remove", {"id": 2})
    asked(page, "calendar", "calendar/remove", {"id": 1})
    asked(page, "calendar", "overlay", {"source": "meds", "feed": "doses", "colour": ""})
    demo = asked(page, "calendar", "calendar", {"name": "Work", "colour": "blue"})["calendar"]["id"]
    book = Book(database, NOON.timestamp)
    real = book.add_calendar("Work", "blue").id
    known: dict[str, tuple[int, int]] = {}

    def event(title: str, start: str, finish: str, rule: Any = None, **more: Any) -> dict[str, Any]:
        return {"title": title, "start": start, "finish": finish, "all_day": "T" not in start, "place": "", "note": "", "reminders": [], "rule": rule, **more}  # fmt: skip

    def compare(first: date = date(2026, 3, 1), last: date = date(2026, 5, 31)) -> list[dict[str, Any]]:
        shown = asked(page, "calendar", f"range?first={first}&last={last}")["events"]
        found, _ = book.between(first, last)
        names = ("title", "start", "finish", "moment", "all_day", "repeats")

        def plain(items: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
            return sorted((tuple(item[name] for name in names) for item in items), key=str)

        assert plain(shown) == plain(found)
        for theirs in found:  # The ids differ, so both are found by what they show.
            ours = next(
                item for item in shown if (item["title"], item["start"]) == (theirs["title"], theirs["start"])
            )
            known[f"{theirs['title']} {theirs['start']}"] = (ours["id"], theirs["id"])
        return found

    def save(data: dict[str, Any], which: str = "", **more: Any) -> None:
        ours, theirs = known.get(which, (0, 0))
        asked_for = asked(
            page, "calendar", "save", {**data, **more, "calendar": demo, **({"id": ours} if ours else {})}
        )
        assert isinstance(asked_for, dict), asked_for
        book.save({**data, **more, "calendar": real, **({"id": theirs} if theirs else {})})
        compare()

    save(
        event(
            "Course",
            "2026-03-10T18:00",
            "2026-03-10T19:30",
            {"freq": "weekly", "days": [[0, 2], [0, 4]], "count": 14},
        )
    )
    save(event("Trip", "2026-03-14", "2026-03-16"))
    save(event("Night", "2026-03-20T22:00", "2026-03-21T03:00", {"freq": "monthly"}))
    rule = check_rule({"freq": "weekly", "days": [[0, 2], [0, 4]], "count": 14})
    save(
        event("Course", "2026-03-17T17:00", "2026-03-17T18:00", rule),
        "Course 2026-03-17T18:00",
        moment="2026-03-17T18:00",
        scope="one",
    )
    save(
        event("Course", "2026-03-19T19:00", "2026-03-19T20:30", rule),
        "Course 2026-03-19T18:00",
        moment="2026-03-19T18:00",
        scope="all",
    )
    save(
        event("Course at noon", "2026-04-02T12:00", "2026-04-02T13:00", rule),
        "Course 2026-04-02T19:00",
        moment="2026-04-02T19:00",
        scope="later",
    )
    save(
        event("Night", "2026-03-20", "2026-03-20", {"freq": "monthly", "days": [[-1, 5]]}),
        "Night 2026-03-20T22:00",
        moment="2026-03-20T22:00",
        scope="all",
    )
    for title, start, scope in (("Course at noon", "2026-04-07T12:00", "one"), ("Course at noon", "2026-04-21T12:00", "later"), ("Course", "2026-03-24T19:00", "all"), ("Trip", "2026-03-14", "all")):  # fmt: skip
        ours, theirs = known[f"{title} {start}"]
        moment = "" if title == "Trip" else start
        assert asked(page, "calendar", "remove", {"id": ours, "moment": moment, "scope": scope}) == {}
        book.remove(theirs, moment, scope)
        compare()
    assert {item["title"] for item in compare()} == {"Course at noon", "Night"}


def test_medicines_are_kept_like_in_the_program(visit: Open, database: Database) -> None:  # noqa: F811
    page = visit("#/math")
    moments = [datetime(2026, 1, 28, 9, 0)]
    at(page, moments[0])
    for medicine in asked(page, "meds", "medicines")["medicines"]:
        asked(page, "meds", "delete", {"id": medicine["id"]})
    cabinet = Cabinet(database, lambda: moments[0].timestamp())
    log = Log(database, cabinet)
    plans: list[dict[str, Any]] = [
        {"kind": "times", "times": [{"at": "20:00", "amount": 2}, {"at": "08:00", "amount": 1}], "days": {"kind": "all"}, "from": "2026-01-20", "until": ""},
        {"kind": "times", "times": [{"at": "07:30", "amount": 0.5}], "days": {"kind": "cycle", "on": 3, "off": 2}, "from": "2026-01-28", "until": "2026-03-08"},
        {"kind": "times", "times": [{"at": "12:00", "amount": 1}], "days": {"kind": "week", "on": [1, 3, 7]}, "from": "2026-01-01", "until": ""},
        {"kind": "hours", "every": 7, "at": "05:00", "amount": 1, "from": "2026-02-10", "until": ""},
        {"kind": "needed", "amount": 1, "gap": 6, "most": 3},
        {"kind": "times", "times": [{"at": "22:30", "amount": 1}], "days": {"kind": "every", "days": 10}, "from": "2026-01-25", "until": ""},
    ]  # fmt: skip
    ids: list[tuple[int, int]] = []
    for number, plan in enumerate(plans):
        data = {"name": f"Medicine {number}", "strength": 0.125, "unit": "mg", "form": "tablet", "colour": "teal", "note": "", "stock": 40, "low": 5, "remind": True, "plan": plan}  # fmt: skip
        ids.append((asked(page, "meds", "save", data)["medicine"]["id"], cabinet.save(data).id))
    names = dict(ids)

    def same(ours: Any) -> Any:
        """With the ids of the program."""
        if isinstance(ours, list):
            return [same(item) for item in ours]
        if isinstance(ours, dict):
            kept = {key: same(value) for key, value in ours.items() if key != "id"}
            return {**kept, "medicine": names[ours["medicine"]]} if "medicine" in ours else kept
        return ours

    def compare() -> None:
        now = moments[0]
        at(page, now)
        for back in (0, 1, 9):
            day = now.date() - timedelta(days=back)
            assert same(asked(page, "meds", f"day?day={day}"))["doses"] == same([{**dose, "medicine": next(ours for ours, theirs in ids if theirs == dose["medicine"])} for dose in log.day(day)["doses"]])  # fmt: skip
        today = now.date()
        doses = list(log.between(first_day(today), today, cabinet.all()))
        ours = asked(page, "meds", "numbers?medicine=0")
        for one in ours["medicines"]:
            one["id"] = names[one["id"]]
        theirs = {**summary(doses, today), **insights(doses, today), "today": str(today)}
        for numbers in (ours, theirs):
            numbers["medicines"].sort(key=lambda one: int(one["id"]))
        assert ours == theirs
        mine = {
            names[one["id"]]: (one["next"], one["last_refill"])
            for one in asked(page, "meds", "medicines")["medicines"]
        }
        last = cabinet.last_refills()
        assert mine == {
            one.id: (wall(slot.at) if (slot := one.next(now)) else "", last.get(one.id, 0))
            for one in cabinet.all()
        }
        assert {names[one["id"]] for one in asked(page, "meds", "day")["low"]} == {
            one.id for one in cabinet.active() if one.stock is not None and one.stock <= one.low
        }
        assert [medicine["stock"] for medicine in asked(page, "meds", "medicines")["medicines"]] == [medicine.stock for medicine in cabinet.all()]  # fmt: skip

    def write(number: int, state: str, slot: str = "", **more: Any) -> None:
        data = {"state": state, "slot": slot, **more}
        answer = asked(page, "meds", "write", {**data, "medicine": ids[number][0]})
        assert isinstance(answer, dict), answer
        log.write({**data, "medicine": ids[number][1]})

    compare()
    for days in (3, 9, 14, 30, 41):
        moments[0] = datetime(2026, 1, 28, 13, 10) + timedelta(days=days)
        at(page, moments[0])
        day = moments[0].date()
        write(0, "taken", f"{day}T08:00")
        write(0, "late", f"{day - timedelta(days=1)}T20:00", day=str(day), time="07:00")
        write(0, "skipped", f"{day}T20:00", note="Not needed")
        write(0, "taken", f"{day}T20:00")  # Instead of the last one.
        write(4, "taken")
        write(4, "skipped")
        compare()
        asked(page, "meds", "refill", {"id": ids[0][0], "count": 7})
        cabinet.refill(ids[0][1], 7)
        compare()
    newest = asked(page, "meds", f"refills/{ids[0][0]}")["refills"]
    theirs = cabinet.refills(ids[0][1])
    assert [(one["at"], one["count"], one["stock"]) for one in newest] == [(one["at"], one["count"], one["stock"]) for one in theirs]  # fmt: skip
    asked(page, "meds", "refill/undo", {"id": newest[0]["id"]})
    cabinet.undo_refill(theirs[0]["id"])
    compare()
    for state in ("taken", "late", "skipped", "missed"):
        found = asked(page, "meds", f"history?medicine=0&before=&state={state}")
        assert found["days"] and all(dose["state"] in {state, *(["late"] if state == "taken" else [])} for day in found["days"] for dose in day["doses"])  # fmt: skip
    data = {**asked(page, "meds", f"medicine/{ids[0][0]}")["medicine"], "plan": plans[2]}
    asked(page, "meds", "save", data)
    cabinet.save({**data, "id": ids[0][1]})
    asked(page, "meds", "archive", {"id": ids[2][0], "archived": True})
    cabinet.archive(ids[2][1], True)
    moments[0] += timedelta(days=6)
    compare()


@pytest.mark.parametrize("text", ["Pay 2026-03-31", "2026-03-30 9:05, call (2026-03-31)", "a/2026-03-30", "2026-02-30 and 2026-03-01T10:00", "**Bold** 2026-03-31:"])  # fmt: skip
def test_days_in_notes_are_the_same(visit: Open, text: str) -> None:  # noqa: F811
    page = visit("#/math")
    asked(page, "notes", "save", {"title": "Home", "body": f"- [ ] {text}\n{text}"})
    found = page.evaluate("async () => { const { notesDates } = await import('./demo/notes.js'); return ['tasks', 'notes'].flatMap(feed => notesDates(feed, '2026-01-01', '2026-12-31')); }")  # fmt: skip
    assert [(item["day"], item["time"], item["title"], item["done"]) for item in found] == [
        (str(item.day), item.time, item.text, item.done) for item in written("Home", f"- [ ] {text}\n{text}")
    ]


def test_a_dose_stands_in_the_calendar(visit: Open) -> None:  # noqa: F811
    page = visit("#/meds", **PHONE)
    page.get_by_role("button", name=re.compile("^Take")).first.click()
    expect(page.get_by_text("Taken").first).to_be_visible()
    page.goto(page.url.split("#")[0] + "#/calendar/agenda")
    expect(page.get_by_role("link", name=re.compile("Vitamin D")).first).to_be_visible()
    page.goto(page.url.split("#")[0] + "#/calendar/event/11")
    expect(page.get_by_role("heading", name="Dentist")).to_be_visible()
    page.reload()
    expect(page.get_by_role("heading", name="Dentist")).to_be_visible()


def test_the_search_finds_events_medicines_and_the_guide(visit: Open) -> None:  # noqa: F811
    for words, result in (("dentist", "Dentist"), ("vitamin", "Vitamin D"), ("cheat sheet", "What the gamepad does")):  # fmt: skip
        page = visit("#/")
        expect(page.locator(".addon-card").first).to_be_visible()
        page.keyboard.press("Control+k")
        page.get_by_role("searchbox", name="Search in Veil").fill(words)
        expect(page.get_by_role("dialog").get_by_text(result).first).to_be_visible()


def test_the_guide_knows_what_the_demo_cannot(visit: Open) -> None:  # noqa: F811
    page = visit("#/guide")
    gallery = page.locator('[data-tool="gallery"]')
    expect(gallery).to_contain_text("Not in this demo")
    expect(gallery.get_by_role("link", name="Get the desktop app: Gallery")).to_have_attribute(
        "href", "download/"
    )
    expect(page.locator('[data-tool="meds"]').get_by_role("link", name="Open tool: Meds")).to_be_visible()


def test_what_needs_the_program_says_so(visit: Open) -> None:  # noqa: F811
    page = visit("#/math")
    for path in ("connect", "import", "update"):
        assert "desktop app" in asked(page, "calendar", path, {})


def test_days_are_counted_down(visit: Open) -> None:  # noqa: F811
    page = visit("#/calendar/dates/until")
    main = page.locator("main")
    expect(main.get_by_role("button", name="Summer holidays")).to_contain_text("41 days")
    assert page.evaluate(CHECK_DESIGN) == []
    assert "name" in asked(page, "calendar", "countdown", {"name": " ", "day": "2030-01-01"})
    asked(page, "calendar", "countdown", {"name": "Party", "day": "2000-01-01", "yearly": True})
    page.reload()
    main.get_by_role("button", name="Party").click()
    page.get_by_role("dialog").get_by_role("button", name="Remove").click()
    expect(main.get_by_role("button", name="Party")).to_have_count(0)


def test_a_text_is_locked_in_the_demo(visit: Open) -> None:  # noqa: F811
    page = visit("#/text/encrypt")
    area = page.get_by_role("textbox", name="Your text")
    area.fill("a secret")
    for label in ("Password", "Repeat the password"):
        page.get_by_label(label, exact=True).fill("words for a test")
    page.get_by_role("button", name="Encrypt", exact=True).click()
    expect(area).to_have_value(re.compile("^-----BEGIN VEIL"))
    page.get_by_role("button", name="Decrypt", exact=True).click()
    expect(area).to_have_value("a secret")
