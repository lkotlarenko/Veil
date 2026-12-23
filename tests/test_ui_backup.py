# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The page for backups in a real browser: making one, a plan for automatic ones, and restoring."""

from __future__ import annotations

from collections.abc import Iterator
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
from tests.helpers import wait_for
from tests.storage_servers import S3, Storage
from tests.test_backup import PHRASE, quick_keys
from tests.test_ui_drop import DESKTOP, PHONE, SMALL_PHONE
from veil.app import Application
from veil.core.backup.swap import ASIDE, READY

__all__ = ["quick_keys"]
expect = playwright.expect
FAULTS = "Failed to load resource"
SIZES = pytest.mark.parametrize("size", [DESKTOP, PHONE, SMALL_PHONE], ids=["desktop", "phone", "small"])


@pytest.fixture
def storage(filled: Application) -> Iterator[Storage]:
    server = Storage()
    filled.services._client = server.client()
    yield server
    server.close()


def card(page: Any, name: str) -> Any:
    return page.locator("section.card").filter(has=page.get_by_role("heading", name=name, exact=True))


def save_backup(page: Any, target: Path, phrase: str = PHRASE) -> Path:
    making = card(page, "Make a backup")
    if phrase:
        making.get_by_label("Passphrase", exact=True).fill(phrase)
        making.get_by_label("Repeat the passphrase").fill(phrase)
    else:
        making.get_by_role("button", name="Not encrypted").click()
    making.get_by_role("button", name="Make a backup").click()
    expect(making.get_by_text("The backup is ready.")).to_be_visible()
    with page.expect_download() as download:
        making.get_by_role("button", name="Save the backup").click()
    assert download.value.suggested_filename.endswith(".veilbackup")
    download.value.save_as(target)
    return target


@SIZES
def test_a_backup_is_made_and_restored(
    open_page: OpenPage,
    filled: Application,
    tmp_path: Path,
    size: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = open_page("#/settings/backup", expect=FAULTS, **size)
    making = card(page, "Make a backup")
    expect(
        making.get_by_text("Never part of a backup: the pictures and videos in your folders")
    ).to_be_visible()
    expect(making.get_by_role("switch", name="Cards: pictures and sounds of cards")).to_be_checked()
    expect(making.get_by_role("switch", name="Folio: books and downloaded chapters")).not_to_be_checked()
    assert page.evaluate(CHECK_DESIGN) == [], "the page"
    making.get_by_label("Passphrase", exact=True).fill(PHRASE)
    making.get_by_label("Repeat the passphrase").fill("something else")
    making.get_by_role("button", name="Make a backup").click()
    expect(page.get_by_text("The two passphrases are not the same.")).to_be_visible()
    path = save_backup(page, tmp_path / "mine.veilbackup")
    assert path.read_bytes().startswith(b"veil-sealed-1\n")

    page.get_by_label("Backup file").set_input_files(path)
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_text("mine.veilbackup")).to_be_visible()
    expect(dialog.get_by_label("Passphrase of this backup")).to_be_focused()
    dialog.get_by_label("Passphrase of this backup").fill("not this one")
    page.keyboard.press("Enter")
    expect(dialog.locator("p.problem")).to_have_text("The passphrase does not fit, or the file is damaged.")
    assert page.evaluate(CHECK_DESIGN) == [], "a wrong passphrase"
    dialog.get_by_label("Passphrase of this backup").fill(PHRASE)
    dialog.get_by_role("button", name="Check the backup").click()
    expect(dialog).to_be_hidden()
    ready = card(page, "This backup is ready to be restored")
    expect(ready.get_by_role("button", name="Restore and restart")).to_be_focused()
    assert page.evaluate(CHECK_DESIGN) == [], "ready"
    assert filled.swap.state == READY and not filled.restarting
    with monkeypatch.context() as patch:
        patch.setattr(filled.server, "stop", lambda: None)
        ready.get_by_role("button", name="Restore and restart").click()
        expect(page.get_by_role("heading", name="Veil is restarting")).to_be_visible()
    assert filled.restarting and filled.swap.state == ASIDE


def test_a_backup_without_encryption_says_what_is_missing(
    open_page: OpenPage, filled: Application, tmp_path: Path
) -> None:
    page = open_page("#/settings/backup", expect=FAULTS, **PHONE)
    making = card(page, "Make a backup")
    making.get_by_role("button", name="Not encrypted").click()
    expect(making.get_by_label("Passphrase", exact=True)).to_be_hidden()
    expect(making.get_by_text("Without any password or key.")).to_be_visible()
    path = save_backup(page, tmp_path / "open.veilbackup", "")
    page.get_by_label("Backup file").set_input_files(path)
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_label("Passphrase of this backup")).to_have_count(0)
    dialog.get_by_role("button", name="Check the backup").click()
    ready = card(page, "This backup is ready to be restored")
    expect(ready.get_by_text("It has no passwords and keys")).to_be_visible()
    ready.get_by_role("button", name="Cancel").click()
    expect(ready).to_have_count(0)
    assert not filled.swap.folder.exists()


@SIZES
def test_automatic_backups_with_a_service(
    open_page: OpenPage, filled: Application, storage: Storage, size: dict[str, Any]
) -> None:
    page = open_page("#/settings/backup", expect=FAULTS, **size)
    plan = card(page, "Automatic backups")
    expect(plan.get_by_role("link", name="Connect a service")).to_be_visible()
    filled.services.save("s3", "Box in the hall", S3)
    filled.events.publish("services", {})
    expect(plan.get_by_role("button", name="Every week")).to_be_visible()
    expect(plan.get_by_label("Preferred time")).to_be_hidden()
    plan.get_by_role("button", name="Every week").click()
    assert page.evaluate(CHECK_DESIGN) == [], "a plan"
    plan.get_by_role("button", name="Save: Automatic backups").click()
    expect(page.get_by_text("Choose a passphrase for the backups.")).to_be_visible()
    plan.get_by_label("Passphrase", exact=True).fill(PHRASE)
    plan.get_by_label("Repeat the passphrase").fill(PHRASE)
    plan.get_by_role("button", name="10", exact=True).click()
    plan.get_by_role("button", name="Save: Automatic backups").click()
    expect(plan.get_by_text("none yet")).to_be_visible()
    assert filled.backups.settings.get("keep") == 10 and filled.backups.alarm.waits
    expect(plan.get_by_label("Passphrase", exact=True)).to_have_value("")
    plan.get_by_role("button", name="Back up to the cloud now").click()
    wait_for(lambda: filled.backups._state()["last"] > 0)

    restore = card(page, "Restore")
    restore.get_by_role("button", name="Look at Box in the hall").click()
    expect(restore.get_by_role("heading", name="Backups at Box in the hall")).to_be_focused()
    expect(restore.get_by_text("Encrypted")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == [], "the list"
    with page.expect_download() as download:
        restore.get_by_role("link", name="Download").click()
    assert download.value.suggested_filename.startswith("veil-")
    restore.get_by_role("button", name="Restore").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Passphrase of this backup").fill(PHRASE)
    dialog.get_by_role("button", name="Check the backup").click()
    expect(card(page, "This backup is ready to be restored")).to_be_visible()


def test_a_failed_backup_is_explained(open_page: OpenPage, filled: Application, storage: Storage) -> None:
    service = filled.services.save("s3", "Box in the hall", S3)
    filled.backups.save_plan({"often": "daily", "at": "", "service": service, "files": [], "encrypted": False, "passphrase": "", "keep": 3})  # fmt: skip
    filled.backups._failed("The service does not answer.")
    page = open_page("#/settings/backup", expect=FAULTS, **PHONE)
    expect(
        page.get_by_text(
            "The last try did not work. The service does not answer. Veil tries again by itself."
        )
    ).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []


def test_the_page_with_a_gamepad(open_page: OpenPage, filled: Application, storage: Storage) -> None:
    filled.services.save("s3", "Box in the hall", S3)
    page = open_page("#/settings/backup", expect=FAULTS, **DESKTOP)
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(card(page, "Automatic backups").get_by_role("button", name="Every day")).to_be_visible()
    pad = Pad(page)
    pad.walk_to("Not encrypted")
    pad.press("A")
    pad.walk_to("Make a backup")
    pad.press("A")
    expect(page.get_by_text("The backup is ready.")).to_be_visible()
    pad.walk_to("Every day")
    pad.press("A")
    expect(page.get_by_label("Preferred time")).to_be_visible()


@pytest.mark.parametrize(("state", "title"), [("done", "The backup was restored"), ("failed", "The backup was not restored"), ("undone", "Everything is as it was before")])  # fmt: skip
def test_what_happened_after_a_restore(
    open_page: OpenPage, filled: Application, state: str, title: str
) -> None:
    filled.swap.begin()
    about = {"created": 1_790_000_000.0, "version": "1.1.0", "encrypted": False}
    filled.swap.ready([], about)
    filled.swap._write(filled.swap.read(), state)
    page = open_page("#/settings/backup", expect=FAULTS, **SMALL_PHONE)
    shown = card(page, title)
    expect(shown).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    if state == "done":
        shown.get_by_role("button", name="Delete the data from before").click()
        page.get_by_role("dialog").get_by_role("button", name="Delete", exact=True).click()
    else:
        shown.get_by_role("button", name="OK").click()
    expect(shown).to_have_count(0)
    assert filled.swap.state == ""
