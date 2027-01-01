# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Moving pictures in the grid of the Gallery."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from tests.animations import moving
from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad
from tests.helpers import wait_for
from tests.looks import LOOKS
from tests.test_ui_gallery import DESKTOP, PHONE, SIZES, dialog, expect, press
from tests.tools import film, needs_tools, use_tools
from veil.app import Application

MOVES = {**DESKTOP, "reduced_motion": "no-preference"}
PLAYING = "() => [...document.querySelectorAll('.tile .moving.ready')].map(image => image.closest('.tile').getAttribute('aria-label'))"


@pytest.fixture
def party(filled: Application, tmp_path: Path) -> Path:
    media = tmp_path / "media"
    frames = [Image.effect_noise((900, 700), 90).convert("RGBA") for _ in range(8)]
    (media / "party large.gif").write_bytes(moving("GIF", frames, [100] * len(frames)))
    assert (media / "party large.gif").stat().st_size > 1_000_000
    small = [Image.new("RGBA", (300, 200), (shade, 80, 40, 255)) for shade in range(0, 250, 40)]
    (media / "party small.webp").write_bytes(moving("WEBP", small, [100] * len(small)))
    (media / "party still.png").write_bytes(moving("PNG", small[:1], [100]))
    return media


def look(page: Any, name: str) -> None:
    if folder := os.environ.get("VEIL_SCREENS"):
        page.wait_for_timeout(300)
        page.screenshot(path=Path(folder) / f"{name}.png")
    assert page.evaluate(CHECK_DESIGN) == [], name


def tile(page: Any, name: str) -> Any:
    return page.get_by_role("button", name=name, exact=True)


@SIZES
def test_moving_pictures_have_a_sign_and_a_filter(open_page: OpenPage, party: Path, size: dict[str, Any], request: pytest.FixtureRequest) -> None:  # fmt: skip
    page = open_page("#/gallery", **size)
    expect(tile(page, "party large.gif, moving picture")).to_contain_text("GIF")
    expect(tile(page, "party small.webp, moving picture")).to_contain_text("WebP")
    expect(tile(page, "party still.png")).to_be_visible()
    look(page, f"motion-{request.node.callspec.id}")
    press(page, "Sort and filter")
    dialog(page).get_by_role("button", name="Moving pictures", exact=True).click()
    look(page, f"motion-{request.node.callspec.id}-filter")
    page.keyboard.press("Escape")
    expect(page.get_by_text("2 files", exact=True)).to_be_visible(timeout=20_000)
    expect(page.get_by_role("button", name="Remove: Moving pictures")).to_be_visible()


def test_only_the_picture_below_the_mouse_moves(open_page: OpenPage, party: Path) -> None:
    page = open_page("#/gallery", **MOVES)
    large, small = (
        tile(page, "party large.gif, moving picture"),
        tile(page, "party small.webp, moving picture"),
    )
    expect(small).to_be_visible()
    assert page.evaluate(PLAYING) == []
    large.hover()
    wait_for(lambda: len(page.evaluate(PLAYING)) == 1, 20)
    assert "/moving/" in large.locator(".moving").get_attribute("src")  # A small version of a large file.
    small.hover()
    wait_for(lambda: "".join(page.evaluate(PLAYING)).startswith("party small"), 20)
    assert "/media/" in small.locator(".moving").get_attribute("src")
    assert len(page.evaluate(PLAYING)) == 1
    page.mouse.move(2, 2)
    expect(page.locator(".tile .moving")).to_have_count(0)
    # Somebody who only passes by starts nothing.
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    large.hover()
    page.mouse.move(2, 2)
    page.wait_for_timeout(600)
    assert not [url for url in asked if "/moving/" in url or "/media/" in url]


def test_nothing_moves_for_people_who_want_less_motion(open_page: OpenPage, party: Path) -> None:
    page = open_page("#/gallery", reduced_motion="reduce", **DESKTOP)
    large = tile(page, "party large.gif, moving picture")
    large.hover()
    large.focus()
    page.wait_for_timeout(900)
    expect(page.locator(".tile .moving")).to_have_count(0)


def test_a_finger_opens_and_never_starts_two_things(open_page: OpenPage, party: Path) -> None:
    page = open_page("#/gallery", **PHONE, reduced_motion="no-preference")
    tile(page, "party small.webp, moving picture").tap()
    expect(page.get_by_role("dialog")).to_be_visible()
    page.wait_for_timeout(600)
    expect(page.locator(".tile .moving")).to_have_count(0)


def test_the_picture_with_the_focus_of_a_gamepad_moves(open_page: OpenPage, party: Path) -> None:
    page = open_page("#/gallery", **MOVES)
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    page.get_by_role("searchbox").fill("party")
    expect(page.get_by_text("3 files", exact=True)).to_be_visible()
    expect(tile(page, "party large.gif, moving picture")).to_be_visible()
    pad = Pad(page)
    pad.press("DOWN")
    for name in ("large.gif", "small.webp"):
        pad.go_to(f"party {name}", ("DOWN", "RIGHT", "LEFT", "LEFT"))
        wait_for(lambda: "".join(page.evaluate(PLAYING)).startswith(f"party {name}"), 20)  # noqa: B023


# --- Videos ---

SIGN = """e => { const box = x => x.getBoundingClientRect(); const [tile, disc, sign, time] = [e.querySelector('img'), ...['.play', '.play .icon', '.length'].map(q => e.querySelector(q))].map(box);
  const middle = b => [b.x + b.width / 2, b.y + b.height / 2]; const apart = (a, b) => Math.hypot(middle(a)[0] - middle(b)[0], middle(a)[1] - middle(b)[1]);
  return { disc: apart(tile, disc), sign: apart(disc, sign), size: sign.width, round: Math.abs(disc.width - disc.height), inside: time.right <= tile.right && time.bottom <= tile.bottom && time.left >= tile.left, free: time.top >= disc.bottom || time.left >= disc.right }; }"""


@needs_tools
@pytest.mark.parametrize("look_of", LOOKS)
def test_a_video_has_a_sign_to_play_it_and_its_length(
    open_page: OpenPage, filled: Application, tmp_path: Path, look_of: str
) -> None:
    use_tools(filled)
    film(tmp_path / "media" / "talk.mp4", "-c:v", "libx264", "-pix_fmt", "yuv420p")
    options, prefs = LOOKS[look_of]
    page = open_page("", **options)
    page.evaluate("prefs => localStorage.setItem('veil.prefs', JSON.stringify({ guideSeen: true, ...prefs }))", prefs)  # fmt: skip
    page.reload()
    page.evaluate("location.hash = '#/gallery'")
    page.locator("input[type=search]").first.fill("talk")
    talk = page.get_by_role("button", name="talk.mp4, 0:02", exact=True)
    found: dict[str, Any] = {}

    def settled() -> bool:  # A new preview draws the tile once more, and then the old one is gone.
        expect(talk).to_have_class(re.compile("loaded"))
        found.update(talk.evaluate(SIGN))
        return bool(found["size"])

    wait_for(settled)
    assert found["disc"] < 1.5 and found["sign"] < 1.5 and found["round"] < 1, found
    assert found["size"] >= 12 and found["inside"] and found["free"], found
    look(page, f"video-{look_of}")
