# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The settings and the quality check of the Compressor, in a real browser."""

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
from tests.test_ui_tools import DESKTOP, PHONE
from tests.tools import film, needs_tools, use_tools
from veil.app import Application

expect = playwright.expect
LARGE = ("-c:v", "mpeg4", "-q:v", "1", "-c:a", "pcm_s16le")

pytestmark = needs_tools


@pytest.fixture
def films(filled: Application, tmp_path: Path) -> Path:
    use_tools(filled)
    for name in ("one.mkv", "two.mkv"):
        film(tmp_path / "media" / name, *LARGE, size="640x480")
    return tmp_path / "media"


def shot(page: Any, name: str) -> None:
    if folder := os.environ.get("SHOTS"):
        page.screenshot(path=Path(folder) / f"{name}.png", full_page=True)


def choose(page: Any, *names: str) -> None:
    """Take videos of the gallery."""
    page.get_by_role("button", name="From Gallery").click()
    dialog = page.get_by_role("dialog")
    for name in names:
        dialog.get_by_role("button", name=name).click()
    dialog.get_by_role("button", name=f"Use {len(names)} file").click()


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_the_quality_is_checked_and_a_suggestion_taken(
    open_page: OpenPage, filled: Application, films: Path, theme: str, size: dict[str, Any]
) -> None:
    page = open_page("#/compressor", color_scheme=theme, **size)

    def looks(place: str) -> None:
        assert page.evaluate(CHECK_DESIGN) == [], place
        shot(page, f"compressor-{theme}-{size['viewport']['width']}-{place}")

    expect(page.get_by_role("button", name="Check quality")).to_have_count(0)
    choose(page, "one.mkv", "two.mkv")
    page.get_by_role("button", name="Custom settings").click()
    quality = page.get_by_role("slider", name="Quality")
    quality.focus()
    quality.press("Home")
    expect(page.get_by_text("low (CRF 38)")).to_be_visible()
    looks("settings")
    expect(page.get_by_text("Video to check: one.mkv")).to_be_visible()
    page.get_by_role("button", name="Choose another video").click()
    page.get_by_role("dialog").get_by_role("button", name="two.mkv").click()
    expect(page.get_by_text("Video to check: two.mkv")).to_be_visible()
    page.get_by_role("button", name="Check quality").click()
    expect(page.get_by_text("This loses too much of the picture")).to_be_visible(timeout=60_000)
    expect(page.get_by_text("VMAF")).to_be_visible()
    expect(page.get_by_text("is ready")).to_have_count(0)
    line = page.get_by_role("slider", name="Line between before and after")
    expect(line).to_be_visible()
    line.focus()
    line.press("Home")
    expect(line).to_have_attribute("aria-valuenow", "0")
    line.press("PageUp")
    expect(line).to_have_attribute("aria-valuenow", "10")
    looks("poor")
    page.get_by_role("button", name="Use recommended settings").click()
    expect(page.get_by_text("You changed something since this check")).to_be_visible()
    expect(page.get_by_text("(CRF 38)").first).to_be_visible()  # Still in the old result.
    page.get_by_role("button", name="Check quality").click()
    expect(page.get_by_text("Looks great")).to_be_visible(timeout=60_000)
    looks("good")
    page.get_by_role("button", name="Compress with these settings").click()
    expect(page.get_by_role("heading", name="Finished")).to_be_visible(timeout=60_000)
    assert sorted(path.name for path in (films / "Compressed").iterdir()) == ["one.mp4", "two.mp4"]


def test_the_settings_follow_a_preset_until_somebody_changes_them(open_page: OpenPage, films: Path) -> None:
    page = open_page("#/compressor")
    choose(page, "one.mkv")
    page.get_by_text("All settings").click()

    def chosen(label: str, option: str) -> Any:
        return page.get_by_role("group", name=label).get_by_role("button", name=option, exact=True)

    for preset, values in {
        "Smaller for sharing": {"Video format": "H.264", "Video resolution": "720p", "Maximum frame rate": "30"},
        "For keeping": {"Video format": "HEVC (H.265)", "Video resolution": "Keep", "Video sound": "Same as original"},
        "Target size": {"Priority": "File size", "Video resolution": "Keep"},
    }.items():  # fmt: skip
        page.get_by_role("button", name=preset).click()
        for label, option in values.items():
            expect(chosen(label, option)).to_have_attribute("aria-pressed", "true")
    expect(chosen("Maximum size of each file", "25 MB")).to_be_visible()
    chosen("Video format", "AV1").click()
    expect(chosen("Video format", "AV1")).to_be_focused()
    expect(page.get_by_role("button", name="Custom settings")).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_text("The smallest files.")).to_be_visible()
    chosen("Priority", "Quality").click()
    expect(
        page.get_by_text("(CRF 30)")
    ).to_be_visible()  # The number that AV1 has for the quality of the last preset.
    chosen("Video resolution", "Other").click()
    page.get_by_role("spinbutton", name="Shorter side in pixels").fill("7")
    expect(page.get_by_text("between 120 and 4320").first).to_be_visible()
    expect(page.get_by_role("button", name="Make smaller", exact=True)).to_be_disabled()
    page.get_by_role("spinbutton", name="Shorter side in pixels").fill("240")
    page.get_by_role("button", name="Make smaller", exact=True).click()
    expect(page.get_by_text("one.mp4")).to_be_visible(timeout=60_000)


def test_a_check_goes_on_when_somebody_comes_back(
    open_page: OpenPage, filled: Application, films: Path
) -> None:
    film(films / "long.mkv", "-c:v", "mpeg4", "-q:v", "3", seconds=60, size="1280x720")
    page = open_page("#/compressor")
    choose(page, "long.mkv")
    page.get_by_role("switch", name="Check the whole video").click()
    page.get_by_role("button", name="Check quality").click()
    expect(page.get_by_role("progressbar")).to_be_visible()
    page.reload()
    expect(page.get_by_role("heading", name="Checking the quality")).to_be_visible()
    page.get_by_role("button", name="Stop", exact=True).click()
    expect(page.get_by_role("heading", name="Stopped")).to_be_visible()
    assert not [job for job in filled.jobs.all() if job.kind == "compress"]


def test_a_check_works_with_a_gamepad_only(open_page: OpenPage, films: Path) -> None:
    page = open_page()
    page.context.add_init_script(FAKE_PAD)
    page.goto(page.url.split("#")[0] + "#/compressor")
    page.reload()
    pad = Pad(page)
    choose(page, "one.mkv")
    page.get_by_role("button", name="Check quality").focus()
    pad.press("A")
    line = page.get_by_role("slider", name="Line between before and after")
    expect(line).to_be_visible(timeout=60_000)
    line.focus()
    pad.press("RIGHT")
    expect(line).to_have_attribute("aria-valuenow", "55")
