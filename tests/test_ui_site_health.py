# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Health in the demo. It has to say the same as the program."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, playwright  # type: ignore[attr-defined]
from tests.test_health import Body, body, clock  # noqa: F401 - fixtures
from tests.test_ui_site import Open, site, visit  # noqa: F401 - fixtures
from tests.twins import Twins
from veil.addons.health.about import AboutHealth

expect = playwright.expect
NOW = datetime(2026, 3, 9, 12, 0)
PHONE = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
EMPTY: dict[str, Any] = {"last": {}, "values": [], "marks": [], "notes": {}, "trackers": [], "cups": [], "goals": [], "habits": [], "runs": [], "urges": [], "ticks": []}  # fmt: skip
PLACES = ["", "tips", "body", "habits", "habit/1", "habit/2", "trends/weight", "trends/water", "import"]


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("size", [{}, PHONE], ids=["desktop", "phone"])
def test_the_pages_fit(visit: Open, place: str, size: dict[str, Any]) -> None:  # noqa: F811
    page = visit(f"#/health/{place}", **size)
    expect(page.locator("main h1")).to_be_visible()
    page.wait_for_load_state("networkidle")
    expect(page.locator("main .card, main .hl-page section").first).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []


@pytest.fixture
def twins(visit: Open, body: Body) -> Twins:  # noqa: F811
    page = visit("#/math")
    page.clock.set_fixed_time(NOW)
    twins = Twins(page, body.browser, "health", {"others", "before", "mark"})
    twins.begin(EMPTY)
    return twins


def everything(twins: Twins) -> None:
    for path in ("tips", "day", "day?day=2026-03-08", "body", "habits", "values?what=weight", "values?what=pressure", "trends?what=water&days=30",
                 "trends?what=weight&days=90", "trends?what=pressure&days=0", "trends?days=7", "trends?what=t1&days=30"):  # fmt: skip
        twins.ask(path)


def day(back: int) -> str:
    return str((NOW - timedelta(days=back)).date())


def test_days_are_the_same(twins: Twins) -> None:
    everything(twins)
    for back in (0, 1, 2, 4, 5, 6, 7, 20):
        for number, amount in enumerate((300, 850, 850 + 30 * back)):
            twins.ask(
                "add", {"what": "water", "value": amount, "day": day(back), "time": f"0{8 - number}:15"}
            )
        twins.ask("add", {"what": "weight", "value": 70.128 + back / 7, "day": day(back), "time": "07:00", "note": " two\nlines "})  # fmt: skip
        twins.ask("add", {"what": "pressure", "value": 120 + back, "second": 80, "day": day(back)})
        twins.ask("check-in", {"day": day(back), "marks": {"mood": 1 + back % 5, "sleep": 7.255}, "note": f"Day {back}"})  # fmt: skip
    twins.ask("tracker/save", {"name": " Steps  a day ", "kind": "number", "unit": "steps", "icon": "footprints", "colour": "green"})  # fmt: skip
    twins.ask("check-in", {"day": day(1), "marks": {"t1": 8123.456, "mood": None}, "note": ""})
    everything(twins)
    twins.ask("goal", {"what": "water", "low": 1500})
    twins.ask("goal", {"what": "water", "low": 1900})
    twins.ask("goal", {"what": "weight", "low": None, "high": 72.5})
    twins.ask("add", {"what": "weight", "id": 2, "value": 75, "day": day(3)})
    twins.ask("remove", {"id": 1})
    twins.ask("cups", {"cups": [{"name": "Mug", "amount": 350, "icon": "coffee"}, {"name": "Tiny", "amount": 50, "icon": "milk"}]})  # fmt: skip
    everything(twins)
    twins.ask("cups", {"cups": []})
    twins.ask("tracker/save", {"id": 1, "name": "Steps", "unit": "", "icon": "footprints", "colour": "red", "archived": True})  # fmt: skip
    everything(twins)
    twins.ask("tracker/remove", {"id": 1})
    twins.ask("day")


def test_habits_are_the_same(twins: Twins) -> None:
    twins.ask("habit/save", {"name": "Smoking", "kind": "quit", "began": "2026-02-01T08:30", "reason": "Me", "helps": "Tea", "icon": "cigarette-off", "colour": "teal"})  # fmt: skip
    twins.ask("habit/save", {"name": "Stretch", "kind": "build", "icon": "dumbbell", "colour": "blue"})
    for back in (0, 1, 2, 4, 5, 6, 7, 9):
        twins.ask("habit/tick", {"id": 2, "day": day(back), "done": True})
    twins.ask("habit/tick", {"id": 2, "day": day(0), "done": False})
    for trigger, at in (("Party", "2026-02-03T20:00"), ("Stress", "2026-02-04T20:00"), ("Party", "2026-02-05T20:00")):  # fmt: skip
        twins.ask("urge", {"id": 1, "strength": 3, "trigger": trigger, "at": at})
    twins.ask("habit/again", {"id": 1, "at": "2026-02-20T21:00", "note": "It happens"})
    twins.ask("habit/again", {"id": 1})
    for path in ("habits", "habit/1", "habit/2", "day"):
        twins.ask(path)
    twins.ask("habit/again/undo", {"id": 1})
    twins.ask("urge/remove", {"id": 2})
    twins.ask("habit/save", {"id": 1, "name": "No smoking", "began": "2026-02-10T08:30", "icon": "leaf", "colour": "green"})  # fmt: skip
    twins.ask("habit/save", {"id": 1, "name": "No smoking", "began": "2026-02-22T08:30", "icon": "leaf", "colour": "green"})  # fmt: skip
    twins.ask("habit/1")
    twins.ask("habit/run/remove", {"id": 1})
    twins.ask("habit/1")
    twins.ask("habit/remove", {"id": 1})
    twins.ask("habits")


WRONG: list[tuple[str, dict[str, Any]]] = [
    ("add", {"what": "water", "value": 0}), ("add", {"what": "water", "value": "5"}), ("add", {"what": "steps", "value": 5}), ("add", {"what": "weight", "value": 7000}),
    ("add", {"what": "pressure", "value": 100, "second": 120}), ("add", {"what": "pressure", "value": 100}), ("add", {"what": "water", "value": 5, "day": "2026-03-10"}),
    ("add", {"what": "water", "value": 5, "day": "2026-02-30"}), ("add", {"what": "water", "value": 5, "time": "25:00"}), ("add", {"what": "water", "value": 5, "id": 99}),
    ("remove", {"id": 99}), ("check-in", {"day": "2026-03-09", "marks": {"mood": 6}}), ("check-in", {"day": "2026-03-09", "marks": {"t9": 1}}), ("goal", {"what": "water", "low": 5}),
    ("goal", {"what": "weight", "low": 80, "high": 70}), ("cups", {"cups": [{"name": "", "amount": 100, "icon": "milk"}]}), ("tracker/save", {"name": "A", "kind": "x", "icon": "milk", "colour": "red"}),
    ("habit/save", {"name": " ", "kind": "quit", "icon": "milk", "colour": "red"}), ("habit/save", {"name": "A", "kind": "quit", "icon": "milk", "colour": "red", "began": "2026-03-09T12:30"}),
    ("habit/again", {"id": 7}), ("urge", {"id": 7, "strength": 3}), ("urge", {"id": 7, "strength": 9}), ("habit/tick", {"id": 7, "day": "2026-03-09", "done": True}),
]  # fmt: skip


def test_both_refuse_the_same(twins: Twins) -> None:
    for path, data in WRONG:
        assert "error" in twins.ask(path, data), (path, data)
    for path in ("day?day=2026-03-10", "day?day=x", "values?what=x", "trends?what=x", "trends?what=mood&days=8", "habit/5"):  # fmt: skip
        assert "error" in twins.ask(path), path


def test_the_calendar_shows_the_same_days(visit: Open, body: Body, twins: Twins) -> None:  # noqa: F811
    for back in (1, 2, 4):
        twins.ask("add", {"what": "water", "value": 2150, "day": day(back)})
        twins.ask("check-in", {"day": day(back), "marks": {"mood": 4, "sleep": 7.25, "energy": back}})
    twins.ask("habit/save", {"name": "Smoking", "kind": "quit", "began": "2026-02-01T08:30", "icon": "leaf", "colour": "teal"})  # fmt: skip
    first, last = NOW.date() - timedelta(days=30), NOW.date() + timedelta(days=400)
    page = twins.page
    for feed in AboutHealth.calendar_feeds:
        shown = page.evaluate("async args => (await import('./demo/health.js')).healthDates(...args)", [feed.id, str(first), str(last)])  # fmt: skip
        expected = [vars(item) | {"day": str(item.day)} for item in body.addon.dated_items(feed.id, first, last)]  # fmt: skip
        assert expected
        assert shown == expected, feed.id


def test_the_tips_are_the_same(twins: Twins) -> None:
    assert "error" in twins.ask("tips", {"on": True})
    twins.ask("tips", {"on": True, "understood": True})
    twins.ask("tips")
    twins.ask("add", {"what": "height", "value": 172.5, "day": day(400)})
    twins.ask("tips")
    for back in range(12):
        twins.ask("add", {"what": "weight", "value": 80 + back / 10, "day": day(back)})
        twins.ask("add", {"what": "water", "value": 900 + back * 50, "day": day(back)})
        twins.ask("check-in", {"day": day(back), "marks": {"sleep": 5 + back % 5, "mood": 3}})
        if back in (1, 6, 9, 11):
            twins.ask("tips")
    for goal in (78, 70, 50):
        twins.ask("goal", {"what": "weight", "low": None, "high": goal})
        twins.ask("tips")
    twins.ask("goal", {"what": "water", "low": 1000})
    for height in (230, 250, 160):  # Below the range, without one, and above it.
        twins.ask("add", {"what": "height", "value": height, "day": day(0)})
        twins.ask("tips")
    for value in (90, 70, 79.9):  # Up and down, too fast and hardly at all.
        for back in (0, 1, 2):
            twins.ask("add", {"what": "weight", "value": value, "day": day(back), "time": "10:00"})
        twins.ask("tips")
    twins.ask("tips", {"on": False})
    assert twins.ask("tips")["tips"] == []
