# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Meds: schedules, what was taken, the supply, reminders, and what others learn about it."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from tests.conftest import Serve
from tests.helpers import PASSWORD, Browser
from tests.test_inputs import upload
from veil.addons.meds import cabinet as cabinet_module
from veil.addons.meds import log as log_module
from veil.addons.meds.addon import MedsAddon
from veil.addons.meds.plans import check_plan, next_slot, slots
from veil.app import Application
from veil.core.errors import Problem
from veil.core.folders import Folders
from veil.core.i18n import speaking
from veil.core.notifications.notes import Reminder

START = datetime(2026, 3, 9, 12, 0)  # A Monday.
API = "/api/addons/meds"
DAILY = {"kind": "times", "times": [{"at": "08:00", "amount": 1}, {"at": "20:00", "amount": 2}], "days": {"kind": "all"}, "from": "2026-03-01", "until": ""}  # fmt: skip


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
    usual = MedsAddon.__init__
    monkeypatch.setattr(MedsAddon, "__init__", lambda self, context: usual(self, context, clock))
    found = Application(folders, addons=[MedsAddon], announce=lambda code: None)
    found.owner.set(PASSWORD)
    yield found
    found.close()


@pytest.fixture
def meds(app: Application) -> MedsAddon:
    addon = app.addons.addons["meds"]
    assert isinstance(addon, MedsAddon)
    return addon


def form(**more: Any) -> dict[str, Any]:
    return {"name": "Ibuprofen", "strength": 400, "unit": "mg", "form": "tablet", "colour": "teal", "note": "With food", "stock": None, "low": 0, "remind": True, "plan": DAILY, **more}  # fmt: skip


def states(meds: MedsAddon, day: date | None = None) -> list[tuple[str, str]]:
    return [(dose["slot"][11:], dose["state"]) for dose in meds.log.day(day or meds.cabinet.now().date())["doses"]]  # fmt: skip


def times(plan: dict[str, Any], start: str, end: str) -> list[str]:
    found = slots(check_plan(plan), datetime.fromisoformat(start), datetime.fromisoformat(end))
    return [slot.at.strftime("%d %H:%M") for slot in found]


# --- Schedules ---


def test_fixed_times_on_every_day() -> None:
    assert times(DAILY, "2026-03-09T08:00", "2026-03-10T08:00") == ["09 08:00", "09 20:00"]
    assert times({**DAILY, "until": "2026-03-09"}, "2026-03-09T09:00", "2026-03-20T00:00") == ["09 20:00"]
    assert times(DAILY, "2026-02-01T00:00", "2026-03-01T09:00") == ["01 08:00"]


def test_days_of_the_week_and_cycles() -> None:
    one = {**DAILY, "times": [{"at": "08:00"}]}
    week = {**one, "days": {"kind": "week", "on": [5, 1, 1]}}
    assert times(week, "2026-03-09T00:00", "2026-03-20T00:00") == ["09 08:00", "13 08:00", "16 08:00"]
    cycle = {**one, "days": {"kind": "cycle", "on": 2, "off": 3}}
    assert times(cycle, "2026-03-01T00:00", "2026-03-10T00:00") == ["01 08:00", "02 08:00", "06 08:00", "07 08:00"]  # fmt: skip
    # It does not matter where somebody begins to look.
    assert times(cycle, "2026-03-07T00:00", "2026-03-12T00:00") == ["07 08:00", "11 08:00"]


@pytest.mark.parametrize(("days", "expected"), [(5, ["01", "06", "11", "16", "21", "26", "31"]), (10, ["01", "11", "21", "31"]), (14, ["01", "15", "29"])])  # fmt: skip
def test_once_every_so_many_days(days: int, expected: list[str]) -> None:
    plan = {**DAILY, "times": [{"at": "09:00", "amount": 1}], "days": {"kind": "every", "days": days}}
    assert times(plan, "2026-02-01T00:00", "2026-04-01T00:00") == [f"{day} 09:00" for day in expected]
    assert times({**plan, "until": "2026-03-12"}, "2026-03-02T00:00", "2026-04-01T00:00") == [f"{day} 09:00" for day in expected[1:] if day <= "12"]  # fmt: skip


def test_the_first_day_may_be_far_away() -> None:
    plan = check_plan({**DAILY, "days": {"kind": "every", "days": 366}, "from": "2026-03-10"})
    found = next_slot(plan, datetime(2026, 3, 11))
    assert found and found.at == datetime(2027, 3, 11, 8)


def test_every_few_hours_counts_from_the_first_dose() -> None:
    plan = {"kind": "hours", "every": 10, "at": "06:00", "from": "2026-03-01", "until": "", "amount": 1}
    assert times(plan, "2026-02-27T00:00", "2026-03-02T13:00") == ["01 06:00", "01 16:00", "02 02:00", "02 12:00"]  # fmt: skip
    assert times(plan, "2026-03-02T02:01", "2026-03-02T12:01") == ["02 12:00"]


def test_the_next_dose_is_found_after_the_longest_pause() -> None:
    plan = check_plan({**DAILY, "days": {"kind": "cycle", "on": 1, "off": 366}})
    found = next_slot(plan, datetime(2026, 3, 1, 20, 0))
    assert found is not None and found.at == datetime(2027, 3, 3, 8, 0)
    assert next_slot(check_plan({**DAILY, "until": "2026-03-09"}), datetime(2026, 3, 9, 20, 0)) is None
    first = next_slot(check_plan({**DAILY, "from": "2029-01-01"}), START)
    assert first is not None and first.at == datetime(2029, 1, 1, 8, 0)
    assert next_slot(check_plan({"kind": "needed"}), START) is None


@pytest.mark.parametrize(
    "wrong",
    [
        None, {}, {"kind": "often"}, {**DAILY, "times": []}, {**DAILY, "times": [{"at": "8 o'clock"}]}, {**DAILY, "times": [{"at": "24:00"}]},
        {**DAILY, "times": [{"at": "08:00"}, {"at": "08:00"}]}, {**DAILY, "times": [{"at": f"{hour:02}:{minute}"} for hour in range(24) for minute in (10, 20)]},
        {**DAILY, "times": [{"at": "08:00", "amount": 0}]}, {**DAILY, "times": [{"at": "08:00", "amount": float("nan")}]},
        {**DAILY, "times": [{"at": "08:00", "amount": True}]}, {**DAILY, "times": [{"at": "08:00", "amount": 1e9}]},
        {**DAILY, "from": ""}, {**DAILY, "from": "2026-02-30"}, {**DAILY, "from": "20260301"}, {**DAILY, "from": "0001-01-01"}, {**DAILY, "until": "2026-02-01"},
        {**DAILY, "days": {"kind": "week", "on": []}}, {**DAILY, "days": {"kind": "week", "on": [0]}}, {**DAILY, "days": {"kind": "cycle", "on": 0, "off": 1}},
        {**DAILY, "days": {"kind": "cycle", "on": 1, "off": 10**9}}, {**DAILY, "days": []},
        {"kind": "hours", "every": 0, "at": "08:00", "from": "2026-03-01"}, {"kind": "hours", "every": 73, "at": "08:00", "from": "2026-03-01"},
        {"kind": "needed", "gap": -1}, {"kind": "needed", "most": 1.5},
    ],
)  # fmt: skip
def test_a_schedule_that_makes_no_sense_is_refused(wrong: Any) -> None:
    with pytest.raises(Problem):
        check_plan(wrong)


# --- What was taken ---


def test_a_day_is_open_until_somebody_ticks_it(meds: MedsAddon, clock: Clock) -> None:
    clock.at = datetime(2026, 3, 8, 23, 0)
    medicine = meds.cabinet.save(form())
    clock.at = START
    assert states(meds) == [("08:00", "due"), ("20:00", "open")]
    dose = meds.log.write({"medicine": medicine.id, "slot": "2026-03-09T08:00", "state": "taken"})
    assert dose.at == datetime(2026, 3, 9, 8, 0).timestamp()  # Ticked at noon, taken as planned.
    meds.log.write({"medicine": medicine.id, "slot": "2026-03-09T20:00", "state": "skipped", "note": "Felt fine"})  # fmt: skip
    assert states(meds) == [("08:00", "taken"), ("20:00", "skipped")]
    clock.move(days=1)
    assert states(meds, date(2026, 3, 9)) == [("08:00", "taken"), ("20:00", "skipped")]
    clock.move(days=1)
    assert states(meds, date(2026, 3, 10)) == [("08:00", "missed"), ("20:00", "missed")]


def test_late_keeps_the_real_time_and_a_new_entry_replaces_the_old_one(meds: MedsAddon) -> None:
    medicine = meds.cabinet.save(form(stock=10))
    meds.cabinet._database.write("UPDATE meds_plans SET since = '2026-03-01T00:00'")
    wanted = {"medicine": medicine.id, "slot": "2026-03-09T08:00"}
    meds.log.write({**wanted, "state": "late", "time": "10:30"})
    (dose, _) = meds.log.day(START.date())["doses"]
    assert dose["state"] == "late" and dose["at"] == "2026-03-09T10:30"
    assert meds.cabinet.get(medicine.id).stock == 9
    meds.log.write({**wanted, "state": "skipped"})
    assert meds.cabinet.get(medicine.id).stock == 10
    assert len(meds.cabinet._database.read("SELECT id FROM meds_doses")) == 1


def test_an_entry_can_be_undone_and_the_supply_comes_back(meds: MedsAddon) -> None:
    medicine = meds.cabinet.save(form(stock=1.5))
    meds.cabinet._database.write("UPDATE meds_plans SET since = '2026-03-01T00:00'")
    # Two are planned for the evening before, but there are only one and a half.
    dose = meds.log.write({"medicine": medicine.id, "slot": "2026-03-08T20:00", "state": "taken"})
    assert meds.cabinet.get(medicine.id).stock == 0
    meds.log.undo(dose.id)
    assert meds.cabinet.get(medicine.id).stock == 1.5
    with pytest.raises(Problem):
        meds.log.undo(dose.id)


@pytest.mark.parametrize(
    "wrong",
    [
        {"slot": "2026-03-09T09:00"}, {"slot": "2026-03-10T08:00"}, {"slot": "2026-03-09T08:00:00"}, {"slot": "2026-03-09T08:00+00:00"},
        {"slot": "x"}, {"slot": 5}, {"state": "missed"}, {"state": ""}, {"medicine": 99}, {"medicine": "1"}, {"medicine": True},
        {"slot": "2026-02-28T08:00"}, {"state": "late", "time": "12:01"}, {"state": "late", "time": "x"}, {"state": "late", "time": "08:00", "day": "x"},
        {"state": "late", "time": "08:00", "day": "1970-01-01"}, {"note": "x" * 301},
    ],
)  # fmt: skip
def test_an_entry_needs_a_planned_dose_and_a_possible_time(meds: MedsAddon, wrong: dict[str, Any]) -> None:
    medicine = meds.cabinet.save(form())
    meds.cabinet._database.write("UPDATE meds_plans SET since = '2026-03-01T00:00'")
    good = {"medicine": medicine.id, "slot": "2026-03-09T08:00", "state": "taken"}
    with pytest.raises(Problem):
        meds.log.write({**good, **wrong})
    assert meds.log.write(good).id


def test_a_new_schedule_does_not_change_the_past(meds: MedsAddon, clock: Clock) -> None:
    clock.at = datetime(2026, 3, 8, 0, 0)
    medicine = meds.cabinet.save(form())
    clock.at = START
    later = {**DAILY, "times": [{"at": "09:00", "amount": 1}, {"at": "21:00", "amount": 1}]}
    changed = meds.cabinet.save(form(id=medicine.id, version=medicine.version, plan=later))
    assert states(meds, date(2026, 3, 8)) == [("08:00", "missed"), ("20:00", "missed")]
    assert states(meds) == [
        ("08:00", "due"),
        ("21:00", "open"),
    ]  # Not 9:00, which was not planned at that time.
    # Trying several schedules one after the other leaves only the last one.
    for hour in ("22:00", "23:00"):
        plan = {**DAILY, "times": [{"at": hour, "amount": 1}]}
        changed = meds.cabinet.save(form(id=medicine.id, version=changed.version, plan=plan))
    assert len(changed.periods) == 2 and states(meds)[-1] == ("23:00", "open")


def test_a_medicine_starts_when_it_is_added(meds: MedsAddon) -> None:
    meds.cabinet.save(form())
    assert states(meds) == [("20:00", "open")]
    assert states(meds, date(2026, 3, 8)) == []


def test_an_archived_medicine_plans_and_misses_nothing(meds: MedsAddon, clock: Clock) -> None:
    clock.at = datetime(2026, 3, 9, 7, 0)
    fresh, used = meds.cabinet.save(form(name="Fresh")), meds.cabinet.save(form(name="Used"))
    meds.cabinet.archive(fresh.id, True)  # Before the first dose.
    clock.at = START
    meds.cabinet.archive(used.id, True)
    clock.move(days=2)
    assert states(meds) == [] and states(meds, date(2026, 3, 9)) == [("08:00", "missed")]
    for medicine in (fresh, used):
        assert meds.cabinet.get(medicine.id).plan == medicine.plan
        meds.cabinet.archive(medicine.id, False)
        assert meds.cabinet.get(medicine.id).next(clock.at) is not None
    assert states(meds) == [("20:00", "open"), ("20:00", "open")]


def test_a_change_on_another_device_is_not_overwritten(meds: MedsAddon) -> None:
    medicine = meds.cabinet.save(form())
    meds.cabinet.save(form(id=medicine.id, version=1, name="New"))
    with pytest.raises(Problem) as told:
        meds.cabinet.save(form(id=medicine.id, version=1, name="Old"))
    assert told.value.status == 409 and meds.cabinet.get(medicine.id).name == "New"


@pytest.mark.parametrize("wrong", [
    {"name": " \n"}, {"name": 5}, {"name": "x" * 101}, {"unit": "x" * 21}, {"form": "cake"}, {"colour": "#fff"}, {"note": "x" * 2001}, {"strength": "400"},
    {"strength": float("inf")}, {"stock": -1}, {"stock": True}, {"low": None}, {"plan": None}, {"id": "1"}, {"id": 99},
])  # fmt: skip
def test_a_medicine_that_makes_no_sense_is_refused(meds: MedsAddon, wrong: dict[str, Any]) -> None:
    with pytest.raises(Problem):
        meds.cabinet.save(form(**wrong))
    assert meds.cabinet.all() == []


def test_a_small_dose_stays_exact(meds: MedsAddon) -> None:
    assert meds.cabinet.save(form(name="Digoxin", strength=0.0625)).title == "Digoxin 0.0625 mg"


def test_there_are_limits(meds: MedsAddon, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cabinet_module, "MAX_MEDICINES", 1)
    monkeypatch.setattr(log_module, "MAX_NEEDED", 2)
    medicine = meds.cabinet.save(form(plan={"kind": "needed", "amount": 1, "gap": 6, "most": 0}))
    with pytest.raises(Problem, match="up to 1"):
        meds.cabinet.save(form())
    for _ in range(2):
        meds.log.write({"medicine": medicine.id, "state": "taken"})
    with pytest.raises(Problem, match="too many"):
        meds.log.write({"medicine": medicine.id, "state": "taken"})
    monkeypatch.setattr(log_module, "MAX_DOSES", 2)
    with pytest.raises(Problem, match="no more room"):
        meds.log.write({"medicine": medicine.id, "state": "taken", "day": "2026-03-08", "time": "09:00"})


def test_only_the_newest_schedules_are_kept(meds: MedsAddon, clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(cabinet_module, "MAX_PLANS", 3)
    medicine = meds.cabinet.save(form())
    for hour in range(10, 16):
        clock.move(days=1)
        plan = {**DAILY, "times": [{"at": f"{hour}:00", "amount": 1}]}
        medicine = meds.cabinet.save(form(id=medicine.id, version=medicine.version, plan=plan))
    assert [period.plan["times"][0]["at"] for period in medicine.periods] == ["13:00", "14:00", "15:00"]


def test_when_needed_shows_the_pause_that_somebody_noted(meds: MedsAddon, clock: Clock) -> None:
    medicine = meds.cabinet.save(form(plan={"kind": "needed", "amount": 2, "gap": 6, "most": 3}, stock=20))
    dose = meds.log.write({"medicine": medicine.id, "state": "taken"})
    (shown,) = meds.log.day(START.date())["needed"]
    assert (shown["last"], shown["again"], shown["count"]) == ("2026-03-09T12:00", "2026-03-09T18:00", 1)
    assert dose.amount == 2 and meds.cabinet.get(medicine.id).stock == 18
    meds.log.write({"medicine": medicine.id, "state": "taken", "day": "2026-03-08", "time": "22:15", "amount": 1})  # fmt: skip
    assert [item["at"] for item in meds.log.day(date(2026, 3, 8))["doses"]] == ["2026-03-08T22:15"]
    assert meds.log.day(START.date())["needed"][0]["count"] == 1


# --- Numbers ---


def test_a_streak_ends_with_a_missed_dose_and_not_with_one_left_out(meds: MedsAddon, clock: Clock) -> None:
    clock.at = datetime(2026, 3, 1, 0, 0)
    plan = {**DAILY, "times": [{"at": "08:00", "amount": 1}]}
    medicine = meds.cabinet.save(form(plan=plan))
    clock.at = START
    for day, state in (
        (1, "taken"),
        (2, "taken"),
        (3, "late"),
        (5, "taken"),
        (6, "skipped"),
        (7, "taken"),
        (8, "taken"),
    ):
        meds.log.write({"medicine": medicine.id, "slot": f"2026-03-0{day}T08:00", "state": state})
    found = meds._numbers(_call())
    assert isinstance(found, dict)
    assert (found["streak"], found["longest"]) == (
        3,
        3,
    )  # Today is still open, so it does not end the streak.
    assert found["recent"] == {"taken": 5, "late": 1, "skipped": 1, "missed": 1, "rate": 86}
    assert found["months"][-1] == {"month": "2026-03", **found["recent"]} and len(found["months"]) == 12
    meds.log.write({"medicine": medicine.id, "slot": "2026-03-09T08:00", "state": "taken"})
    again = meds._numbers(_call())
    assert isinstance(again, dict) and again["streak"] == 4
    figures = meds.figures()
    assert figures and figures.columns
    said = figures.public()
    assert [number["value"] for number in said["numbers"]] == ["88 %", "4"]
    assert (
        said["columns"]["points"][-1] == {"name": "2026-03", "value": 88} and said["columns"]["most"] == 100
    )
    assert "Ibuprofen" not in str(said), "names of medicines stay in Meds"


def test_without_a_plan_there_is_nothing_to_tell(meds: MedsAddon) -> None:
    assert meds.figures() is None


def test_the_printed_page_has_what_is_taken_now(meds: MedsAddon, clock: Clock) -> None:
    clock.at = datetime(2026, 3, 8, 0, 0)
    meds.cabinet.archive(meds.cabinet.save(form(name="Old")).id, True)
    medicine = meds.cabinet.save(form())
    clock.at = START
    meds.log.write({"medicine": medicine.id, "slot": "2026-03-08T08:00", "state": "taken"})
    sheet = meds._sheet(_call(days=2))
    assert isinstance(sheet, dict) and sheet["first"] == "2026-03-08"
    (shown,) = sheet["medicines"]
    assert shown["name"] == "Ibuprofen" and (shown["counts"]["taken"], shown["counts"]["missed"]) == (1, 1)


def test_nearly_everything_is_not_everything() -> None:
    from collections import Counter

    from veil.addons.meds.numbers import rate

    assert rate(Counter(taken=999, missed=1)) == 99
    assert rate(Counter(taken=5, late=1, skipped=9)) == 100
    assert rate(Counter(skipped=3)) is None and rate(Counter(missed=3)) == 0


def _call(**data: Any) -> Any:
    from veil.core.routes import Call

    return Call(data)


def test_the_history_goes_back_in_parts(meds: MedsAddon, clock: Clock) -> None:
    clock.at = datetime(2026, 2, 1, 0, 0)
    meds.cabinet.save(form())
    clock.at = START
    before, days = "", []
    for _ in range(5):
        part = meds._history(_call(before=before))
        assert isinstance(part, dict)
        days += [day["day"] for day in part["days"]]
        before = part["before"]
        if not before:
            break
    assert days[0] == "2026-03-09" and days[-1] == "2026-03-01" and len(days) == 9 and not before


# --- Reminders and the supply ---


def on(app: Application, clock: Clock) -> list[Reminder]:
    """Switch reminders on, and see what is planned without waiting for it."""
    app.notifications.settings.set("on", True)
    app.notifications._store.choose("meds", "", True)
    app.addons.addons["meds"].plan_reminders(clock())
    return planned(app)


def planned(app: Application) -> list[Reminder]:
    return [reminder for owner, reminder in app.notifications._store.due(4e9) if owner == "meds"]


def notes(app: Application) -> list[dict[str, Any]]:
    return list(app.notifications.public()["notes"])


def test_the_history_shows_only_what_somebody_looks_for(meds: MedsAddon, clock: Clock) -> None:
    clock.at = datetime(2025, 12, 1, 0, 0)
    medicine = meds.cabinet.save(form(plan={**DAILY, "from": "2025-12-01"})).id
    clock.at = START
    meds.log.write({"medicine": medicine, "slot": "2026-01-05T08:00", "state": "late", "day": "2026-01-05", "time": "10:00"})  # fmt: skip
    meds.log.write({"medicine": medicine, "slot": "2026-02-02T08:00", "state": "taken"})
    meds.log.write({"medicine": medicine, "slot": "2026-02-03T08:00", "state": "skipped"})

    def shown(state: str, before: str = "") -> Any:
        return meds._history(_call(state=state, before=before))

    assert [day["day"] for day in shown("late")["days"]] == ["2026-01-05"] and not shown("late")["before"]
    assert [day["day"] for day in shown("taken")["days"]] == ["2026-02-02", "2026-01-05"]
    assert [[dose["state"] for dose in day["doses"]] for day in shown("skipped")["days"]] == [["skipped"]]
    seen, before = [], ""
    while True:
        part = shown("missed", before)
        assert len(part["days"]) <= 14
        seen += [day["day"] for day in part["days"]]
        before = part["before"]
        if not before:
            break
    assert len(seen) == len(set(seen)) == 98 and seen[0] == "2026-03-08" and seen[-1] == "2025-12-01"


def test_insights_only_count(meds: MedsAddon, clock: Clock) -> None:
    clock.at = datetime(2026, 3, 1, 0, 0)
    medicine = meds.cabinet.save(form()).id
    clock.at = START
    for day in range(1, 9):
        meds.log.write({"medicine": medicine, "slot": f"2026-03-0{day}T08:00", "state": "taken"})
    found = meds._numbers(_call())
    assert isinstance(found, dict)
    assert [(part["part"], part["rate"]) for part in found["parts"]] == [("morning", 100), ("evening", 0)]
    assert [day["missed"] for day in found["weekdays"]] == [1, 1, 1, 1, 1, 1, 2]
    assert [(one["id"], one["rate"]) for one in found["medicines"]] == [(medicine, 50)]


def test_the_day_knows_what_comes_next(meds: MedsAddon) -> None:
    plan = {**DAILY, "times": [{"at": "09:00", "amount": 1}], "days": {"kind": "every", "days": 14}}
    meds.cabinet.save(form(name="Rarely", plan=plan))
    meds.cabinet.save(form(name="When needed", plan={"kind": "needed", "amount": 1, "gap": 0, "most": 0}))
    day = meds._day(_call())
    assert isinstance(day, dict)
    assert (day["doses"], day["next"]) == ([], {"at": "2026-03-15T09:00", "names": ["Rarely 400 mg"]})
    assert [one["next"] for one in meds._listed()] == ["2026-03-15T09:00", ""]


def test_refills_are_written_down_and_can_be_taken_back(meds: MedsAddon, clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    medicine = meds.cabinet.save(form(stock=3, low=5)).id
    day = meds._day(_call())
    assert isinstance(day, dict) and [one["id"] for one in day["low"]] == [medicine]
    meds.cabinet.refill(medicine, 30)
    clock.move(days=1)
    meds.cabinet.refill(medicine, 20)
    assert [(one["at"], one["count"], one["stock"]) for one in meds.cabinet.refills(medicine)] == [("2026-03-10T12:00", 20, 53), ("2026-03-09T12:00", 30, 33)]  # fmt: skip
    assert meds._listed()[0]["last_refill"] == 20
    newest = meds.cabinet.refills(medicine)[0]["id"]
    assert meds.cabinet.undo_refill(newest).stock == 33
    with pytest.raises(Problem):
        meds.cabinet.undo_refill(newest)
    monkeypatch.setattr("veil.addons.meds.cabinet.MAX_REFILLS", 2)
    for count in (1, 2, 3):
        meds.cabinet.refill(medicine, count)
    assert [one["count"] for one in meds.cabinet.refills(medicine)] == [3, 2]
    meds.cabinet.remove(medicine)
    assert meds.cabinet.last_refills() == {}


def test_a_reminder_can_ask_once_more(app: Application, meds: MedsAddon, clock: Clock) -> None:
    medicine = meds.cabinet.save(form()).id
    meds.context.settings.set("again", "After 15 minutes")
    (first,) = on(app, clock)
    clock.at = datetime(2026, 3, 9, 20, 0)
    note = meds.reminder_due(first)
    assert note and [action.id for action in note.actions] == ["taken", "skipped"]
    again = next(one for one in planned(app) if one.key.startswith("again:"))
    assert datetime.fromtimestamp(again.at) == datetime(2026, 3, 9, 20, 15)
    clock.at = datetime(2026, 3, 9, 20, 15)
    second = meds.reminder_due(again)
    assert second and second.key == note.key
    app.notifications._store.drop_plan("meds", again.key)
    assert not [one for one in planned(app) if one.key.startswith("again:")], "only once more"
    meds.reminder_due(first)
    assert [one for one in planned(app) if one.key.startswith("again:")]
    meds._write(_call(medicine=medicine, slot="2026-03-09T20:00", state="taken"))
    assert not [one for one in planned(app) if one.key.startswith("again:")], "it was taken"
    assert meds.reminder_due(again) is None


def test_only_the_next_moment_is_planned(app: Application, meds: MedsAddon, clock: Clock) -> None:
    first = meds.cabinet.save(form())
    meds.cabinet.save(
        form(name="Silent", remind=False, plan={**DAILY, "times": [{"at": "13:00", "amount": 1}]})
    )
    (reminder,) = on(app, clock)
    assert reminder.at == datetime(2026, 3, 9, 20, 0).timestamp()
    assert "Ibuprofen" not in reminder.title + reminder.text
    meds.cabinet.archive(first.id, True)
    meds.plan_reminders(clock())
    assert planned(app) == []


def test_a_reminder_names_the_medicine_only_inside_of_veil(app: Application, meds: MedsAddon, clock: Clock) -> None:  # fmt: skip
    meds.cabinet.save(form())
    meds.cabinet.save(form(name="Vitamin D", strength=None, form="drops"))
    (reminder,) = on(app, clock)
    clock.at = datetime(2026, 3, 9, 20, 0)
    note = meds.reminder_due(reminder)
    assert note is not None and note.text == "2 medicines are planned for now."
    assert note.private == "2 × Ibuprofen 400 mg, 2 × Vitamin D" and note.key == "dose:2026-03-09T20:00"
    assert planned(app)[0].at == datetime(2026, 3, 10, 8, 0).timestamp()


def test_the_button_of_a_reminder_writes_down_everything_that_is_open(app: Application, meds: MedsAddon, clock: Clock) -> None:  # fmt: skip
    first, second = meds.cabinet.save(form()), meds.cabinet.save(form(name="Other"))
    clock.at = datetime(2026, 3, 9, 20, 5)
    meds.log.write({"medicine": second.id, "slot": "2026-03-09T20:00", "state": "skipped"})
    meds.note_action("dose:2026-03-09T20:00", "taken")
    entries = {dose["medicine"]: (dose["state"], dose["at"][11:]) for dose in meds.log.day(clock.at.date())["doses"]}  # fmt: skip
    assert entries == {first.id: ("taken", "20:05"), second.id: ("skipped", "20:00")}
    clock.at = datetime(2026, 3, 10, 9, 30)
    meds.note_action("dose:2026-03-10T08:00", "taken")
    assert {dose["state"] for dose in meds.log.day(clock.at.date())["doses"] if dose["slot"].endswith("08:00")} == {"late"}  # fmt: skip
    for strange in ("dose:x", "supply:1", "dose:2026-03-09", "next"):
        meds.note_action(strange, "done")


def test_nobody_is_reminded_of_something_that_was_taken(app: Application, meds: MedsAddon, clock: Clock) -> None:  # fmt: skip
    medicine = meds.cabinet.save(form())
    (reminder,) = on(app, clock)
    clock.at = datetime(2026, 3, 9, 20, 0)
    meds.log.write({"medicine": medicine.id, "slot": "2026-03-09T20:00", "state": "taken"})
    assert meds.reminder_due(reminder) is None


def test_after_a_long_pause_only_today_counts(app: Application, meds: MedsAddon, clock: Clock) -> None:
    meds.cabinet.save(form())
    (reminder,) = on(app, clock)
    clock.at = datetime(2026, 3, 11, 9, 0)
    note = meds.reminder_due(reminder)
    assert note is not None and note.text == "1 planned for today is still open." and not note.actions
    clock.at = datetime(2026, 3, 12, 7, 0)
    assert meds.reminder_due(reminder) is None


def test_running_low_is_told_once_and_forgotten_after_a_refill(app: Application, serve: Serve, meds: MedsAddon, clock: Clock) -> None:  # fmt: skip
    browser = serve(app)
    browser.login()
    on(app, clock)
    plan = {"kind": "needed", "amount": 1, "gap": 0, "most": 0}
    saved = browser.post(f"{API}/save", form(plan=plan, stock=5, low=3)).json["medicine"]
    for left in (4, 3, 2):
        assert browser.post(f"{API}/write", {"medicine": saved["id"], "state": "taken"}).status == 200
        assert len(notes(app)) == (left <= 3)
    (note,) = notes(app)
    assert note["href"] == f"meds/medicine/{saved['id']}" and note["private"] == "Ibuprofen 400 mg: 3 left"
    assert "Ibuprofen" not in note["title"] + note["text"]
    assert browser.post(f"{API}/refill", {"id": saved["id"], "count": 30}).json["medicine"]["stock"] == 32
    assert notes(app) == []


# --- For others ---


def test_the_calendar_gets_doses_and_the_day_of_a_refill(app: Application, meds: MedsAddon) -> None:
    medicine = meds.cabinet.save(form(stock=9, low=2))  # Three a day: two in the evening, one in the morning.
    feeds = app.addons.calendar_feeds
    assert [feed["feed"] for feed in feeds.offered() if feed["source"] == "meds"] == ["doses", "refills"]
    doses = feeds.read("meds", "doses", START.date(), date(2026, 3, 10))["items"]
    assert [(dose["day"], dose["time"], dose["title"], dose["href"]) for dose in doses] == [
        ("2026-03-09", "20:00", "Ibuprofen 400 mg", "meds/day/2026-03-09"),
        ("2026-03-10", "08:00", "Ibuprofen 400 mg", "meds/day/2026-03-10"),
        ("2026-03-10", "20:00", "Ibuprofen 400 mg", "meds/day/2026-03-10"),
    ]  # fmt: skip
    (refill,) = feeds.read("meds", "refills", START.date(), date(2026, 3, 31))["items"]
    assert refill["day"] == "2026-03-11" and refill["href"] == f"meds/medicine/{medicine.id}"


def test_the_search_and_the_homepage(app: Application, meds: MedsAddon, clock: Clock) -> None:
    from veil.core.finding import Query

    assert meds.glance("today") is None
    medicine = meds.cabinet.save(form())
    (found,) = meds.find_items(Query.of("ibu food"))
    assert found.path == f"medicine/{medicine.id}" and found.title == "Ibuprofen 400 mg"
    glance = meds.glance("today")
    assert glance is not None and glance.value == "Next at 20:00" and "Ibuprofen" not in glance.text
    clock.at = datetime(2026, 3, 9, 20, 0)
    due = meds.glance("today")
    assert due is not None and due.value == "1 to take" and due.part == 0


def test_a_table_and_json_can_be_taken_along(app: Application, serve: Serve, meds: MedsAddon) -> None:
    browser = serve(app)
    browser.login()
    saved = browser.post(f"{API}/save", form(name="=HYPERLINK(1)", plan={"kind": "needed", "amount": 0.5, "gap": 0, "most": 0})).json["medicine"]  # fmt: skip
    browser.post(f"{API}/write", {"medicine": saved["id"], "state": "taken", "note": '@home, "again"'})
    file = browser.get(f"{API}/export?form=csv&first=2026-03-01").json
    rows = list(csv.DictReader(io.StringIO(file["text"].removeprefix("\ufeff"))))
    assert rows == [{"Day": "2026-03-09", "Planned": "", "Medicine": "'=HYPERLINK(1)", "Dose": "400 mg", "Amount": "0.5", "What happened": "Taken", "Taken at": "2026-03-09 12:00", "Note": "'@home, \"again\""}]  # fmt: skip
    content = json.loads(browser.get(f"{API}/export?form=json").json["text"])
    assert content["medicines"][0]["name"] == "=HYPERLINK(1)" and content["doses"][0]["state"] == "taken"
    for wrong in ("first=x", "first=2010-01-01", "last=2026-03-10", "first=2026-03-09&last=2026-03-08", "medicine=99"):  # fmt: skip
        assert browser.get(f"{API}/export?{wrong}").status in {400, 404}, wrong


def test_a_photo_is_written_again_and_goes_with_the_medicine(app: Application, serve: Serve, meds: MedsAddon, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    browser = serve(app)
    browser.login()
    saved = browser.post(f"{API}/save", form()).json["medicine"]
    picture = tmp_path / "box.jpg"
    Image.new("RGB", (2000, 1000), "teal").save(picture)
    names = []
    for _ in range(2):
        ref = upload(browser, "box.jpg", picture.read_bytes()).json["file"]["ref"]
        names.append(browser.post(f"{API}/photo", {"id": saved["id"], "file": ref}).json["medicine"]["photo"])
    folder = meds.context.storage / "photos"
    assert [file.stem for file in folder.iterdir()] == [names[1]] != [names[0]]
    shown = browser.get(f"{API}/photo/{names[1]}")
    assert shown.headers["Content-Type"] == "image/webp" and shown.body[8:12] == b"WEBP"
    for wrong in ("x", "..%2f..%2fveil.db", names[0]):
        assert browser.get(f"{API}/photo/{wrong}").status == 404
    (meds.context.storage / "other.webp").write_bytes(b"x")
    for wrong in ("../other", str(meds.context.storage / "other"), ""):
        with pytest.raises(Problem):
            meds.photos.path(wrong)
    monkeypatch.setattr("veil.core.media.kept_pictures.has_room", lambda folder, size: False)
    ref = upload(browser, "box.jpg", picture.read_bytes()).json["file"]["ref"]
    assert browser.post(f"{API}/photo", {"id": saved["id"], "file": ref}).status == 507
    assert [file.stem for file in folder.iterdir()] == [names[1]]
    assert browser.post(f"{API}/delete", {"id": saved["id"]}).status == 200
    assert list(folder.iterdir()) == [] and meds.cabinet._database.read("SELECT * FROM meds_plans") == []


def test_a_restored_backup_without_photos_forgets_them(app: Application, meds: MedsAddon) -> None:
    medicine = meds.cabinet.save(form())
    meds.cabinet.set_photo(medicine.id, "a" * 32)
    MedsAddon.restored(app.database, meds.context.storage)
    assert meds.cabinet.get(medicine.id).photo == ""


def test_other_devices_hear_about_a_change(app: Application, serve: Serve, meds: MedsAddon, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    told: list[Any] = []
    monkeypatch.setattr(meds.context, "tell_pages", lambda data=None: told.append(data))
    browser: Browser = serve(app)
    browser.login()
    saved = browser.post(f"{API}/save", form()).json["medicine"]
    assert browser.get(f"{API}/day").json["any"] and len(told) == 1
    assert (
        browser.post(f"{API}/archive", {"id": saved["id"], "archived": True}).status == 200 and len(told) == 2
    )


def test_the_unit_is_said_in_the_language_of_the_person(meds: MedsAddon) -> None:
    kept, own = (meds.cabinet.save(form(name=name, strength=1000, unit=name)) for name in ("IU", "puffs"))
    assert (kept.dose, own.dose) == ("1000 IU", "1000 puffs")
    with speaking("es"):
        assert (kept.dose, own.dose) == ("1000 UI", "1000 puffs"), "what somebody wrote stays"
    assert kept.unit == "IU"
