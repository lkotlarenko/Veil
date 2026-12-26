# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Choosing among more than 150 folders and files: nothing covers anything else, and the buttons are always there."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, OpenPage, playwright  # type: ignore[attr-defined]
from tests.files import picture
from tests.geometry import CHECK_ALIGNMENT
from tests.helpers import wait_for
from veil.app import Application
from veil.core import picker

expect = playwright.expect
MANY = 160
DESKTOP = {"viewport": {"width": 1366, "height": 768}, "color_scheme": "light"}
PHONE = {
    "viewport": {"width": 320, "height": 640},
    "has_touch": True,
    "is_mobile": True,
    "color_scheme": "dark",
}
LOW = {
    "viewport": {"width": 740, "height": 360},
    "has_touch": True,
    "is_mobile": True,
    "color_scheme": "light",
}
SIZES = pytest.mark.parametrize("size", [DESKTOP, PHONE, LOW], ids=["desktop", "phone", "lying"])
LARGEST = {"textSize": 150, "font": '"DejaVu Sans", Verdana, sans-serif'}
LETTERS = pytest.mark.parametrize("letters", [{}, LARGEST], ids=["usual", "largest"])

# What is wrong with a dialog whose list scrolls: parts outside of it, buttons that something covers, rows on top of each other.
CHECK_LIST = r"""() => {
  const problems = [];
  const dialog = [...document.querySelectorAll('dialog[open]')].at(-1);
  const box = e => e.getBoundingClientRect();
  const edge = box(dialog);
  if (edge.left < -1 || edge.top < -1 || edge.right > innerWidth + 1 || edge.bottom > innerHeight + 1) problems.push('the dialog is larger than the screen');
  if (dialog.scrollWidth > dialog.clientWidth + 1) problems.push('the dialog can be moved sideways');
  const seen = e => e.checkVisibility({ visibilityProperty: true }) && box(e).width > 1;
  const name = e => (e.getAttribute('aria-label') || e.textContent).trim().slice(0, 30);
  const body = dialog.querySelector('.dialog-body');
  if (body.scrollWidth > body.clientWidth + 1) problems.push('the list can be moved sideways');
  const whole = dialog.scrollHeight <= dialog.clientHeight + 1;
  for (const e of dialog.querySelectorAll(whole ? '.dialog-head button, .dialog-top :is(button, input), .dialog-foot button, .dialog-actions button' : '.dialog-foot button')) {
    if (!seen(e)) continue;
    const { left, right, top, bottom } = box(e);
    if (left < edge.left || right > edge.right || top < edge.top || bottom > edge.bottom) { problems.push(`cut off: ${name(e)}`); continue; }
    const hit = document.elementFromPoint((left + right) / 2, (top + bottom) / 2);
    if (!hit || !(e.contains(hit) || hit.contains(e))) problems.push(`covered: ${name(e)}`);
  }
  const rows = [...dialog.querySelectorAll('.dialog-body :is(.folder, .pick, .gallery-tree-row)')].filter(seen);
  for (let i = 1; i < rows.length; i += 1) {
    const [a, b] = [box(rows[i - 1]), box(rows[i])];
    if (Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1) problems.push(`on top of each other: ${name(rows[i - 1])} | ${name(rows[i])}`);
    if (b.height < 43.5) problems.push(`too low: ${name(rows[i])}`);
  }
  return problems;
}"""


@pytest.fixture
def home(filled: Application, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "home"
    for number in range(MANY):
        long = " with a very long name that says what everybody did on that day" * (number % 7 == 0)
        (folder / f"Folder {number}{long}").mkdir(parents=True)
    (folder / "Folder 150" / "Inside").mkdir()
    monkeypatch.setattr(picker, "places", lambda: [folder])
    monkeypatch.setattr(picker, "MAX_SHOWN", 60)
    return folder


def start(open_page: OpenPage, place: str, size: dict[str, Any], letters: dict[str, Any]) -> Any:
    page = open_page("", **size)
    page.evaluate(
        "prefs => localStorage.setItem('veil.prefs', JSON.stringify(prefs))", {"guideSeen": True, **letters}
    )
    page.reload()
    page.evaluate("place => { location.hash = place; }", place)
    return page


def straight(page: Any) -> None:
    """Look at the beginning, the middle and the end of the list."""
    body = page.locator("dialog[open]").last.locator(".dialog-body")
    for part in (0, 0.5, 1):
        body.evaluate("(e, part) => { e.scrollTop = part * e.scrollHeight; }", part)
        assert page.evaluate(CHECK_LIST) == []
        assert page.evaluate(CHECK_ALIGNMENT) == []
    assert page.evaluate(CHECK_DESIGN) == []


def more(page: Any, name: str) -> None:
    page.get_by_role("group", name="Selected files").get_by_role("button", name="More").click()
    page.get_by_role("dialog").get_by_role("button", name=name).click()


@SIZES
@LETTERS
def test_a_folder_among_many(
    open_page: OpenPage, filled: Application, home: Path, size: dict[str, Any], letters: dict[str, Any]
) -> None:
    filled.addons.addons["gallery"].context.settings.set("folders", [])
    page = start(open_page, "#/gallery", size, letters)
    page.get_by_role("button", name="Choose folder").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("button", name="home").click()
    expect(dialog.get_by_role("button", name="Folder 0 with")).to_be_focused()
    straight(page)
    # The rest arrives while somebody scrolls, and every folder can be reached by its name.
    dialog.get_by_role("searchbox").fill("folder 150")
    expect(dialog.locator(".folder")).to_have_count(1)
    straight(page)
    page.keyboard.press("Enter")
    expect(dialog.get_by_role("button", name="Folder 150")).to_be_focused()
    page.keyboard.press("Enter")
    expect(dialog.get_by_role("button", name="Inside")).to_be_focused()
    dialog.get_by_role("button", name="Back").click()
    expect(dialog.get_by_role("button", name="Folder 150")).to_be_focused()
    straight(page)
    page.keyboard.press("Enter")
    dialog.get_by_role("button", name="Choose this folder").click()
    expect(dialog).to_have_count(0)
    context = filled.addons.addons["gallery"].context
    wait_for(lambda: [folder.name for folder in context.folders("folders")] == ["Folder 150"])


@SIZES
@LETTERS
def test_a_file_among_many(open_page: OpenPage, filled: Application, tmp_path: Path, size: dict[str, Any], letters: dict[str, Any]) -> None:  # fmt: skip
    for number in range(MANY):
        (tmp_path / "media" / f"more {number}.png").write_bytes(picture(number, 40, 30))
    filled.addons.addons["gallery"].index.scan(lambda: None, lambda seen: None)  # type: ignore[attr-defined]
    page = start(open_page, "#/converter", size, letters)
    page.get_by_role("button", name="From the Gallery").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.locator(".pick").first).to_be_focused()
    straight(page)
    expect(dialog.locator(".pick").nth(100)).to_be_attached()
    dialog.get_by_role("searchbox").fill("more 159")
    expect(dialog.locator(".pick")).to_have_count(1)
    dialog.locator(".pick").click()
    straight(page)
    dialog.get_by_role("button", name="Use 1 file").click()
    expect(page.get_by_text("1 file,")).to_be_visible()


@SIZES
@LETTERS
def test_a_place_in_the_gallery_among_many(open_page: OpenPage, filled: Application, tmp_path: Path, size: dict[str, Any], letters: dict[str, Any]) -> None:  # fmt: skip
    for number in range(MANY):
        (tmp_path / "media" / f"Trip {number}" / "Night").mkdir(parents=True)
    filled.addons.addons["gallery"].index.scan(lambda: None, lambda seen: None)  # type: ignore[attr-defined]
    page = start(open_page, "#/gallery", size, letters)
    page.get_by_role("button", name="Select", exact=True).click()
    page.locator(".tile").first.click()
    more(page, "Move to a folder")
    dialog = page.get_by_role("dialog").last
    straight(page)
    dialog.get_by_role("searchbox").fill("trip 157")
    dialog.get_by_role("button", name="Trip 157").click()
    straight(page)
    dialog.get_by_role("button", name="Move 1 file").click()
    expect(page.get_by_text("The files are moved.")).to_be_visible()
    assert len(list((tmp_path / "media" / "Trip 157").glob("*.png"))) == 1


@SIZES
@LETTERS
def test_an_album_among_many(open_page: OpenPage, filled: Application, size: dict[str, Any], letters: dict[str, Any]) -> None:  # fmt: skip
    gallery: Any = filled.addons.addons["gallery"]
    for number in range(MANY):
        gallery.marks.new_album(f"Album {number}")
    page = start(open_page, "#/gallery", size, letters)
    page.get_by_role("button", name="Select", exact=True).click()
    page.locator(".tile").first.click()
    more(page, "Add to an album")
    straight(page)
    dialog = page.get_by_role("dialog").last
    dialog.get_by_role("searchbox").fill("album 158")
    dialog.get_by_role("button", name="Album 158").click()
    expect(page.get_by_text("Added to “Album 158”.")).to_be_visible()
