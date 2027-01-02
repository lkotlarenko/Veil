# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Meds in a real browser: the checklist, the form, the history and every kind of input."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from tests.browser import (  # type: ignore[attr-defined]
    CHECK_DESIGN,
    FAKE_PAD,
    OpenPage,
    Pad,
    playwright,
)
from tests.helpers import wait_for
from veil.addons.meds.addon import MedsAddon
from veil.app import Application

expect = playwright.expect
DESKTOP = {"viewport": {"width": 1280, "height": 800}}
PHONE = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
START = datetime(2026, 3, 9, 12, 0)


@pytest.fixture
def meds(filled: Application) -> MedsAddon:
    """It is always noon on a Monday, a week after everything began."""
    addon = filled.addons.addons["meds"]
    assert isinstance(addon, MedsAddon)
    addon._clock = addon.cabinet._clock = START.timestamp
    return addon


def add(meds: MedsAddon, name: str = "Ibuprofen", **more: Any) -> int:
    plan = {
        "kind": "times", "times": [{"at": "08:00", "amount": 1}, {"at": "20:00", "amount": 2}], "days": {"kind": "all"}, "from": "2026-03-01", "until": "",
    }  # fmt: skip
    medicine = meds.cabinet.save({"name": name, "strength": 400, "unit": "mg", "form": "tablet", "colour": "teal", "note": "With food", "stock": None, "low": 0, "remind": True, "plan": plan, **more})  # fmt: skip
    meds.cabinet._database.write("UPDATE meds_plans SET since = '2026-03-02T00:00'")
    return medicine.id


NEEDED = {"kind": "needed", "amount": 1, "gap": 6, "most": 3}


def dose(page: Any, name: str, at: int = 0) -> Any:
    return page.locator(".md-dose").filter(has_text=name).nth(at)


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_every_page_is_easy_to_read(open_page: OpenPage, meds: MedsAddon, theme: str, size: dict[str, Any]) -> None:  # fmt: skip
    first = add(meds, "A medicine with quite a long name for this small screen", stock=5, low=7)
    add(meds, "Vitamin D", form="drops", colour="yellow")
    add(meds, "Paracetamol", plan=NEEDED)
    meds.cabinet.archive(add(meds, "Old one"), True)
    for day, state in ((3, "taken"), (4, "late"), (5, "skipped"), (6, "taken")):
        meds.log.write({"medicine": first, "slot": f"2026-03-0{day}T08:00", "state": state, "note": "A reason"})  # fmt: skip
    page = open_page("#/meds", color_scheme=theme, **size)
    for place, seen in (
        ("today", "When needed"), ("day/2026-03-05", "A reason"), ("medicines", "No longer taken"), (f"medicine/{first}", "It is time to get more."), (f"edit/{first}", "Remind me"),
        ("history", "Month by month"), ("summary", "Written down by"),
    ):  # fmt: skip
        page.goto(page.url.split("#")[0] + f"#/meds/{place}")
        expect(page.locator("main").get_by_text(seen).first).to_be_visible()
        assert page.evaluate(CHECK_DESIGN) == [], place
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), place


def test_the_first_medicine(open_page: OpenPage, meds: MedsAddon) -> None:
    page = open_page("#/meds", expect="400", **PHONE)
    page.get_by_role("button", name="Add a medicine").click()
    expect(page.get_by_role("heading", name="New medicine")).to_be_visible()
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_role("alert").filter(has_text="Enter the name")).to_be_visible()
    page.get_by_label("Name", exact=True).fill("Amoxicillin")
    page.get_by_label("Strength per unit").fill("0.125")
    page.get_by_role("button", name="Capsule").click()
    page.get_by_role("button", name="Purple").click()
    page.get_by_role("button", name=re.compile("^Time 1")).click()
    dialog = page.get_by_role("dialog", name="Time 1")
    assert page.evaluate(CHECK_DESIGN) == []
    dialog.get_by_role("group", name="Hour").get_by_role("button", name="7:00 AM", exact=True).click()
    dialog.get_by_role("button", name="30 minutes").click()
    dialog.get_by_role("button", name="Use this time").click()
    page.get_by_role("button", name="Add a time").click()
    dialog = page.get_by_role("dialog", name="Another time")
    dialog.get_by_role("textbox").fill("25:00")
    dialog.get_by_role("button", name="Use this time").click()
    expect(dialog.get_by_role("alert")).to_have_text("Enter a time such as 8:30.")
    dialog.get_by_role("textbox").fill("7:15 pm")
    dialog.get_by_role("button", name="Use this time").click()
    page.get_by_role("button", name="Certain days").click()
    page.get_by_role("group", name="Days of the week").get_by_role("button", name="Tuesday").click()
    page.get_by_role("button", name=re.compile("^Last day")).click()
    dialog = page.get_by_role("dialog", name="Last day")
    assert page.evaluate(CHECK_DESIGN) == []
    dialog.get_by_role("button", name="Next month").click()
    dialog.get_by_role("button", name="Friday, April 10, 2026").click()
    page.get_by_role("switch", name="Track remaining supply").check()
    page.get_by_role("spinbutton", name="How many you have").fill("30")
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="Save").click()
    wait_for(lambda: meds.cabinet.all())
    (medicine,) = meds.cabinet.all()
    assert (medicine.title, medicine.form, medicine.colour, medicine.stock, medicine.low) == ("Amoxicillin 0.125 mg", "capsule", "purple", 30, 7)  # fmt: skip
    assert medicine.plan == {
        "kind": "times", "times": [{"at": "07:30", "amount": 1}, {"at": "19:15", "amount": 1}], "days": {"kind": "week", "on": [1, 3, 4, 5]},
        "from": "2026-03-09", "until": "2026-04-10",
    }  # fmt: skip
    expect(dose(page, "Amoxicillin")).to_be_visible()  # Back on the page of today.


def test_a_day_is_ticked_and_corrected(open_page: OpenPage, meds: MedsAddon) -> None:
    add(meds, stock=10)
    add(meds, "Vitamin D", form="drops")
    page, other = open_page("#/meds", **DESKTOP), open_page("#/meds", **PHONE)
    expect(page.get_by_text("0 of 4 confirmed.")).to_be_visible()
    page.get_by_role("button", name="Taken: Ibuprofen").first.click()
    expect(dose(page, "Ibuprofen")).to_contain_text("Taken at 8:00 AM")
    expect(dose(other, "Ibuprofen")).to_contain_text("Taken at 8:00 AM")  # Without a reload.
    assert page.evaluate("document.activeElement.textContent") == "Undo"
    page.keyboard.press("Enter")
    expect(page.get_by_text("0 of 4 confirmed.")).to_be_visible()
    assert meds.cabinet.active()[0].stock == 10

    page.get_by_role("button", name="Something else: Ibuprofen").first.click()
    page.get_by_role("button", name="Taken at another time").click()
    page.get_by_role("textbox", name="Time").fill("9:45")
    page.keyboard.press("Enter")
    expect(dose(page, "Ibuprofen")).to_contain_text("Taken late at 9:45 AM")
    page.get_by_role("button", name="Something else: Vitamin D").first.click()
    page.get_by_role("button", name="Skipped").click()
    page.get_by_label("Reason").fill("Forgot to buy it")
    page.keyboard.press("Enter")
    expect(dose(page, "Vitamin D")).to_contain_text("Skipped")
    expect(dose(page, "Vitamin D")).to_contain_text("“Forgot to buy it”")
    page.get_by_role("button", name="All taken: 8:00 PM").click()
    expect(page.get_by_text("Everything is confirmed.")).to_be_visible()
    page.get_by_role("button", name="Day before").click()
    expect(page.get_by_role("heading", name="Sunday, March 8, 2026")).to_be_visible()
    expect(dose(page, "Ibuprofen")).to_contain_text("Missed")
    page.go_back()
    expect(page.get_by_role("heading", name="Today", exact=True)).to_be_visible()
    page.get_by_role("button", name="Next day").click()
    expect(dose(page, "Ibuprofen")).to_be_visible()
    expect(dose(page, "Ibuprofen").get_by_role("button")).to_have_count(0)


def test_when_needed_repeats_what_somebody_noted(open_page: OpenPage, meds: MedsAddon) -> None:
    add(meds, plan=NEEDED)
    page = open_page("#/meds", **DESKTOP)
    page.get_by_role("button", name="Taken now: Ibuprofen").click()
    expect(page.get_by_text("Your pause ends at 6:00 PM")).to_be_visible()
    page.get_by_role("button", name="Taken now: Ibuprofen").click()
    dialog = page.get_by_role("dialog", name="Already taken?")
    expect(dialog).to_contain_text("at least 6 hours between two times")
    dialog.get_by_role("button", name="Cancel").click()
    assert len(meds.log.day(START.date())["doses"]) == 1
    page.get_by_role("button", name="Taken now: Ibuprofen").click()
    page.get_by_role("button", name="Write it down anyway").click()
    wait_for(lambda: len(meds.log.day(START.date())["doses"]) == 2)


def test_the_page_of_a_medicine(open_page: OpenPage, meds: MedsAddon, tmp_path: Path) -> None:
    number = add(meds, stock=5, low=2)
    Image.new("RGB", (800, 600), "teal").save(tmp_path / "box.png")
    page = open_page("#/meds/medicines", **DESKTOP)
    page.get_by_role("link", name=re.compile("Ibuprofen")).click()
    expect(page.get_by_text("5 tablets left.")).to_be_visible()
    expect(page.get_by_text("They reach 2 on Tuesday, March 10, 2026.")).to_be_visible()
    page.get_by_role("button", name="Refill").click()
    page.get_by_label("How many did you get?").fill("20")
    page.keyboard.press("Enter")
    expect(page.get_by_text("25 tablets left.")).to_be_visible()
    page.get_by_role("button", name="Add a photo").click()
    with page.expect_file_chooser() as chooser:
        page.get_by_role("dialog").get_by_role("button", name="From this device").click()
    chooser.value.set_files(tmp_path / "box.png")
    page.get_by_role("button", name="Use this photo").click()
    expect(page.get_by_role("img", name="Photo of Ibuprofen")).to_be_visible()
    wait_for(lambda: page.evaluate("document.querySelector('.md-photo').naturalWidth") == 800)
    page.get_by_role("button", name="Archive").click()
    expect(page.get_by_text("You no longer take this.")).to_be_visible()
    page.get_by_role("button", name="Take it again").click()
    expect(page.get_by_role("button", name="Archive")).to_be_visible()
    page.get_by_role("button", name="Delete").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete").click()
    expect(page.get_by_text("Nothing here yet.")).to_be_visible()
    assert all(medicine.id != number for medicine in meds.cabinet.all())


def test_a_picture_of_the_gallery_becomes_the_photo(open_page: OpenPage, meds: MedsAddon) -> None:
    add(meds)
    page = open_page("#/gallery", **DESKTOP)

    def send() -> None:
        page.get_by_role("button", name="Select", exact=True).click()
        page.locator(".tile[data-kind='image'], .tile").first.click()
        page.get_by_role("button", name="Use in another tool").click()
        page.get_by_role("dialog").get_by_role("button", name="Use as the photo of a medicine").click()

    send()
    page.get_by_role("dialog").get_by_role("button", name="Ibuprofen 400 mg").click()
    expect(page.get_by_role("img", name="Photo of Ibuprofen")).to_be_visible()
    page.evaluate("location.hash = '#/gallery'")
    send()
    page.get_by_role("dialog").get_by_role("button", name="A new medicine").click()
    page.get_by_label("Name", exact=True).fill("Vitamin D")
    page.get_by_role("button", name="Save", exact=True).click()
    wait_for(lambda: any(medicine.name == "Vitamin D" and medicine.photo for medicine in meds.cabinet.all()))


def test_a_name_is_never_read_as_a_page(open_page: OpenPage, meds: MedsAddon) -> None:
    attack = "<img src=x onerror=alert(1)>"
    first = add(meds, attack, note=f"{attack}\nmore", unit="<b>")
    meds.log.write({"medicine": first, "slot": "2026-03-09T08:00", "state": "skipped", "note": attack})
    page = open_page("#/meds", **DESKTOP)
    expect(page.locator(".md-dose").first).to_be_visible()
    for place in ("today", "medicines", f"medicine/{first}", f"edit/{first}", "history", "summary"):
        page.goto(page.url.split("#")[0] + f"#/meds/{place}")
        wait_for(lambda: page.evaluate("document.querySelector('main').innerHTML.includes('&lt;img') || document.querySelector('.md-page input')?.value.includes('<img')"))  # fmt: skip
        assert page.locator("main img").count() == 0


def test_something_that_is_taken_every_ten_days(open_page: OpenPage, meds: MedsAddon) -> None:
    page = open_page("#/meds/edit/new", **PHONE)
    page.get_by_label("Name", exact=True).fill("Vitamin D")
    page.get_by_role("button", name="Every few days").click()
    page.get_by_role("spinbutton", name="Interval in days").fill("10")
    expect(page.get_by_text("Mar 9, Mar 19, Mar 29 and so on")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="Save").click()
    wait_for(lambda: meds.cabinet.all())
    assert meds.cabinet.all()[0].plan["days"] == {"kind": "every", "days": 10}
    page.evaluate("location.hash = '#/meds/medicines'; 0")
    expect(page.get_by_text("every 10 days")).to_be_visible()
    expect(page.get_by_text("Next: Thursday, March 19, 8:00 AM")).to_be_visible()


def test_whoever_leaves_while_it_saves_stays_where_they_went(open_page: OpenPage, meds: MedsAddon) -> None:  # fmt: skip
    page = open_page("#/meds/edit/new", **DESKTOP)
    page.get_by_label("Name", exact=True).fill("Vitamin D")
    late: list[Any] = []
    page.route("**/api/addons/meds/save", late.append)
    page.get_by_role("button", name="Save").click()
    for _ in range(100):
        if late:
            break
        page.wait_for_timeout(50)
    page.evaluate("location.hash = '#/meds/medicines'; 0")
    expect(page.get_by_role("button", name="Save")).to_be_hidden()
    late[0].continue_()
    expect(page.get_by_text("Saved.")).to_be_visible()
    expect(page.get_by_text("Vitamin D")).to_be_visible()
    assert page.evaluate("location.hash") == "#/meds/medicines"


def test_a_refill_with_two_presses(open_page: OpenPage, meds: MedsAddon) -> None:
    medicine = add(meds, stock=3, low=5)
    meds.cabinet.refill(medicine, 0.5)
    page = open_page("#/meds", **DESKTOP)
    low = page.locator("section").filter(has=page.get_by_role("heading", name="Running low"))
    low.get_by_role("button", name="Refill").click()
    count = page.get_by_role("dialog").get_by_label("How many did you get?")
    expect(count).to_have_value("0.5")  # As many as the last time.
    count.fill("30")
    page.get_by_role("dialog").get_by_role("button", name="Add").click()
    expect(low).to_have_count(0)
    page.evaluate(f"location.hash = '#/meds/medicine/{medicine}'; 0")
    page.get_by_text("Refills (2)").click()
    expect(page.get_by_text("+30 tablets")).to_be_visible()
    page.get_by_role("button", name=re.compile("Take back")).click()
    expect(page.get_by_text("Refills (1)")).to_be_visible()
    assert meds.cabinet.get(medicine).stock == 3.5


def test_the_history_can_be_searched_for_what_was_missed(open_page: OpenPage, meds: MedsAddon) -> None:
    medicine = add(meds)
    meds.log.write({"medicine": medicine, "slot": "2026-03-05T08:00", "state": "skipped", "note": "Was ill"})
    page = open_page("#/meds/history", **PHONE)
    expect(page.get_by_role("heading", name="Your pattern")).to_be_visible()
    page.get_by_role("group", name="What to show").get_by_role("button", name="Skipped").click()
    days = page.locator(".md-dose")
    expect(days).to_have_count(1)
    expect(days).to_contain_text("Was ill")
    page.get_by_role("group", name="What to show").get_by_role("button", name="Taken late").click()
    expect(page.get_by_text("Nothing of this so far.")).to_be_visible()


def test_a_dose_of_yesterday_that_was_only_taken_today(open_page: OpenPage, meds: MedsAddon) -> None:
    add(meds)
    page = open_page("#/meds/day/2026-03-08", **DESKTOP)
    page.get_by_role("button", name=re.compile("Something else")).first.click()
    page.get_by_role("button", name=re.compile("^Only taken today")).click()
    page.get_by_role("dialog").get_by_role("button", name="Use this time").click()
    expect(page.get_by_text("Taken late at Mar 9, 12:00 PM")).to_be_visible()


def test_the_history_can_be_taken_along(open_page: OpenPage, meds: MedsAddon) -> None:
    add(meds)
    page = open_page("#/meds/history", accept_downloads=True, **DESKTOP)
    expect(page.get_by_text("14 missed").first).to_be_visible()
    page.get_by_role("button", name="Save or print").click()
    page.get_by_role("button", name=re.compile("^Table")).click()
    with page.expect_download() as download:
        page.get_by_role("dialog").get_by_role("button", name=re.compile("device|Save|Download", re.I)).first.click()  # fmt: skip
    assert download.value.suggested_filename == "Medicines until 2026-03-09.csv"
    assert Path(download.value.path()).read_text(encoding="utf-8").count("Missed") == 14
    page.get_by_role("button", name="Save or print").click()
    page.get_by_role("button", name=re.compile("^Summary")).click()
    page.evaluate("window.print = () => { window.printed = true; }")
    page.get_by_role("button", name="Print").click()
    assert page.evaluate("window.printed")
    page.emulate_media(media="print", color_scheme="dark")
    assert page.get_by_role("button", name="Print").is_hidden() and page.locator(".rail").is_hidden()
    assert page.evaluate("getComputedStyle(document.querySelector('.md-sheet h3')).color") == "rgb(0, 0, 0)"


def test_everything_with_a_gamepad(open_page: OpenPage, meds: MedsAddon) -> None:
    add(meds)
    page = open_page("#/meds", **DESKTOP)
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(dose(page, "Ibuprofen")).to_be_visible()
    pad = Pad(page)
    pad.walk_to("Something else: Ibuprofen")
    pad.press("A")
    expect(page.get_by_role("dialog")).to_be_visible()
    pad.press("A")
    expect(page.get_by_role("dialog", name="When did you take it?")).to_be_visible()
    assert pad.focused() == "12:00 PM"
    pad.press("UP")
    assert pad.focused() == "6:00 AM"
    pad.press("RIGHT", "RIGHT", "RIGHT", "RIGHT", "A")
    pad.walk_to("Use this time")
    pad.press("A")
    expect(dose(page, "Ibuprofen")).to_contain_text("Taken late at 10:00 AM")
    pad.walk_to("Medicines")
    pad.press("A")
    pad.walk_to("Add a medicine")
    pad.press("A")
    expect(page.get_by_role("heading", name="New medicine")).to_be_visible()
    pad.press("B")
    expect(page.get_by_role("button", name="Add a medicine")).to_be_visible()


def test_the_search_finds_a_medicine(open_page: OpenPage, meds: MedsAddon) -> None:
    number = add(meds)
    page = open_page("", **DESKTOP)
    expect(page.locator("h1").first).to_be_visible()
    page.keyboard.press("/")
    page.keyboard.type("ibupro")
    page.get_by_role("dialog").get_by_text("Ibuprofen 400 mg").click()
    expect(page).to_have_url(re.compile(f"#/meds/medicine/{number}$"))


def test_amounts_and_units_speak_the_language_of_the_page(open_page: OpenPage, meds: MedsAddon) -> None:
    add(meds, "Uno")
    add(
        meds,
        "Dos",
        form="capsule",
        unit="IU",
        plan={"kind": "hours", "every": 6, "amount": 0.5, "at": "00:00", "from": "2026-03-01", "until": ""},
    )
    page = open_page("#/meds", locale="es-ES")
    expect(dose(page, "Uno", 1)).to_contain_text("2 pastillas")
    expect(page.locator("main")).to_contain_text("0,5 cápsulas")
    dose(page, "Uno").get_by_role("button", name="Tomada").click()
    page.evaluate("location.hash = '#/meds/history'")
    expect(page.locator("main")).to_contain_text("1 tomada")
    expect(page.locator("main")).not_to_contain_text("1 tomadas")
    page.evaluate("location.hash = '#/meds/edit/2'")
    expect(page.get_by_role("group", name="Unidad").get_by_role("button", name="UI")).to_have_attribute("aria-pressed", "true")  # fmt: skip


PASTE = """name => {
    const canvas = document.createElement('canvas');
    canvas.width = 600; canvas.height = 300;
    canvas.getContext('2d').fillRect(0, 0, 600, 300);
    canvas.toBlob(blob => {
        const data = new DataTransfer();
        data.items.add(new File([blob], name, { type: 'image/png' }));
        const event = new ClipboardEvent('paste', { bubbles: true, cancelable: true, clipboardData: data });
        document.querySelector('.md-page form input').dispatchEvent(event);
    });
}"""


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_the_photo_is_a_part_of_the_form(open_page: OpenPage, meds: MedsAddon, tmp_path: Path, size: dict[str, Any]) -> None:  # fmt: skip
    folder = meds.context.storage / "photos"
    Image.new("RGB", (800, 600), "teal").save(tmp_path / "box.png")
    page = open_page("#/meds/edit/new", expect="Failed to load resource", **size)
    page.get_by_label("Name", exact=True).fill("Vitamin C")
    page.evaluate(PASTE, "pasted.png")
    expect(page.get_by_text("pasted.png")).to_be_visible()
    wait_for(lambda: page.evaluate("document.querySelector('.thumb img')?.naturalWidth") == 600)
    assert page.evaluate(CHECK_DESIGN) == [], "form"

    # When only the photo fails, the medicine is not added twice.
    page.route("**/api/addons/meds/photo", lambda route: route.abort(), times=1)
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_role("alert").filter(has_text=re.compile(r"\w"))).to_be_visible()
    page.get_by_role("button", name="Save", exact=True).click()
    wait_for(lambda: [bool(one.photo) for one in meds.cabinet.all() if one.name == "Vitamin C"] == [True])
    (medicine,) = [one for one in meds.cabinet.all() if one.name == "Vitamin C"]

    meds.cabinet._database.write("UPDATE meds_plans SET since = '2026-03-02T00:00'")

    # The list and the day show it, and one press makes it large.
    for place in ("medicines", "today"):
        page.evaluate(f"location.hash = '#/meds/{place}'")
        page.get_by_role("button", name="Show the photo of Vitamin C").first.click()
        large = page.locator(".viewer img").first
        expect(large).to_be_visible()
        wait_for(lambda large=large: large.evaluate("image => image.naturalWidth") == 600)  # type: ignore[misc]
        page.keyboard.press("Escape")
        expect(page.locator(".viewer")).to_have_count(0)
        assert page.evaluate(CHECK_DESIGN) == [], place

    # Another one replaces it, and nothing is left of the old one.
    page.evaluate(f"location.hash = '#/meds/edit/{medicine.id}'")
    expect(page.get_by_text("This is its photo.")).to_be_visible()
    with page.expect_file_chooser() as chooser:
        page.get_by_role("button", name="From this device").click()
    chooser.value.set_files(tmp_path / "box.png")
    expect(page.get_by_text("box.png")).to_be_visible()
    page.get_by_role("button", name="Save", exact=True).click()
    wait_for(lambda: meds.cabinet.get(medicine.id).photo not in ("", medicine.photo))
    assert [file.stem for file in folder.iterdir()] == [meds.cabinet.get(medicine.id).photo]
    page.wait_for_url(lambda address: "/edit/" not in address)  # The form closes by itself.

    page.evaluate("location.hash = '#/meds/medicines'")
    expect(page.locator(".md-list")).to_be_visible()
    page.evaluate(f"location.hash = '#/meds/edit/{medicine.id}'")
    page.get_by_role("button", name="Remove the photo").click()
    page.get_by_role("button", name="Save", exact=True).click()
    wait_for(lambda: list(folder.iterdir()) == [])
    assert meds.cabinet.get(medicine.id).photo == ""
