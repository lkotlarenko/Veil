# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Medicines and habits are private. Whoever shows one of them shows nothing else."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any

import pytest

from tests.files import picture
from tests.household import Person
from tests.test_sharing import anna, ben, fetch, give, keep, look, post, share, shares  # noqa: F401
from veil.addons.meds.addon import MedsAddon
from veil.addons.meds.given import plan_text

PLAN = {"kind": "times", "times": [{"at": "00:00", "amount": 1}, {"at": "23:59", "amount": 2}], "days": {"kind": "all"}, "from": "2026-01-01", "until": ""}  # fmt: skip


def medicine(person: Person, name: str = "Salt", **more: Any) -> dict[str, Any]:
    data = {"name": name, "strength": 5, "unit": "mg", "form": "tablet", "colour": "teal", "note": "With food", "stock": 12, "low": 3, "remind": True, "plan": PLAN, **more}  # fmt: skip
    return dict(post(person, "addons/meds/save", data)["medicine"])


def test_a_medicine_is_shown_with_today_and_nothing_else(anna: Person, ben: Person) -> None:  # noqa: F811
    mine, other = medicine(anna), medicine(anna, "Secret drops")
    day = date.today()
    sent = anna.browser.send("POST", "/api/files/upload", picture(3), {"Content-Type": "application/octet-stream", "X-Veil-Name": "box.png"}).json["file"]  # fmt: skip
    post(anna, "addons/meds/photo", {"id": mine["id"], "file": sent["ref"]})
    shared = share(anna, ben, "meds", "medicine", mine["id"], "read")
    post(anna, "addons/meds/write", {"medicine": mine["id"], "slot": f"{day}T23:59", "state": "skipped", "note": "Felt sick"})  # fmt: skip
    post(anna, "addons/meds/write", {"medicine": other["id"], "slot": f"{day}T23:59", "state": "taken"})
    shown = look(ben, shared)
    assert (shown["title"], shown["text"]) == ("Salt 5 mg", "With food")
    facts = dict(shown["facts"])
    assert (facts["Schedule"], facts["Supply"]) == ("Every day: 00:00 (× 1), 23:59 (× 2)", "12")
    assert shown["pairs"][-1] == ["23:59", "Left out"]
    assert "Felt sick" not in json.dumps(shown) and "Secret" not in json.dumps(shown)
    assert [file["id"] for file in shown["files"]] == ["photo"]
    assert fetch(ben, shared, "photo").status == 200
    for name in ("../photo", "", str(other["id"])):
        assert fetch(ben, shared, name).status == 404
    meds = anna.space.addons.addons["meds"]
    assert isinstance(meds, MedsAddon)
    assert meds.shared_file("medicine", str(mine["id"]), "other", small=False) is None
    # Looking is all that was allowed, and the real pages of Meds are those of Ben.
    post(ben, "shared/keep", {"id": shared}, 403)
    assert ben.browser.get("/api/addons/meds/medicines").json["medicines"] == []
    assert ben.browser.get(f"/api/addons/meds/medicine/{mine['id']}").status == 404
    post(anna, "addons/meds/delete", {"id": mine["id"]})
    look(ben, shared, 404)


def test_the_copy_of_a_medicine_is_a_new_one(anna: Person, ben: Person) -> None:  # noqa: F811
    mine = medicine(anna)
    post(anna, "addons/meds/write", {"medicine": mine["id"], "slot": f"{date.today()}T23:59", "state": "taken"})  # fmt: skip
    shared = share(anna, ben, "meds", "medicine", mine["id"], "copy")
    kept = keep(ben, shared)
    (copy,) = ben.browser.get("/api/addons/meds/medicines").json["medicines"]
    assert kept["path"] == f"medicine/{copy['id']}"
    assert (copy["name"], copy["note"], copy["plan"], copy["stock"]) == ("Salt", "With food", PLAN, None)
    assert ben.space.database.read("SELECT COUNT(*) AS n FROM meds_doses")[0]["n"] == 0
    before = (date.today() - timedelta(days=1)).isoformat()
    assert ben.browser.get(f"/api/addons/meds/day?day={before}").json["doses"] == [], "nothing was missed"


@pytest.mark.parametrize(
    ("plan", "text"),
    [
        ({"kind": "needed", "amount": 1, "gap": 0, "most": 0}, "When needed"),
        ({"kind": "hours", "every": 8, "at": "06:00", "amount": 1}, "Every 8 hours, from 06:00"),
        ({**PLAN, "times": [{"at": "08:00", "amount": 0.5}], "days": {"kind": "week", "on": [1, 5]}}, "Monday, Friday: 08:00 (× 0.5)"),
        ({**PLAN, "times": [{"at": "08:00", "amount": 1}], "days": {"kind": "cycle", "on": 21, "off": 7}}, "21 days with it, 7 days without: 08:00 (× 1)"),
        ({**PLAN, "times": [{"at": "08:00", "amount": 1}], "days": {"kind": "every", "days": 10}}, "Every 10 days: 08:00 (× 1)"),
    ],
)  # fmt: skip
def test_every_schedule_is_said_in_words(plan: dict[str, Any], text: str) -> None:
    assert plan_text(plan) == text


def test_a_habit_is_shown_without_reasons_and_cravings(anna: Person, ben: Person) -> None:  # noqa: F811
    began = (datetime.now() - timedelta(days=9)).strftime("%Y-%m-%dT%H:%M")
    look_of = {"icon": "flame", "colour": "teal", "kind": "quit"}
    habit = post(anna, "addons/health/habit/save", {"name": "No sugar", "reason": "My secret reason", "helps": "Tea with secrets", "began": began, **look_of})["id"]  # fmt: skip
    post(anna, "addons/health/habit/save", {"name": "Hidden habit", "reason": "", "helps": "", "began": began, **look_of})  # fmt: skip
    post(anna, "addons/health/urge", {"id": habit, "strength": 3, "trigger": "Party", "note": "secret craving"})  # fmt: skip
    shared = share(anna, ben, "health", "habit", habit, "copy")
    shown = look(ben, shared)
    facts = dict(shown["facts"])
    assert shown["title"] == "No sugar"
    assert (facts["Days in a row"], facts["Next milestone"]) == ("9 days", "14 days")
    text = json.dumps(shown).lower()
    assert "secret" not in text and "party" not in text and "hidden" not in text
    keep(ben, shared)
    (copy,) = ben.browser.get("/api/addons/health/habits").json["habits"]
    assert (copy["name"], copy["days"], copy["reason"], copy["helps"]) == ("No sugar", 0, "", "")
    assert ben.space.database.read("SELECT COUNT(*) AS n FROM health_urges")[0]["n"] == 0


def test_the_number_of_another_habit_shows_nothing(anna: Person, ben: Person) -> None:  # noqa: F811
    """After a restore, the same number may belong to something that nobody shared."""
    data = {"name": "Stretch", "reason": "", "helps": "", "icon": "flame", "colour": "teal", "kind": "build"}
    habit = post(anna, "addons/health/habit/save", data)["id"]
    shared = share(anna, ben, "health", "habit", habit, "read")
    anna.space.database.write("DELETE FROM health_habits")
    anna.space.database.write("DELETE FROM sqlite_sequence WHERE name = 'health_habits'")
    assert post(anna, "addons/health/habit/save", {**data, "name": "Something private"})["id"] == habit
    look(ben, shared, 404)
    assert shares(ben)["got"] == []


@pytest.mark.parametrize(("addon", "kind"), [("health", "habit"), ("meds", "medicine")])
def test_only_what_is_there_can_be_given(anna: Person, ben: Person, addon: str, kind: str) -> None:  # noqa: F811
    for item in ("1", "0", "-1", "x", "1 OR 1", "²"):
        give(anna, addon, kind, item, {ben.id: "read"}, 404)
    give(anna, addon, "report", "1", {ben.id: "read"}, 400)
