# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Several people with one Veil, in a real browser."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.helpers import PASSWORD, Browser
from tests.household import Person, invite, open_folders
from tests.looks import SCREENS
from veil.app import Application

expect = playwright.expect
DESKTOP = {"viewport": {"width": 1280, "height": 800}}
PHONE = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}


@pytest.fixture
def anna(filled: Application, browser: Browser) -> Person:
    return invite(filled, browser, "Anna")


def become(page: Any, browser: Browser) -> None:
    """Let the same browser belong to another session."""
    name, _, value = browser.cookie.partition("=")
    page.context.add_cookies([{"name": name, "value": value, "url": f"http://127.0.0.1:{browser.port}"}])


def test_a_browser_never_shows_kept_pictures_of_somebody_else(
    open_page: OpenPage, browser: Browser, anna: Person
) -> None:
    """Pictures stay in the browser for a year. Another person who uses the same address has to ask again."""
    page = open_page("#/gallery", attacks=True)
    address = page.locator(".addon-gallery img[src*='/tile/']").first.get_attribute("src")
    ask = "url => fetch(url).then(async reply => [reply.status, (await reply.blob()).size])"
    status, size = page.evaluate(ask, address)
    assert status == 200 and size > 0
    # Veil itself would notice the other person and load its page again, so the questions come from a page without it.
    page.route("**/empty", lambda route: route.fulfill(content_type="text/html", body="<title>Empty</title>"))
    page.goto(f"{base(page)}/empty")
    page.unroute("**/empty")  # As long as something is answered here, the browser keeps nothing.
    assert page.evaluate(ask, address) == [200, size]
    become(page, anna.browser)
    assert page.evaluate(ask, address)[0] == 404
    become(page, browser)
    assert page.evaluate(ask, address) == [200, size]


def check(page: Any) -> None:
    assert page.evaluate(CHECK_DESIGN) == []


def base(page: Any) -> str:
    return str(page.evaluate("() => location.origin"))


def login(page: Any, name: str, password: str) -> None:
    page.get_by_role("button", name=name, exact=True).click()
    page.get_by_label("Password").fill(password)
    page.get_by_role("button", name="Log in").click()
    page.get_by_role("button", name=f"You are {name}").wait_for()


def leave(page: Any, name: str) -> None:
    page.get_by_role("button", name=f"You are {name}").click()
    page.get_by_role("button", name="Switch person", exact=True).click()
    page.get_by_role("heading", name="Who is using Veil?").wait_for()


def login_here(page: Any, person: Person) -> None:
    """Log in at an address that leads somewhere."""
    page.get_by_role("button", name="Anna", exact=True).click()
    page.get_by_label("Password").fill(person.password)
    page.get_by_role("button", name="Log in").click()


def test_one_person_never_sees_anything_about_people(open_page: OpenPage) -> None:
    page = open_page(login=False, expect="401")
    page.get_by_role("heading", name="Log in to Veil").wait_for()
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Log in").click()
    page.get_by_role("heading", name="What would you like to do?").wait_for()
    assert page.locator(".person").count() == 0


def test_the_owner_adds_somebody_who_then_logs_in(open_page: OpenPage, filled: Application) -> None:
    page = open_page("#/settings/users")
    page.get_by_role("button", name="Add a person").click()
    page.get_by_role("dialog").get_by_role("textbox", name="Name").fill("Anna")
    page.get_by_role("dialog").get_by_role("button", name="Pink").click()
    check(page)
    page.get_by_role("button", name="Add", exact=True).click()
    page.get_by_role("heading", name="A code for Anna").wait_for()
    code = page.locator(".code").text_content()
    page.keyboard.press("Escape")
    page.get_by_text("Has not chosen a password yet").wait_for()

    other = open_page(login=False, expect="401")
    other.get_by_role("heading", name="Who is using Veil?").wait_for()
    assert other.locator(".person-card").all_text_contents() == ["OOwner", "AAnna"]
    other.get_by_role("button", name="Anna").click()
    other.get_by_label("Code").fill(code)
    other.get_by_label("Password", exact=True).fill("only Anna knows")
    other.get_by_label("Repeat the password").fill("only Anna knows")
    other.get_by_role("button", name="Save password").click()
    other.get_by_role("button", name="You are Anna").wait_for()
    page.get_by_text("Logged in on 1 device · No folders").wait_for()
    (anna,) = [profile for profile in filled.household.people.all() if not profile.is_owner]
    assert (anna.name, anna.colour) == ("Anna", "pink")


def test_a_link_leads_to_the_own_password(open_page: OpenPage, filled: Application) -> None:
    profile, code = filled.household.create("Ben", "green")
    page = open_page(f"#join={profile.id}.{code}", login=False, expect="401")
    page.get_by_role("heading", name="Hello, Ben").wait_for()
    assert "join" not in page.evaluate("() => location.href"), "the code stays in no history"
    assert page.get_by_label("Code").count() == 0
    page.get_by_label("Password", exact=True).fill("only Ben knows")
    page.get_by_label("Repeat the password").fill("only Ben knows")
    page.get_by_role("button", name="Save password").click()
    page.get_by_role("heading", name="Welcome, Ben").wait_for()
    page.get_by_role("button", name="Start using Veil").click()
    page.get_by_role("button", name="You are Ben").wait_for()


def test_two_people_share_a_browser_and_nothing_in_it(open_page: OpenPage, anna: Person) -> None:
    page = open_page("#/settings/appearance", login=False, expect="401")
    login_at_settings = page.get_by_role("button", name="Owner", exact=True)
    login_at_settings.click()
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Log in").click()
    page.get_by_role("button", name="Dark", exact=True).click()
    assert page.evaluate("() => document.documentElement.dataset.theme") == "dark"
    page.goto(f"{base(page)}/#/")
    page.evaluate("() => sessionStorage.setItem('veil.unfinished', 'work of the owner')")
    leave(page, "Owner")
    login(page, "Anna", anna.password)
    assert page.evaluate("() => document.documentElement.dataset.theme") == "light"
    assert page.evaluate("() => sessionStorage.length") == 0
    page.goto(f"{base(page)}/#/settings/appearance")
    page.get_by_role("button", name="Light", exact=True).click()
    mine = f"veil.of.{anna.id}."
    keys = page.evaluate("() => Object.keys(localStorage)")
    assert set(keys) - {"veil.prefs", "veil.who", "veil.last"} == {
        key for key in keys if key.startswith(mine)
    }
    page.goto(f"{base(page)}/#/")
    leave(page, "Anna")
    login(page, "Owner", PASSWORD)
    assert page.evaluate("() => document.documentElement.dataset.theme") == "dark"


def test_a_page_ends_when_somebody_else_logs_in_next_to_it(open_page: OpenPage, browser: Browser, anna: Person) -> None:  # fmt: skip
    """Work that one person began is never sent in the name of another one."""
    page = open_page("#/settings/users", expect="403")
    page.get_by_role("button", name="Add a person").click()
    page.get_by_role("dialog").get_by_role("textbox", name="Name").fill("Mallory")
    become(page, anna.browser)
    page.get_by_role("button", name="Add", exact=True).click()
    page.get_by_role("heading", name="Page not found").or_(page.get_by_role("heading", name="General", exact=True).first).or_(page.locator(".settings")).first.wait_for()  # fmt: skip
    page.wait_for_function("() => localStorage.getItem('veil.who')")
    page.get_by_role("link", name="General", exact=True).wait_for()
    assert page.get_by_role("link", name="Services & Cloud", exact=True).count() == 0
    assert len(anna.app.household.people.all()) == 2


def test_members_only_see_settings_that_are_theirs(open_page: OpenPage, anna: Person) -> None:
    page = open_page("#/settings", login=False, expect="401")
    login_here(page, anna)
    page.locator(".settings-rail").wait_for()
    names = page.locator(".rail-part .name").all_text_contents()
    assert names == ["General", "Appearance", "Home & Navigation", "Notifications", "Gamepad & Input", "Addons", "Folders", "Backup & Restore", "Statistics", "Users", "Phone & Remote Access", "Privacy & Security", "Credits & About"]  # fmt: skip
    for name in names:
        page.get_by_role("link", name=name, exact=True).click()
        page.locator(".settings-place .card").first.wait_for()
        page.wait_for_timeout(300)
        check(page)
        shown = page.locator(".settings-place").text_content()
        for secret in ("Quit Veil", "Check for updates", "Own certificate", "Automatic backups", "Allow third-party addons",
                       "Allow devices on my Wi-Fi", "Messages of the computer", "who uses this Veil. If it", "Add a person", "Shared Drop"):  # fmt: skip
            assert secret not in shown, f"{secret} in {name}"
        assert page.locator(".toast.problem").count() == 0
    for address in ("services", "advanced", "studio"):
        page.goto(f"{base(page)}/#/settings/{address}")
        page.get_by_role("heading", name="Language and region").wait_for()


def test_the_owner_opens_folders_and_switches_somebody_off(open_page: OpenPage, anna: Person) -> None:
    page = open_page("#/settings/users")
    manage = page.get_by_role("button", name="Manage Anna")
    manage.click()
    page.get_by_role("button", name="Folders", exact=True).click()
    page.get_by_role("button", name="Only look").click()
    check(page)
    page.get_by_role("dialog").get_by_role("button", name="Save", exact=True).click()
    page.get_by_text("Logged in on 1 device · 1 folder").wait_for()
    assert [grant.change for grant in anna.app.household.people.grants(anna.id)] == [False]
    manage.click()
    page.get_by_role("button", name="Switch off").click()
    page.get_by_role("button", name="Switch off", exact=True).last.click()
    page.get_by_text("Switched off · cannot log in").wait_for()
    assert anna.browser.get("/api/addons").status == 401
    manage.click()
    page.get_by_role("button", name="Switch on again").click()
    page.get_by_text("Not logged in · 1 folder").wait_for()
    manage.click()
    page.get_by_role("button", name="Delete").click()
    page.get_by_role("button", name="Delete permanently").click()
    manage.wait_for(state="detached")
    assert len(anna.app.household.people.all()) == 1


@pytest.mark.parametrize("size", [100, 150])
def test_everything_fits_on_a_small_phone(open_page: OpenPage, anna: Person, size: int) -> None:
    """Also with the largest text."""
    phone = {"viewport": {"width": 320, "height": 640}, "has_touch": True}
    page = open_page("#/", login=False, expect="401", **phone)
    page.evaluate(f"() => localStorage.setItem('veil.prefs', JSON.stringify({{ textSize: {size} }}))")
    page.reload()
    page.get_by_role("heading", name="Who is using Veil?").wait_for()
    check(page)
    page.get_by_role("button", name="Anna", exact=True).click()
    check(page)
    page.get_by_role("button", name="Forgot your password?").click()
    page.get_by_text("Ask the owner of this Veil").wait_for()
    check(page)
    page.get_by_role("button", name="Back").click()
    page.get_by_role("button", name="Someone else").click()
    login(page, "Owner", PASSWORD)
    check(page)
    page.get_by_role("button", name="You are Owner").click()
    check(page)
    page.get_by_role("link", name="People who use this Veil").click()
    page.get_by_role("button", name="Manage Anna").wait_for()
    check(page)
    page.get_by_role("button", name="Manage Anna").click()
    check(page)
    page.get_by_role("button", name="Folders").click()
    page.get_by_text("Look and change", exact=True).wait_for()
    check(page)
    page.get_by_role("button", name="Cancel").click()
    page.get_by_role("button", name="Manage Anna").click()
    page.get_by_role("button", name="New password").click()
    page.get_by_role("button", name="Make a code").click()
    page.get_by_role("heading", name="A code for Anna").wait_for()
    check(page)


def test_a_gamepad_is_enough_to_log_in(open_page: OpenPage, anna: Person) -> None:
    page = open_page(login=False, expect="401")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    page.get_by_role("heading", name="Who is using Veil?").wait_for()
    pad = Pad(page)
    pad.press("DOWN")
    pad.walk_to("Anna")
    pad.press("A")
    page.get_by_role("heading", name="Hello, Anna").wait_for()
    pad.press("A")
    pad.type(anna.password)
    pad.press("START")
    page.get_by_role("button", name="You are Anna").wait_for()


def test_somebody_who_may_only_look_gets_no_buttons_for_more(
    open_page: OpenPage, browser: Browser, anna: Person, tmp_path: Path
) -> None:
    media = tmp_path / "media"
    page = open_page("#/gallery", login=False, expect="401")
    login_here(page, anna)
    page.get_by_text("No folder is open to you yet").wait_for()
    assert page.get_by_role("button", name="Choose folder").count() == 0
    open_folders(browser, anna, {media: False})
    page.reload()
    page.locator(".addon-gallery img[src*='/tile/']").first.click()
    page.get_by_role("button", name="Details").click()
    page.get_by_text("In this folder, you can only look").wait_for()
    check(page)
    for name in ("Rename", "Move", "Copy", "Delete"):
        assert page.get_by_role("button", name=name, exact=True).count() == 0, name
    open_folders(browser, anna, {media: True})
    page.reload()
    page.locator(".addon-gallery img[src*='/tile/']").first.click()
    page.get_by_role("button", name="Details").click()
    page.get_by_role("button", name="Rename", exact=True).wait_for()
    assert page.get_by_role("button", name="Delete", exact=True).count() == 1


def test_every_page_works_for_a_member(open_page: OpenPage, anna: Person) -> None:
    """Pages must not ask for what only the owner gets. ``open_page`` fails for every refused request."""
    page = open_page("#/", login=False, expect="401")
    login_here(page, anna)
    page.locator(".addon-card").first.wait_for()
    for screen in (item for item in SCREENS if "PROJECT" not in item):
        if screen in {"x-hello", "nowhere"} or re.search(r"/\d+$", screen):
            continue  # They need something that Anna does not have.
        page.evaluate("place => { location.hash = `#/${place}`; }", screen)
        page.wait_for_timeout(150)
        page.wait_for_function("() => !document.querySelector('main .spinner')", timeout=30_000)
        assert page.evaluate(CHECK_DESIGN) == [], screen
        assert page.get_by_text("Something went wrong").count() == 0, screen
        assert page.get_by_role("button", name=re.compile("Choose (a |another )?folder")).count() == 0, screen


def test_a_gamepad_is_enough_to_add_somebody(open_page: OpenPage, filled: Application) -> None:
    page = open_page("#/settings/users")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    page.get_by_role("button", name="Add a person").wait_for()
    pad = Pad(page)
    pad.press("DOWN")
    pad.press("RIGHT", "RIGHT", "RIGHT")  # Over the list of the settings into the page.
    pad.walk_to("Add a person")
    pad.press("A")
    page.get_by_role("dialog").get_by_role("textbox", name="Name").wait_for()
    pad.press("A")
    pad.type("ben")
    pad.press("START")
    page.get_by_text("The code works once").wait_for()
    check(page)
    assert [profile.name.lower() for profile in filled.household.people.all()] == ["owner", "ben"]


@pytest.mark.parametrize("device", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_somebody_shows_a_name_and_a_picture(
    open_page: OpenPage, anna: Person, tmp_path: Path, device: dict[str, Any]
) -> None:
    page = open_page("#/settings/users", login=False, expect="40", **device)
    login_here(page, anna)
    name = page.get_by_role("textbox", name="Name")
    name.fill("Owner")
    page.get_by_role("button", name="Save").click()
    page.get_by_text("Someone has this name already").wait_for()
    name.fill("Anna Maria Fell")
    page.get_by_role("button", name="Save").click()
    expect(page.locator(".portrait-row .avatar")).to_have_text("AF")

    file = tmp_path / "me.png"
    Image.linear_gradient("L").resize((400, 200)).save(file)
    page.get_by_role("button", name="Choose a picture").click()
    with page.expect_file_chooser() as chooser:
        page.get_by_role("button", name="From this device").click()
    chooser.value.set_files(file)
    page.get_by_role("heading", name="Your picture").wait_for()
    check(page)
    size = page.get_by_role("slider", name="Size")
    size.focus()
    page.keyboard.press("ArrowRight")
    assert int(size.input_value()) > 100
    box = page.locator("canvas.portrait").bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] / 2 + 30, box["y"] + box["height"] / 2, steps=3)
    page.mouse.up()
    assert int(page.get_by_role("slider", name="Left and right").input_value()) < 50, "the picture follows the finger"  # fmt: skip
    page.get_by_role("button", name="Use picture").click()
    page.locator(".portrait-row .avatar img").wait_for()
    assert page.evaluate("() => document.querySelector('.portrait-row img').decode().then(() => true)")
    check(page)

    page.get_by_role("switch", name="Greet me by name").click()
    page.goto(f"{base(page)}/#/")
    page.get_by_role("heading", name=re.compile("Good .*, Anna Maria Fell")).wait_for()
    page.locator(".pill.person img").wait_for()
    check(page)
