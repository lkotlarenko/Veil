# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Health: drinks, measures, days, habits, reminders, and what others learn about it."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import date, datetime, timedelta
from typing import Any

import pytest

from tests.conftest import Serve
from tests.helpers import PASSWORD, Browser
from tests.household import invite
from veil.addons.health.addon import HealthAddon
from veil.addons.health.habits import last_milestone, next_milestone
from veil.addons.meds.addon import MedsAddon
from veil.app import Application
from veil.core.finding import Query
from veil.core.folders import Folders
from veil.core.notifications.notes import Note, Reminder

API = "/api/addons/health"


class Clock:
    def __init__(self) -> None:
        self.at = datetime(2026, 3, 9, 12, 0)

    def __call__(self) -> float:
        return self.at.timestamp()


class Body:
    """One person with Health open."""

    def __init__(self, app: Application, browser: Browser, clock: Clock) -> None:
        self.app, self.browser, self.clock = app, browser, clock
        addon = app.addons.addons["health"]
        assert isinstance(addon, HealthAddon)
        self.addon = addon

    def post(self, path: str, status: int = 200, /, **data: Any) -> Any:
        reply = self.browser.post(f"{API}/{path}", data)
        assert reply.status == status, reply.json
        return reply.json

    def get(self, path: str, status: int = 200) -> Any:
        reply = self.browser.get(f"{API}/{path}")
        assert reply.status == status, reply.json
        return reply.json

    def drink(self, amount: int, day: str = "", time: str = "") -> int:
        return int(self.post("add", what="water", value=amount, **({"day": day} if day else {}), **({"time": time} if time else {}))["id"])  # fmt: skip

    def habit(self, name: str = "Smoking", **more: Any) -> int:
        given = {"name": name, "kind": "quit", "icon": "cigarette-off", "colour": "teal", "reason": "", "helps": "", **more}  # fmt: skip
        return int(self.post("habit/save", **given)["id"])

    def of(self, habit: int) -> Any:
        return self.get(f"habit/{habit}")["habit"]


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def body(folders: Folders, clock: Clock, serve: Serve, monkeypatch: pytest.MonkeyPatch) -> Iterator[Body]:
    begin = HealthAddon.__init__
    monkeypatch.setattr(HealthAddon, "__init__", lambda self, context: begin(self, context, clock))
    app = Application(folders, addons=[HealthAddon, MedsAddon], announce=lambda code: None)
    app.owner.set(PASSWORD)
    browser = serve(app)
    browser.login()
    yield Body(app, browser, clock)
    app.close()


# --- Drinks ---


def test_drinks_add_up_and_can_be_taken_back(body: Body) -> None:
    body.drink(300, time="08:00")
    second = body.drink(500)
    day = body.get("day")
    assert [(one["time"], one["value"]) for one in day["values"]] == [("08:00", 300), ("12:00", 500)]
    assert day["goal"] == 2000
    body.post("remove", id=second)
    body.post("remove", 404, id=second)
    assert sum(one["value"] for one in body.get("day")["values"]) == 300


def test_a_streak_counts_days_with_enough_water_and_today_never_breaks_it(body: Body) -> None:
    for back in (1, 2, 3, 5, 6, 7, 8):
        body.drink(2000, day=str(date(2026, 3, 9) - timedelta(days=back)))
    assert body.get("day")["streak"] == {"now": 3, "longest": 4, "reached": 7}
    body.drink(2500)
    assert body.get("day")["streak"]["now"] == 4
    body.clock.at += timedelta(days=2)
    assert body.get("day")["streak"]["now"] == 0


def test_a_new_goal_changes_nothing_about_the_days_before(body: Body) -> None:
    body.post("goal", what="water", low=1500)
    body.drink(1500, day="2026-03-08")
    body.clock.at += timedelta(days=1)
    body.post("goal", what="water", low=3000)
    body.drink(3000)
    assert body.get("day")["goal"] == 3000
    assert body.get("day?day=2026-03-08")["goal"] == 1500
    body.drink(3000, day="2026-03-09")
    assert body.get("day")["streak"]["now"] == 3


def test_own_cups_replace_those_that_veil_suggests(body: Body) -> None:
    assert [cup["amount"] for cup in body.get("day")["cups"]] == [200, 300, 500]
    body.post("cups", cups=[{"name": "Mug", "amount": 350, "icon": "coffee"}])
    assert [(cup["name"], cup["amount"]) for cup in body.get("day")["cups"]] == [("Mug", 350)]
    body.post("cups", 400, cups=[{"name": "", "amount": 350, "icon": "coffee"}])
    body.post("cups", 400, cups=[{"name": "A", "amount": 350, "icon": "<script>"}])
    body.post("cups", 400, cups=[{"name": "A", "amount": 350, "icon": "coffee"}] * 13)
    assert len(body.get("day")["cups"]) == 1
    body.post("cups", cups=[])
    assert len(body.get("day")["cups"]) == 3


# --- Measures ---


def test_weights_have_a_day_a_time_and_a_note(body: Body) -> None:
    first = body.post("add", what="weight", value=70.456, day="2026-03-01", time="07:30", note="after a run")["id"]  # fmt: skip
    body.post("add", what="weight", value=71)
    assert body.get("body")["newest"]["weight"]["value"] == 71
    listed = body.get("values?what=weight")["values"]
    assert [(one["day"], one["value"], one["note"]) for one in listed] == [("2026-03-09", 71, ""), ("2026-03-01", 70.46, "after a run")]  # fmt: skip
    body.post("add", id=first, what="weight", value=69, day="2026-03-02", time="07:30")
    assert body.get("values?what=weight")["values"][1]["value"] == 69
    body.post("add", 404, id=first, what="pulse", value=69)


def test_blood_pressure_has_two_numbers(body: Body) -> None:
    body.post("add", what="pressure", value=120, second=80)
    for wrong in ({}, {"second": 130}, {"second": "80"}, {"second": True}):
        body.post("add", 400, what="pressure", value=120, **wrong)
    assert body.get("trends?what=pressure&days=30")["points"][0]["low"] == 80


@pytest.mark.parametrize("wrong", [{"value": "70"}, {"value": -1}, {"value": 1e9}, {"value": True}, {"value": None}, {"what": "x"}, {"what": ["weight"]}, {"day": "2026-03-10"},
                                   {"day": "2026-02-30"}, {"day": "1600-01-01"}, {"time": "25:00"}, {"time": 8}])  # fmt: skip
def test_impossible_measures_are_refused(body: Body, wrong: dict[str, Any]) -> None:
    body.post("add", 400, **{"what": "weight", "value": 70, **wrong})
    assert body.get("body")["newest"] == {}


def test_long_lists_come_in_pieces(body: Body) -> None:
    for back in range(130):
        body.addon.diary.add({"what": "weight", "value": 70 + back / 100, "day": str(date(2026, 3, 9) - timedelta(days=back // 2))})  # fmt: skip
    seen, before = [], ""
    while True:
        page = body.get(f"values?what=weight&before={before}")
        seen += [one["id"] for one in page["values"]]
        if not (before := page["before"]):
            break
    assert len(seen) == len(set(seen)) == 130


def test_the_average_looks_at_the_week_before_and_skips_days_without_a_value(body: Body) -> None:
    for day, value in (("2026-02-05", 100), ("2026-02-09", 80), ("2026-02-10", 60)):
        body.post("add", what="weight", value=value, day=day)
    points = body.get("trends?what=weight&days=30")["points"]
    assert [(one["day"], one["value"], one["mean"]) for one in points] == [("2026-02-09", 80, 90), ("2026-02-10", 60, 80)], points  # fmt: skip
    body.post("goal", what="weight", low=60, high=70)
    assert body.get("trends?what=weight&days=0")["goal"] == [60, 70]
    body.post("goal", 400, what="weight", low=70, high=60)
    body.get("trends?what=weight&days=12", 404)
    body.get("trends?what=secret&days=30", 404)


# --- Days ---


def test_a_check_in_keeps_what_it_does_not_name(body: Body) -> None:
    body.post("check-in", day="2026-03-09", marks={"mood": 4, "sleep": 7.5}, note="Walk by the sea")
    body.post("check-in", day="2026-03-09", marks={"energy": 2, "mood": None})
    day = body.get("day")
    assert day["marks"] == {"sleep": 7.5, "energy": 2}
    assert day["note"] == "Walk by the sea"
    body.post("check-in", day="2026-03-09", note="")
    assert body.get("day")["note"] == ""


@pytest.mark.parametrize("wrong", [{"marks": {"mood": 6}}, {"marks": {"mood": 0}}, {"marks": {"sleep": 25}}, {"marks": {"t1": 1}}, {"marks": []}, {"marks": {"water": 1}}, {"day": ""}, {"day": "2026-03-10"}])  # fmt: skip
def test_impossible_days_are_refused(body: Body, wrong: dict[str, Any]) -> None:
    body.post("check-in", 404 if "t1" in str(wrong) or "water" in str(wrong) else 400, **{"day": "2026-03-09", "marks": {"mood": 3}, **wrong})  # fmt: skip
    assert body.get("day")["marks"] == {}


def test_own_trackers(body: Body) -> None:
    look = {"icon": "footprints", "colour": "green"}
    walk = body.post("tracker/save", name="Steps", kind="number", unit="steps", **look)["id"]
    yes = body.post("tracker/save", name="Walk", kind="yes", unit="", **look)["id"]
    body.post("check-in", day="2026-03-09", marks={f"t{walk}": 8000, f"t{yes}": 1})
    body.post("check-in", 400, day="2026-03-09", marks={f"t{yes}": 2})
    assert body.get(f"trends?what=t{walk}&days=30")["points"][0]["value"] == 8000
    body.post("tracker/save", id=walk, name="All steps", kind="yes", unit="", **look)
    assert next(one for one in body.get("day")["trackers"] if one["id"] == walk)["kind"] == "number", "old days would mean something else"  # fmt: skip
    body.post("tracker/remove", id=walk)
    assert body.get("day")["marks"] == {f"t{yes}": 1}


# --- Habits ---


def test_a_habit_counts_days_and_hours(body: Body) -> None:
    habit = body.habit(began="2026-03-01T06:00")
    shown = body.of(habit)
    assert (shown["days"], shown["hours"], shown["next"], shown["total"]) == (8, 6, 14, 8)
    body.post("habit/save", 400, name="A", kind="quit", icon="star", colour="teal", began="2026-03-10T00:00")


def test_starting_again_keeps_the_time_before(body: Body) -> None:
    habit = body.habit(began="2026-01-28T12:00")
    body.post("habit/again", id=habit, note="A hard week")
    body.clock.at += timedelta(days=3)
    shown = body.of(habit)
    assert (shown["days"], shown["longest"], shown["total"], shown["runs"]) == (3, 40, 43, 1)
    runs = body.get(f"habit/{habit}")["runs"]
    assert [(run["days"], run["note"]) for run in runs] == [(40, "A hard week")]
    body.post("habit/again/undo", id=habit)
    assert (body.of(habit)["days"], body.of(habit)["runs"]) == (43, 0)
    body.post("habit/again/undo", 404, id=habit)
    body.post("habit/again", 400, id=habit, at="2025-01-01T00:00")


def test_cravings_show_what_sets_them_off(body: Body) -> None:
    habit = body.habit()
    for trigger in ("Coffee", "Stress", "Coffee"):
        body.post("urge", id=habit, strength=4, trigger=trigger, note="Went for a walk")
    body.post("urge", 400, id=habit, strength=6)
    body.post("urge", 404, id=999, strength=3)
    found = body.get(f"habit/{habit}")
    assert found["triggers"][0] == {"name": "Coffee", "count": 2}
    assert found["urge_count"] == 3
    body.post("urge/remove", id=found["urges"][0]["id"])
    assert body.get(f"habit/{habit}")["urge_count"] == 2
    assert body.of(habit)["days"] == 0, "a craving changes nothing about the days"


def test_something_to_do_every_day(body: Body) -> None:
    habit = body.habit("Stretch", kind="build")
    for back in (1, 2, 4):
        body.post("habit/tick", id=habit, day=str(date(2026, 3, 9) - timedelta(days=back)), done=True)
    shown = body.of(habit)
    assert (shown["days"], shown["longest"], shown["total"], shown["today"]) == (2, 2, 3, False)
    body.post("habit/tick", id=habit, day="2026-03-09", done=True)
    assert (body.of(habit)["days"], body.of(habit)["today"]) == (3, True)
    body.post("habit/tick", id=habit, day="2026-03-09", done=False)
    body.post("habit/tick", 400, id=habit, day="2026-03-10", done=True)
    body.post("habit/again", 400, id=habit)
    assert body.of(habit)["days"] == 2


def test_milestones_never_end() -> None:
    assert [next_milestone(days) for days in (0, 1, 29, 30, 180, 364, 365, 800)] == [1, 3, 30, 60, 365, 365, 730, 1095]  # fmt: skip
    assert [last_milestone(days) for days in (0, 1, 29, 30, 364, 365, 800)] == [0, 1, 14, 30, 180, 365, 730]


# --- Reminders ---


@pytest.fixture
def planned(body: Body, monkeypatch: pytest.MonkeyPatch) -> Callable[[], dict[str, Reminder]]:
    found: dict[str, Reminder] = {}
    monkeypatch.setattr(body.addon.context, "remind", lambda one: found.update({one.topic: one}) or True)
    monkeypatch.setattr(body.addon.context, "cancel_reminder", lambda key: found.pop(key.removeprefix("next-"), None))  # fmt: skip

    def plan() -> dict[str, Reminder]:
        body.addon.plan_reminders(body.clock())
        return found

    return plan


def when(reminder: Reminder) -> str:
    return datetime.fromtimestamp(reminder.at).strftime("%d %H:%M")


def test_reminders_to_drink_wait_after_a_drink_and_end_with_the_goal(body: Body, planned: Callable[[], dict[str, Reminder]]) -> None:  # fmt: skip
    assert when(planned()["drink"]) == "09 13:00", "every two hours from nine on"
    body.drink(300, time="11:45")
    assert when(planned()["drink"]) == "09 13:45"
    body.clock.at = datetime(2026, 3, 9, 19, 50)
    assert when(planned()["drink"]) == "10 09:00", "no one is woken at night"
    body.clock.at = datetime(2026, 3, 9, 12, 0)
    body.drink(1700)
    assert when(planned()["drink"]) == "10 09:00"


def test_a_reminder_to_drink_has_a_button_that_writes_it_down(body: Body, planned: Callable[[], dict[str, Reminder]]) -> None:  # fmt: skip
    body.drink(300, time="09:00")
    reminder = planned()["drink"]
    body.clock.at = datetime.fromtimestamp(reminder.at)
    note = body.addon.reminder_due(reminder)
    assert note is not None
    assert "1.7 l" in note.text
    assert [action.label for action in note.actions] == ["Drank 300 ml"]
    body.addon.note_action(note.key, "drank")
    assert sum(one["value"] for one in body.get("day")["values"]) == 600
    body.clock.at += timedelta(hours=3)
    assert body.addon.reminder_due(reminder) is None, "Veil was off, and no one needs an old reminder"


def test_nobody_is_asked_about_a_day_that_is_written_down(body: Body, planned: Callable[[], dict[str, Reminder]]) -> None:  # fmt: skip
    reminder = planned()["check-in"]
    assert when(reminder) == "09 20:30"
    body.clock.at = datetime(2026, 3, 9, 20, 30)
    assert isinstance(body.addon.reminder_due(reminder), Note)
    body.post("check-in", day="2026-03-09", marks={"mood": 3})
    assert body.addon.reminder_due(reminder) is None
    assert when(planned()["check-in"]) == "10 20:30"


def test_a_milestone_names_the_habit_only_in_private(body: Body, planned: Callable[[], dict[str, Reminder]]) -> None:  # fmt: skip
    body.habit("SECRETHABIT", began="2026-03-02T13:00")
    reminder = planned()["milestone"]
    assert when(reminder) == "09 13:00"
    body.clock.at = datetime(2026, 3, 9, 13, 0)
    note = body.addon.reminder_due(reminder)
    assert note is not None
    assert "SECRETHABIT" not in note.title + note.text
    assert note.private == "SECRETHABIT: 7 days"
    assert body.addon.reminder_due(reminder) is None, "said once"


def test_old_milestones_are_no_news(body: Body) -> None:
    habit = body.habit(began="2026-03-09T11:00")
    body.clock.at += timedelta(days=100)
    assert body.addon.reminder_due(Reminder("milestone", "", key="next-milestone", at=body.clock())) is None
    assert body.of(habit)["days"] == 100


# --- Others ---


def test_the_calendar_does_not_name_a_habit(body: Body) -> None:
    body.habit("SECRETHABIT", began="2026-03-02T13:00")
    body.drink(2100)
    body.post("check-in", day="2026-03-08", marks={"mood": 4, "sleep": 7.5}, note="SECRETNOTE")
    feeds = body.app.addons.calendar_feeds
    read = {feed: feeds.read("health", feed, date(2026, 3, 1), date(2026, 3, 31)) for feed in ("milestones", "water", "days")}  # fmt: skip
    assert [(one["day"], one["title"], one["done"]) for one in read["milestones"]["items"]] == [
        ("2026-03-03", "Milestone: One day", True), ("2026-03-05", "Milestone: 3 days", True), ("2026-03-09", "Milestone: 7 days", True),
        ("2026-03-16", "Milestone: 14 days", False),
    ]  # fmt: skip
    assert [one["text"] for one in read["water"]["items"]] == ["2.1 l"]
    assert [one["title"] for one in read["days"]["items"]] == ["7.5 hours of sleep · Mood: Good"]
    assert "SECRET" not in str(read)


def test_the_statistics_and_the_homepage_name_no_habit(body: Body) -> None:
    assert body.addon.figures() is None
    body.habit("SECRETHABIT", began="2026-03-02T11:00")
    body.post("add", what="weight", value=77.7)
    body.drink(500)
    figures = body.addon.figures()
    assert figures is not None
    glances = [body.addon.glance(name) for name in ("water", "habit", "days")]
    said = f"{figures} {glances}"
    assert "SECRETHABIT" not in said
    assert "77" not in said
    assert "7 days" in said


def test_doses_of_meds_can_stand_beside_a_trend(body: Body) -> None:
    others = body.get("trends?what=mood&days=30")["others"]
    assert ("meds", "taken") in [(one["source"], one["measure"]) for one in others]
    assert "health" not in [one["source"] for one in others]
    assert body.get("trends?what=mood&days=30&beside=meds.taken")["beside"] == []
    assert body.get("trends?what=mood&days=30&beside=finances.spent")["beside"] is None
    assert body.get("trends?what=mood&days=30&beside=health.sleep")["beside"] is None


def test_the_search_finds_notes_and_habits(body: Body) -> None:
    body.habit("Biting nails")
    body.post("check-in", day="2026-03-08", note="Dinner with Zoë")
    assert [one.path for one in body.addon.find_items(Query.of("zoe"))] == ["day/2026-03-08"]
    assert [one.title for one in body.addon.find_items(Query.of("nail"))] == ["Biting nails"]


def test_nobody_else_sees_anything(body: Body) -> None:
    body.habit("SECRETHABIT")
    body.post("add", what="weight", value=70)
    ben = invite(body.app, body.browser, "Ben")
    assert ben.browser.get(f"{API}/habits").json["habits"] == []
    assert ben.browser.get(f"{API}/body").json["newest"] == {}


def test_opening_it_writes_nothing(body: Body) -> None:
    before = body.app.database.read("SELECT total_changes() AS n")[0]["n"]
    for path in ("day", "body", "trends", "habits", "values?what=weight"):
        body.get(path)
    assert body.app.database.read("SELECT COUNT(*) AS n FROM health_goals")[0]["n"] == 0
    assert body.app.database.read("SELECT total_changes() AS n")[0]["n"] == before


# --- Tips ---


def tips(body: Body) -> dict[str, dict[str, Any]]:
    return {tip["id"]: tip for tip in body.get("tips")["tips"]}


def said(tip: dict[str, Any]) -> str:
    return " ".join(tip["lines"])


def weigh(body: Body, *values: float) -> None:
    """One value a day, the last one today."""
    for back, value in enumerate(reversed(values)):
        day = (body.clock.at - timedelta(days=back)).date().isoformat()
        body.post("add", what="weight", value=value, day=day, time="07:00")


@pytest.fixture
def advised(body: Body) -> Body:
    body.post("tips", on=True, understood=True)
    return body


def test_nobody_gets_tips_without_asking(body: Body) -> None:
    body.post("add", what="height", value=180)
    weigh(body, 95)
    assert body.get("tips")["on"] is False and body.get("tips")["tips"] == []
    assert "read" in body.post("tips", 400, on=True)["error"]
    body.post("tips", on=True, understood=True)
    assert set(tips(body)) == {"range", "trend", "water", "sleep", "going"}
    body.post("tips", on=False)
    assert body.get("tips")["tips"] == []


def test_without_numbers_the_tips_say_what_is_missing(advised: Body) -> None:
    found = tips(advised)
    assert found["range"]["add"] == "height" and found["water"]["add"] == "weight"
    assert not any(tip["goal"] or tip["care"] for tip in found.values())
    advised.post("add", what="height", value=95)
    assert "range" not in tips(advised), "a child gets no range"


@pytest.mark.parametrize(
    ("weight", "words", "goal", "care"),
    [
        (70, "nothing to change", ["weight", 59.9, 80.7], False),
        (55, "talk to a doctor", ["weight", 59.9, 80.7], True),
        (100, "around 95 kg", ["weight", 59.9, 95.0], False),
        (82, "around 80.7 kg", ["weight", 59.9, 80.7], False),
    ],
)
def test_the_range_fits_the_height(advised: Body, weight: float, words: str, goal: list[Any], care: bool) -> None:  # fmt: skip
    advised.post("add", what="height", value=180)
    weigh(advised, weight)
    found = tips(advised)["range"]
    assert "59.9 kg to 80.7 kg" in said(found) and words in said(found)
    assert found["goal"] == goal and found["care"] is care


def test_no_goal_ever_leads_below_the_range(advised: Body) -> None:
    advised.post("add", what="height", value=180)
    weigh(advised, *[62.0] * 7, *[61.0] * 7)
    advised.post("goal", what="weight", low=None, high=50)
    assert "reach" not in said(tips(advised)["trend"])


@pytest.mark.parametrize(
    ("before", "now", "words", "care"),
    [
        (80.0, 80.1, "steady", False),
        (80.0, 79.5, "gentle pace", False),
        (80.0, 78.0, "That is fast", True),
        (80.0, 82.0, "gained about 2 kg", True),
        (59.0, 58.5, "already below", True),
    ],
)
def test_the_trend_compares_two_weeks(advised: Body, before: float, now: float, words: str, care: bool) -> None:  # fmt: skip
    advised.post("add", what="height", value=180)
    weigh(advised, *[before] * 7, *[now] * 7)
    found = tips(advised)["trend"]
    assert words in said(found) and found["care"] is care


def test_a_gentle_pace_says_when_the_goal_is_near(advised: Body) -> None:
    advised.post("goal", what="weight", low=70, high=75)
    weigh(advised, *[80.5] * 7, *[80.0] * 7)
    assert "75 kg in about 10 weeks" in said(tips(advised)["trend"])


def test_drinks_follow_the_weight_and_a_goal_out_of_reach_gets_smaller(advised: Body) -> None:
    weigh(advised, 80)
    found = tips(advised)["water"]
    assert found["goal"] == ["water", 2400, None] and "2.4 l" in said(found) and "kidneys" in said(found)
    for back in range(6):
        advised.drink(800, (advised.clock.at - timedelta(days=back)).date().isoformat(), "08:00")
    assert "for example 1 l" in said(tips(advised)["water"])
    weigh(advised, 200)
    assert tips(advised)["water"]["goal"][1] == 3500, "never without an end"


def test_sleep_and_keeping_at_it(advised: Body) -> None:
    for back, hours in enumerate((5, 6, 9)):
        advised.post("check-in", day=(advised.clock.at - timedelta(days=back + 1)).date().isoformat(), marks={"sleep": hours})  # fmt: skip
    advised.habit()
    found = tips(advised)
    assert "6.7 hours" in said(found["sleep"]) and "quarter of an hour" in said(found["sleep"]) and "differ a lot" in said(found["sleep"])  # fmt: skip
    assert "3 days in a row" in said(found["going"]), "today is not over yet"


def test_tips_use_the_own_units(advised: Body) -> None:
    advised.addon.context.settings.set("weight_unit", "Pounds and inches")
    advised.addon.context.settings.set("drink_unit", "Fluid ounces")
    advised.post("add", what="height", value=180)
    weigh(advised, 80)
    text = " ".join(said(tip) for tip in tips(advised).values())
    assert "70.9 in" in text and "132.1 lb" in text and "81 fl oz" in text and " kg" not in text
