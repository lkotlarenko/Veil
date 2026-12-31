# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Updates and removal in a real browser. Nothing is really replaced or removed here."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.helpers import FakeWeb
from tests.signing import Signer
from tests.test_updates import NEW, GitHub
from veil import __version__
from veil.app import Application
from veil.core import updates as module
from veil.core.job import JobHandler
from veil.core.versions import State, Versions

expect = playwright.expect
PHONE: dict[str, object] = {"viewport": {"width": 360, "height": 740}, "has_touch": True, "is_mobile": True}


@pytest.fixture
def github(web: FakeWeb) -> GitHub:
    return GitHub(web, Signer())


@pytest.fixture
def installed(
    filled: Application, github: GitHub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Versions:
    """Make the example Veil believe that it came from an installer."""
    versions = Versions(filled.folders.data / "app", tmp_path / "installed")
    versions.save(State(current="0.16.0"))
    monkeypatch.setattr(module, "PAUSE", 0.0)
    monkeypatch.setattr(filled.updates, "_versions", versions)
    monkeypatch.setattr(filled.updates, "_keys", github.signer.keys)
    monkeypatch.setattr(filled.updates, "_computer", "linux-x64")
    return versions


@pytest.mark.parametrize("options", [{}, PHONE], ids=["computer", "phone"])
def test_an_update_takes_one_click(
    open_page: OpenPage, filled: Application, installed: Versions, github: GitHub, options: dict[str, object]
) -> None:
    github.release()
    page = open_page("#/settings/updates", **options)
    section = page.locator("section", has=page.get_by_role("heading", name="Updates"))
    expect(section).to_be_focused()
    section.get_by_role("button", name="Check for updates").click()
    expect(section).to_contain_text(f"Veil {NEW} is available")
    assert page.evaluate(CHECK_DESIGN) == []
    section.get_by_role("button", name="Update now").click()
    expect(page.get_by_role("heading", name="Veil is restarting")).to_be_visible()
    assert installed.load().pending == NEW
    assert filled.restarting


@pytest.mark.parametrize("options", [{}, PHONE], ids=["computer", "phone"])
def test_the_homepage_tells_the_owner_what_a_new_version_brings(
    open_page: OpenPage, filled: Application, installed: Versions, github: GitHub, options: dict[str, object]
) -> None:
    github.release(notes={"en": ["Everything is <b>blue</b> now."], "es": ["Todo es azul."]})
    page = open_page(**options)
    pill = page.get_by_role("button", name=f"Veil {NEW} is here")
    expect(page.locator(".addon-card").first).to_be_visible()
    expect(pill).to_have_count(0)
    filled.updates.look()  # Like once a day. The page hears of it.
    expect(pill).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    if not options:
        expect(page.locator(".rail [data-sign=settings]")).to_have_text("New")
    pill.click()
    dialog = page.get_by_role("dialog", name="Update available")
    expect(dialog.get_by_role("listitem")).to_have_text("Everything is <b>blue</b> now.")
    expect(dialog.get_by_role("button", name="Update now")).to_be_focused()
    assert page.evaluate(CHECK_DESIGN) == []


def test_an_update_never_stops_what_is_still_running(
    open_page: OpenPage, filled: Application, installed: Versions, github: GitHub
) -> None:
    github.release()
    go_on = threading.Event()
    filled.jobs.register("test", {"long": JobHandler(run=lambda job, _: {"done": go_on.wait(30)})})
    page = open_page("#/settings/updates")
    page.get_by_role("button", name="Check for updates").click()
    filled.jobs.submit("test", "long", {}, title="A long film")
    try:
        page.get_by_role("button", name="Update now").click()
        expect(page.get_by_text("still working on something")).to_be_visible()
        expect(page.get_by_role("button", name="Restart now")).to_be_visible()
        assert not filled.restarting
    finally:
        go_on.set()


def test_after_an_update_the_homepage_shows_what_is_new(open_page: OpenPage, installed: Versions) -> None:
    installed.save(State(current=__version__, notice={"kind": "updated", "version": __version__}))
    page = open_page()
    page.get_by_role("button", name="What is new").click()
    dialog = page.get_by_role("dialog", name=f"New in Veil {__version__}")
    assert dialog.get_by_role("listitem").count() >= 3
    assert page.evaluate(CHECK_DESIGN) == []


def test_a_download_that_is_not_genuine_is_explained(
    open_page: OpenPage, installed: Versions, github: GitHub
) -> None:
    github.release(served=b"something else")
    page = open_page("#/settings/updates")
    page.get_by_role("button", name="Check for updates").click()
    page.get_by_role("button", name="Update now").click()
    expect(page.get_by_role("heading", name="That did not work")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    assert installed.load().pending == ""


def test_the_homepage_says_when_an_update_did_not_work(open_page: OpenPage, installed: Versions) -> None:
    installed.save(State(current="0.16.0", notice={"kind": "failed", "version": NEW, "reason": "late"}))
    page = open_page()
    notice = page.get_by_role("region", name="Update of Veil")
    expect(notice).to_contain_text(f"Veil {NEW} did not start on this computer")
    assert page.evaluate(CHECK_DESIGN) == []
    notice.get_by_role("button", name="OK").click()
    expect(notice).to_have_count(0)
    assert installed.load().notice == {}


def test_removing_veil_asks_about_the_data_first(
    open_page: OpenPage, filled: Application, installed: Versions
) -> None:
    page = open_page("#/settings/uninstall")
    dialog = page.get_by_role("dialog", name="Uninstall Veil")
    expect(dialog.get_by_role("button", name="Cancel")).to_be_focused()
    expect(dialog).to_contain_text("never touched")
    assert page.evaluate(CHECK_DESIGN) == []
    dialog.get_by_role("button", name="Cancel").click()
    before = filled.removing
    page.get_by_role("button", name="Uninstall Veil").click()
    dialog.get_by_role("button", name="Remove Veil, keep my data").click()
    sure = page.get_by_role("dialog", name="Remove Veil?")
    expect(sure.get_by_role("button", name="Cancel")).to_be_focused()
    sure.get_by_role("button", name="Cancel").click()
    assert filled.removing == ""
    dialog.get_by_role("button", name="Remove Veil, keep my data").click()
    sure.get_by_role("button", name="Yes, remove Veil").click()
    expect(page.get_by_role("heading", name="Veil is being removed")).to_be_visible()
    assert (before, filled.removing) == ("", "program")


def test_a_backup_can_be_saved_right_before_everything_goes(
    open_page: OpenPage, filled: Application, installed: Versions
) -> None:
    page = open_page("#/settings/uninstall")
    dialog = page.get_by_role("dialog", name="Uninstall Veil")
    dialog.get_by_role("button", name="Remove everything").click()
    sure = page.get_by_role("dialog", name="Remove Veil and everything in it?")
    expect(sure).to_contain_text("You have not made a backup yet")
    sure.get_by_role("button", name="Cancel").click()
    dialog.get_by_role("button", name="Make a backup first").click()
    dialog.get_by_role("group", name="Kind of backup").get_by_role("button", name="Not encrypted").click()
    assert page.evaluate(CHECK_DESIGN) == []
    dialog.get_by_role("button", name="Make a backup", exact=True).click()
    with page.expect_download() as download:
        dialog.get_by_role("button", name="Save the backup").click()
    assert Path(download.value.path()).stat().st_size > 1000
    dialog.get_by_role("button", name="Back", exact=True).click()
    expect(dialog).to_contain_text("You have saved a backup.")
    dialog.get_by_role("button", name="Remove everything").click()
    expect(sure).to_contain_text("Only your backup can bring them back")
    assert page.evaluate(CHECK_DESIGN) == []
    assert filled.removing == ""
    sure.get_by_role("button", name="Yes, remove everything").click()
    expect(page.get_by_role("heading", name="Veil is being removed")).to_be_visible()
    assert filled.removing == "everything"


def test_a_copy_without_an_installer_offers_no_removal(open_page: OpenPage, filled: Application) -> None:
    page = open_page("#/settings/uninstall")
    expect(page.get_by_role("dialog")).to_contain_text("delete its folder")
    page.keyboard.press("Escape")
    expect(page.get_by_role("heading", name="Uninstall Veil")).to_be_visible()
    expect(page.get_by_role("button", name="Uninstall Veil")).to_have_count(0)


def test_ytdlp_can_be_renewed_and_put_back(
    open_page: OpenPage, filled: Application, installed: Versions, github: GitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    monkeypatch.setattr(filled.binaries._signed["yt-dlp"], "_keys", github.signer.keys)
    github.ytdlp("2099.01.02", 3, b"first")
    filled.binaries.look("yt-dlp")
    page = open_page("#/settings/advanced")
    row = page.locator("li", has=page.locator("strong", has_text="yt-dlp"))
    row.get_by_role("button", name="Set up").click()
    expect(row).to_contain_text("yt-dlp 2099.01.02")
    row.get_by_role("button", name="Check for a newer version").click()
    expect(page.get_by_text("yt-dlp is up to date.")).to_be_visible()
    github.ytdlp("2099.02.03", 4, b"second")
    row.get_by_role("button", name="Check for a newer version").click()
    expect(row).to_contain_text("Version 2099.02.03 is ready")
    row.get_by_role("button", name="Update").click()
    row.get_by_role("button", name="Go back to 2099.01.02").click()
    expect(row).to_contain_text("yt-dlp 2099.01.02")
    assert page.evaluate(CHECK_DESIGN) == []


def test_an_update_works_with_a_gamepad_alone(
    open_page: OpenPage, installed: Versions, github: GitHub
) -> None:
    github.release()
    page = open_page()
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.locator(".addon-card").first).to_be_visible()
    pad = Pad(page)
    pad.press("START")
    expect(page.get_by_role("heading", name="Settings")).to_be_visible()
    pad.walk_to("Check for updates")
    pad.press("A")
    expect(page.get_by_text(f"Veil {NEW} is available")).to_be_visible()
    pad.go_to("Update now")
    pad.press("A")
    expect(page.get_by_role("heading", name="Veil is restarting")).to_be_visible()


def test_removing_veil_says_that_it_is_about_everybody(open_page: OpenPage, filled: Application, installed: Versions) -> None:  # fmt: skip
    page = open_page("#/settings/uninstall")
    dialog = page.get_by_role("dialog", name="Uninstall Veil")
    dialog.get_by_role("button", name="Remove everything").wait_for()
    assert dialog.get_by_text("everyone who uses this Veil").count() == 0
    filled.household.create("Anna", "blue")
    page.reload()
    dialog.get_by_text("everyone who uses this Veil").wait_for()
    assert page.evaluate(CHECK_DESIGN) == []
