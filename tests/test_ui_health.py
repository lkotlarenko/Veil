# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Health in a real browser: a day, the body, habits, trends, other programs and every kind of input."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from tests.browser import (  # type: ignore[attr-defined]
    CHECK_DESIGN,
    FAKE_PAD,
    OpenPage,
    Pad,
    playwright,
)
from tests.helpers import Browser
from tests.looks import LOOKS
from tests.test_drop import put
from veil.addons.health.addon import HealthAddon
from veil.app import Application

expect = playwright.expect
DESKTOP = {"viewport": {"width": 1280, "height": 800}}
PHONE = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
NOW = datetime(2026, 3, 9, 12, 0)


@pytest.fixture
def health(filled: Application) -> HealthAddon:
    addon = filled.addons.addons["health"]
    assert isinstance(addon, HealthAddon)
    addon._clock = addon.diary._clock = NOW.timestamp
    return addon


def fill(health: HealthAddon) -> None:
    diary, habits = health.diary, health.habits
    for day in range(1, 10):
        diary.add({"what": "water", "value": 1000 + day * 100, "day": f"2026-03-0{day}", "time": "08:00"})
        diary.add({"what": "weight", "value": 81 - day / 5, "day": f"2026-03-0{day}", "time": "07:00"})
        diary.check_in({"day": f"2026-03-0{day}", "marks": {"mood": 1 + day % 5, "sleep": 7.5}})
    diary.set_goal({"what": "weight", "low": 74, "high": 78})
    diary.save_tracker({"name": "Headache", "kind": "yes", "icon": "brain", "colour": "purple"})
    habits.save({"name": "Smoking", "kind": "quit", "began": "2026-03-02T08:00", "reason": "My children", "helps": "A walk", "icon": "leaf", "colour": "green"})  # fmt: skip
    habits.save({"name": "Stretching", "kind": "build", "icon": "dumbbell", "colour": "blue"})


def look_at_all(page: Any) -> None:
    start = page.evaluate("location.href").split("#")[0]
    main = page.locator("main")
    for place, seen in (("today", "How are you?"), ("day/2026-03-04", "How was this day?"), ("body", "Resting pulse"), ("habits", "Smoking"), ("habit/1", "Why it matters to you"),
                        ("habit/2", "The last four weeks"), ("trends/weight", "Average of 7 days"), ("trends/water", "Days with a value"), ("import", "Export your data")):  # fmt: skip
        page.goto(f"{start}#/health/{place}")
        expect(main.get_by_text(seen).first).to_be_visible()
        assert page.evaluate(CHECK_DESIGN) == [], place
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), place
    for place, name in (("today", "Goal and cups"), ("today", "Another amount"), ("today", "Custom trackers"), ("body", "Add entry"), ("body", "Range"),
                        ("habits", "Add a habit"), ("habit/1", "I have a craving"), ("habit/1", "Start again")):  # fmt: skip
        page.goto(f"{start}#/health/{place}")
        main.get_by_role("button", name=name, exact=True).click()
        expect(page.get_by_role("dialog")).to_be_visible()
        assert page.evaluate(CHECK_DESIGN) == [], name
        page.keyboard.press("Escape")
        expect(page.get_by_role("dialog")).to_have_count(0)


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_every_page_is_easy_to_read(open_page: OpenPage, health: HealthAddon, theme: str, size: dict[str, Any]) -> None:  # fmt: skip
    fill(health)
    look_at_all(open_page("#/health", color_scheme=theme, **size))


@pytest.mark.parametrize("look", ["small-largest", "small-contrast", "phone-wide-letters", "zoomed"])
def test_every_page_in_other_looks(open_page: OpenPage, health: HealthAddon, look: str) -> None:
    fill(health)
    options, prefs = LOOKS[look]
    page = open_page("#/health", **options)
    page.evaluate(f"localStorage.setItem('veil.prefs', {json.dumps(json.dumps({'guideSeen': True, **prefs}))}); 0")  # fmt: skip
    page.reload()
    look_at_all(page)


def test_water_with_one_tap(open_page: OpenPage, health: HealthAddon) -> None:
    page = open_page("#/health", **PHONE)
    page.get_by_role("button", name="Bottle").click()
    ring = page.get_by_role("img", name=re.compile("500 ml of 2 l"))
    expect(ring).to_be_visible()
    for _ in range(3):
        page.get_by_role("button", name="Bottle").click()
        page.wait_for_timeout(150)
    expect(page.locator("main").get_by_text("Goal reached").first).to_be_visible()
    page.locator("summary", has_text="4 drinks").click()
    page.get_by_role("button", name="Delete the drink of").first.click()
    expect(page.get_by_text("500 ml left")).to_be_visible()

    page.get_by_role("button", name="Goal and cups").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Goal of a day (ml)").fill("1500")
    dialog.get_by_role("button", name="Remove Small glass").click()
    dialog.get_by_role("button", name="Add a cup").click()
    dialog.get_by_label("Name").last.fill("Teapot")
    dialog.get_by_label("Holds (ml)").last.fill("750")
    dialog.get_by_role("button", name="Save").click()
    expect(page.get_by_role("button", name="Teapot")).to_be_visible()
    expect(page.get_by_role("button", name="Small glass")).to_have_count(0)
    expect(page.locator("main").get_by_text("Goal reached").first).to_be_visible()


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_cups_with_names_of_every_length_stand_straight(open_page: OpenPage, health: HealthAddon, size: dict[str, Any]) -> None:  # fmt: skip
    health.diary.save_cups([{"name": name, "amount": amount, "icon": "cup-soda"} for name, amount in
                            (("Tea", 200), ("The large glass from the kitchen", 300), ("Cup", 400), ("Bottle for the way to work", 500))])  # fmt: skip
    page = open_page("#/health/today", **size)
    expect(page.get_by_role("button", name="Bottle for the way to work")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []


def test_a_check_in_takes_a_few_taps(open_page: OpenPage, health: HealthAddon) -> None:
    page = open_page("#/health", **PHONE)
    good = page.get_by_role("button", name="Good", exact=True)
    good.click()
    expect(good).to_have_attribute("aria-pressed", "true")
    expect(good).to_be_focused()  # Also after the page was drawn again.
    page.get_by_role("button", name="30 minutes more").click()
    expect(page.get_by_text("7 h 30 min")).to_be_visible()
    page.get_by_role("button", name="30 minutes more").click()
    expect(page.get_by_text("8 h", exact=True)).to_be_visible()
    page.get_by_label("Note").fill("A long walk")
    page.get_by_role("group", name="Energy").get_by_role("button", name="4 of 5").click()
    expect(page.get_by_label("Note")).to_have_value("A long walk")  # Nothing typed is lost.
    page.get_by_role("button", name="Save the note").click()
    expect(page.get_by_role("button", name="Save the note")).to_be_hidden()
    day = health.diary.day(NOW.date())
    assert (day["marks"], day["note"]) == ({"mood": 4, "sleep": 8, "energy": 4}, "A long walk")
    good.click()
    expect(good).to_have_attribute("aria-pressed", "false")

    page.get_by_role("button", name="Custom trackers").click()
    page.get_by_role("dialog").get_by_label("Name").fill("Pages")
    page.get_by_role("dialog").get_by_role("button", name="A number").click()
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    page.get_by_role("button", name="Pages: not yet. Change").click()
    page.get_by_role("dialog").get_by_label("Pages").fill("12,5")
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    expect(page.get_by_role("button", name="Pages: 12.5. Change")).to_be_visible()


def test_weight_in_pounds(open_page: OpenPage, health: HealthAddon) -> None:
    health.context.settings.set("weight_unit", "Pounds and inches")
    page = open_page("#/health/body", **DESKTOP)
    page.get_by_role("button", name="Add entry").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Weight (lb)").fill("oops")
    dialog.get_by_role("button", name="Save").click()
    expect(dialog.get_by_role("alert")).to_have_text("Enter a number.")
    dialog.get_by_label("Weight (lb)").fill("165.5")
    dialog.get_by_role("button", name="Save").click()
    row = page.locator("main li").get_by_role("button", name=re.compile("165.5 lb"))
    expect(row).to_be_visible()
    assert health.diary.newest()["weight"]["value"] == pytest.approx(75.07, abs=0.01)
    row.click()
    dialog.get_by_role("button", name="Delete").click()
    page.get_by_role("dialog").last.get_by_role("button", name="Delete").click()
    expect(page.get_by_text("Nothing here yet.")).to_be_visible()


def test_starting_again_keeps_the_days_before(open_page: OpenPage, health: HealthAddon) -> None:
    fill(health)
    page = open_page("#/health/habit/1", **PHONE)
    main = page.locator("main")
    expect(main.get_by_text("7 days. Well done!")).to_be_visible()
    main.get_by_role("button", name="I have a craving").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_text("A walk")).to_be_visible()
    dialog.get_by_role("button", name="Stress").click()
    dialog.get_by_role("button", name="Add entry").click()
    expect(main.get_by_text("You got through one.")).to_be_visible()
    main.get_by_role("button", name="Start again").click()
    expect(dialog.get_by_text("You managed 7 days.")).to_be_visible()
    dialog.get_by_role("button", name="Start again").click()
    expect(main.get_by_text("Times before")).to_be_visible()
    assert (health.habits.one("1")["habit"]["days"], health.habits.one("1")["habit"]["total"]) == (0, 7)
    main.get_by_role("button", name="Take back the last new start").click()
    page.get_by_role("dialog").get_by_role("button", name="Take back").click()
    expect(main.get_by_text("7 days. Well done!")).to_be_visible()


def test_trends_beside_another_tool(open_page: OpenPage, health: HealthAddon) -> None:
    fill(health)
    page = open_page("#/health/trends/weight", **DESKTOP)
    main = page.locator("main")
    expect(main.get_by_text("Your range")).to_be_visible()
    main.get_by_role("button", name="Compare with another tool").click()
    page.get_by_role("dialog").get_by_role("button", name=re.compile("Meds")).click()
    expect(main.get_by_text("nothing in this time")).to_be_visible()
    main.get_by_role("group", name="What to look at").get_by_role("button", name="Mood").click()
    expect(main.get_by_text("of 5").first).to_be_visible()
    assert page.evaluate("location.hash") == "#/health/trends/mood"


def test_data_comes_in_and_goes_back(open_page: OpenPage, health: HealthAddon, tmp_path: Path) -> None:
    page = open_page("#/health/import", **DESKTOP)
    table = tmp_path / "scale.csv"
    table.write_text("Date,Weight (kg)\n2026-03-01,80.5\n2026-03-02,80.1\n")
    main = page.locator("main")
    with page.expect_file_chooser() as chooser:
        main.get_by_role("button", name="From this device").click()
    chooser.value.set_files(table)
    main.get_by_role("button", name="Continue").click()
    expect(main.get_by_text("New in “scale.csv”")).to_be_visible()
    assert health.diary.newest() == {}  # Looking writes nothing.
    main.get_by_role("button", name="Import everything").click()
    expect(main.get_by_text("Your data is here")).to_be_visible()
    assert health.diary.newest()["weight"]["value"] == 80.1
    main.get_by_role("button", name="Take it back").click()
    page.get_by_role("dialog").get_by_role("button", name="Take back").click()
    expect(main.get_by_role("button", name="Continue")).to_be_visible()
    assert health.diary.newest() == {}


def test_all_of_it_as_a_file(open_page: OpenPage, health: HealthAddon) -> None:
    fill(health)
    page = open_page("#/health/import", **DESKTOP)
    with page.expect_download() as download:
        page.get_by_role("button", name="Save: Everything (JSON)").click()
    assert json.loads(Path(download.value.path()).read_text())["habits"][0]["name"] == "Smoking"
    expect(page.get_by_text("Your file is ready")).to_be_visible()


def test_everything_works_with_a_gamepad(open_page: OpenPage, health: HealthAddon) -> None:
    fill(health)
    page = open_page("#/health", **DESKTOP)
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.get_by_role("button", name="Bottle")).to_be_visible()
    pad = Pad(page)
    pad.walk_to("Bottle")
    pad.press("A")
    expect(page.get_by_text("2.4 l", exact=True).first).to_be_visible()
    pad.walk_to("Write down your weight")
    pad.press("A")
    expect(page.get_by_role("dialog").get_by_label("Weight (kg)")).to_be_focused()
    pad.press("A")
    pad.type("70")
    pad.press("START")
    expect(page.get_by_role("dialog")).to_have_count(0)
    assert health.diary.newest()["weight"]["value"] == 70
    page.evaluate("location.hash = '#/health/habit/1'; 0")
    expect(page.get_by_text("Next milestone")).to_be_visible()
    pad.press("B")
    expect(page.get_by_role("button", name="Bottle")).to_be_visible()  # Back to where it came from.


def test_the_export_of_a_phone_comes_through_drop(
    open_page: OpenPage, browser: Browser, health: HealthAddon
) -> None:
    """A phone puts its export into Drop. On the computer, Health finds it there."""
    put(browser, "export.xml", b'<?xml version="1.0"?><HealthData><Record type="HKQuantityTypeIdentifierBodyMass" unit="kg" startDate="2026-03-01 08:00:00 +0100" value="80.5"/></HealthData>')  # fmt: skip
    page = open_page("#/health/import", **DESKTOP)
    page.get_by_role("button", name="From Drop").click()
    page.get_by_role("dialog").get_by_text("export.xml").click()
    page.get_by_role("dialog").get_by_role("button", name="Use").click()
    page.get_by_role("button", name="Continue").click()
    expect(page.get_by_text("New in “export.xml”")).to_be_visible()


@pytest.mark.parametrize("size", [PHONE, DESKTOP])
def test_tips_are_asked_for_and_become_goals(open_page: OpenPage, health: HealthAddon, size: dict[str, Any]) -> None:  # fmt: skip
    fill(health)
    page = open_page("#/health/today", **size)
    page.get_by_role("link", name="Tips for you").click()
    go = page.get_by_role("button", name="Show tips")
    expect(go).to_be_disabled()
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("switch", name="I have read this").check()
    go.click()
    page.get_by_role("button", name="Write down my height").click()
    page.get_by_label("Height (cm)").fill("180")
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    expect(page.get_by_text("the usual reference range is 59.9 kg to 80.7 kg")).to_be_visible()
    page.get_by_role("button", name="Use as my goal: 59.9 kg to 80.7 kg").click()
    page.get_by_label("Up to (kg)").fill("78")
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    assert health.diary.goal("weight", NOW.date()) == (59.9, 78)
    page.get_by_role("button", name="Use as my goal: 2.4 l").click()
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    expect(page.get_by_text("Your goal: 2.4 l")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    if folder := os.environ.get("SHOTS"):
        page.screenshot(path=f"{folder}/health-tips-{size['viewport']['width']}.png", full_page=True)
    page.get_by_role("button", name="Turn tips off").click()
    expect(go).to_be_visible()
