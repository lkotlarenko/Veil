# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Controls that are hidden stay hidden while somebody goes from one picture or video to the next."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from tests.browser import FAKE_PAD, OpenPage, Pad, picture, playwright  # type: ignore[attr-defined]
from tests.helpers import Answer, FakeWeb, Seen

expect = playwright.expect
HIDDEN = "() => getComputedStyle(document.querySelector('.stage-bar.top')).opacity === '0' || getComputedStyle(document.querySelector('.stage-bar.top')).display === 'none'"
# Remembers if the controls were to be seen at any moment, also for one picture only.
WATCH = """() => { window.seen = false; const look = () => { const stage = document.querySelector('.stage');
  if (stage && !stage.classList.contains('quiet') && !stage.classList.contains('away')) window.seen = true; };
  new MutationObserver(look).observe(document.querySelector('.stage'), { attributes: true }); }"""


@pytest.fixture
def mixed(filled: Any, web: FakeWeb, video: bytes, tmp_path: Path) -> None:
    """Pictures and videos one after the other, in the folder and on the board."""
    for number in (2, 5):
        path = tmp_path / "media" / f"clip {number}.webm"
        path.write_bytes(video)
        os.utime(path, (1_700_000_000.5 - number, 1_700_000_000.5 - number))

    def answer(seen: Seen) -> Answer:
        if "/index.php" in seen.path:
            rows = "".join(
                f'<post id="{900 + n}" file_url="https://open.example//images/1/{n:040x}.{"webm" if n % 3 == 2 else "jpg"}"'
                f' preview_url="//open.example/thumbnails/1/thumbnail_{n:040x}.jpg" tags="tag_{n}" />'
                for n in range(12)
            )
            return Answer(
                headers={"Content-Type": "text/xml"}, body=f'<posts count="12">{rows}</posts>'.encode()
            )
        if seen.path.endswith(".webm"):
            return Answer(headers={"Content-Type": "video/webm"}, body=video)
        return Answer(headers={"Content-Type": "image/png"}, body=picture(sum(seen.path.encode())))

    web.pages["open.example"] = answer


def opened(open_page: OpenPage, tool: str) -> Any:
    page = open_page("", viewport={"width": 1280, "height": 800})
    page.add_init_script(FAKE_PAD)
    page.evaluate(
        "localStorage.setItem('veil.prefs', JSON.stringify({ guideSeen: true, muted: true, loop: true }))"
    )
    page.reload()
    page.evaluate(f"location.hash = '#/{tool}'")
    if tool.startswith("booru"):
        page.get_by_role("button", name="Search", exact=True).click()
    page.locator(".tile").first.click()
    expect(page.locator(".stage")).to_be_visible()
    page.mouse.move(640, 400)
    return page


def place(page: Any) -> str:
    return str(page.locator(".stage-bar.top .soft").first.text_content())


@pytest.mark.parametrize("by", ["time", "hand"])
@pytest.mark.parametrize("tool", ["gallery", "booru/openapi"])
def test_hidden_controls_stay_hidden_from_one_to_the_next(
    open_page: OpenPage, mixed: None, tool: str, by: str
) -> None:
    page = opened(open_page, tool)
    pad = Pad(page)
    if by == "hand":
        page.keyboard.press("h")
    page.wait_for_function(HIDDEN, timeout=5_000)
    page.evaluate(WATCH)
    kinds = set()
    for number in range(2, 9):
        if number % 2:
            page.keyboard.press("ArrowRight")
        else:
            pad.press("RIGHT" if number % 4 else "RB")
        expect(page.locator(".stage-bar.top .soft").first).to_contain_text(f"{number} of")
        page.wait_for_function("document.querySelector('.stage-media > :is(img, video, canvas)')")
        kinds.add(page.evaluate("document.querySelector('.stage-media > :is(img, video, canvas)').tagName"))
        page.wait_for_timeout(250)
    page.keyboard.press("ArrowLeft")
    pad.press("LEFT")
    page.wait_for_timeout(400)
    assert page.evaluate("window.seen") is False
    assert kinds >= {"IMG", "VIDEO"}
    page.keyboard.press("h")
    expect(page.locator(".stage-bar.top")).to_have_css("opacity", "1")
    page.keyboard.press("h")
    page.wait_for_function(HIDDEN)
    pad.press("START")
    expect(page.locator(".stage-bar.top")).to_have_css("opacity", "1")


def test_the_mouse_finds_hidden_controls_where_they_are(open_page: OpenPage, filled: Any) -> None:
    page = opened(open_page, "gallery")
    page.wait_for_function(HIDDEN, timeout=5_000)
    page.mouse.move(600, 380)
    page.mouse.move(620, 390)
    page.wait_for_timeout(300)
    assert page.evaluate(HIDDEN) is True
    page.mouse.move(620, 20)
    expect(page.locator(".stage-bar.top")).to_have_css("opacity", "1")


def test_the_star_sits_in_the_middle_of_its_badge(open_page: OpenPage, filled: Any) -> None:
    page = opened(open_page, "gallery")
    page.keyboard.press("s")
    expect(page.get_by_role("button", name="Remove from saved")).to_be_visible()
    page.keyboard.press("Escape")
    gap = page.locator(
        ".tile .badge"
    ).first.evaluate("""badge => {
      const [around, star, tile] = [badge, badge.querySelector('svg'), badge.closest('.tile')].map(one => one.getBoundingClientRect());
      return { x: star.left + star.width / 2 - around.left - around.width / 2, y: star.top + star.height / 2 - around.top - around.height / 2,
        round: around.width - around.height, inside: around.right <= tile.right && around.top >= tile.top, wide: star.width }; }""")
    assert abs(gap["x"]) < 0.6 and abs(gap["y"]) < 0.6 and abs(gap["round"]) < 0.6, gap
    assert gap["inside"] and gap["wide"] >= 14, gap
