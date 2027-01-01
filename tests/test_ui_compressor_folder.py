# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Making a whole folder smaller, in a real browser."""

from __future__ import annotations

import os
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
from tests.files import noise
from tests.test_ui_tools import DESKTOP, PHONE
from veil.addons.compressor.making import Maker
from veil.app import Application
from veil.core.media.work import Failed

expect = playwright.expect
TINY = {**PHONE, "viewport": {"width": 320, "height": 640}}


@pytest.fixture
def media(filled: Application, tmp_path: Path) -> Path:
    folder = tmp_path / "media"
    for item in [*folder.rglob("*.*")]:
        item.unlink()
    noise(folder / "large.png", 500)
    noise(folder / "holiday" / "sea.png", 400)
    (folder / "broken.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * 3000)
    return folder


def shot(page: Any, name: str) -> None:
    if folder := os.environ.get("SHOTS"):
        page.screenshot(path=Path(folder) / f"{name}.png", full_page=True)


def good(page: Any, name: str) -> None:
    assert page.evaluate(CHECK_DESIGN) == [], name
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
    shot(page, name)


def compress(page: Any) -> None:
    page.get_by_role("button", name="A whole folder").click()
    page.get_by_role("button", name="Choose folder").first.click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("button", name="media").click()
    dialog.get_by_role("button", name="Use this folder").click()
    page.get_by_role("group", name="Which files").get_by_role("button", name="Photos").click()
    expect(page.get_by_text("3 files,")).to_be_visible()
    page.get_by_role("button", name="Make smaller").click()
    expect(page.get_by_role("heading", name="Results for “media”")).to_be_visible(timeout=60_000)


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [DESKTOP, PHONE, TINY], ids=["desktop", "phone", "tiny"])
def test_a_folder_gets_smaller_and_the_originals_are_replaced(
    open_page: OpenPage, media: Path, theme: str, size: dict[str, Any]
) -> None:
    page = open_page("#/compressor", color_scheme=theme, **size)
    name = f"folder-{theme}-{size['viewport']['width']}"
    page.get_by_role("button", name="A whole folder").click()
    good(page, f"{name}-form")
    page.get_by_role("button", name="Files", exact=True).click()
    compress(page)
    good(page, f"{name}-results")
    page.get_by_role("group", name="Show").get_by_role("button", name="Failed (1)").click()
    expect(page.locator(".run-files > li")).to_have_count(1)
    page.get_by_role("button", name="Replace originals…").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("2 originals are replaced")
    expect(dialog).to_contain_text("1 file that was skipped or failed is not touched.")
    dialog.get_by_role("button", name="Leave some files out").click()
    dialog.get_by_role("switch", name="sea.png").click()
    good(page, f"{name}-question")
    dialog.get_by_role("button", name="Replace 1 original").click()
    expect(page.get_by_text("1 original was replaced.")).to_be_visible()
    expect(page.get_by_role("group", name="Show").get_by_role("button", name="Replaced (1)")).to_be_visible()
    assert not (media / "large.png").exists() and (media / "holiday" / "sea.png").exists()
    # The rest waits, also for the next visit.
    page.get_by_role("button", name="Back").last.click()
    page.reload()
    page.get_by_role("button", name="A whole folder").click()
    page.get_by_role("button", name="Show results").click()
    page.get_by_role("button", name="Discard results").click()
    page.get_by_role("dialog").get_by_role("button", name="Discard results").click()
    expect(page.get_by_role("button", name="Show results")).to_have_count(0)


def test_it_works_with_a_gamepad(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/compressor")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.get_by_role("button", name="A whole folder")).to_be_visible()
    pad = Pad(page)
    pad.walk_to("A whole folder")
    pad.press("A")
    for step in ("Choose folder", "media", "Use this folder", "Make smaller"):
        pad.walk_to(step)
        pad.press("A")
    expect(page.get_by_role("heading", name="Results for “media”")).to_be_visible(timeout=60_000)
    for step in ("Replace originals…", "Replace 2 originals"):
        pad.walk_to(step)
        pad.press("A")
    expect(page.get_by_text("2 originals were replaced.")).to_be_visible()


def test_a_file_that_failed_can_be_tried_with_another_setting(
    open_page: OpenPage, media: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: Any) -> Any:
        raise Failed("The sound of this video does not fit into the new file.", "sound", "sound", always=True)

    page = open_page("#/compressor")
    page.get_by_role("button", name="From Gallery").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("button", name="large.png").click()
    dialog.get_by_role("button", name="sea.png").click()
    dialog.get_by_role("button", name="Use 2 files").click()
    with monkeypatch.context() as patch:
        patch.setattr(Maker, "make", broken)
        page.get_by_role("button", name="Make smaller").click()
        help_panel = page.get_by_role("region", name="What you can do")
        expect(help_panel).to_contain_text("Veil stopped early.")
    expect(page.get_by_text("They may be damaged.")).to_have_count(0)
    good(page, "failed-panel")
    help_panel.get_by_role("button", name="Convert the sound to AAC").click()
    expect(page.get_by_role("heading", name="Finished")).to_be_visible(timeout=30_000)
    expect(page.get_by_text("2 done")).to_be_visible()
