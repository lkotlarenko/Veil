# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wide cards, videos that move while somebody points at them, and another moment as the small picture."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, OpenPage
from tests.helpers import finish, wait_for
from tests.looks import LOOKS
from tests.test_ui_gallery import DESKTOP, PHONE, SIZES, dialog, expect, press
from tests.tools import film, needs_tools, use_tools
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application

MOVES = {**DESKTOP, "reduced_motion": "no-preference"}
TALL = {
    **PHONE,
    "viewport": {"width": 390, "height": 1600},
    "reduced_motion": "no-preference",
}  # Nobody has to scroll.
H264 = ("-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac")
STATE = "() => [...document.querySelectorAll('.tile.playing')].map(tile => [tile.querySelector('.name').textContent, tile.querySelector('video').muted])"


@pytest.fixture
def gallery(filled: Application) -> GalleryAddon:
    addon = filled.addons.addons["gallery"]
    assert isinstance(addon, GalleryAddon)
    return addon


@pytest.fixture
def films(filled: Application, gallery: GalleryAddon, tmp_path: Path) -> GalleryAddon:
    use_tools(filled)
    (tmp_path / "media" / "holiday" / "beach.webm").unlink()
    for name, size in (("film wide.mp4", "640x360"), ("film tall.mp4", "360x640")):
        film(tmp_path / "media" / name, *H264, seconds=8, size=size)
    gallery.context.settings.set("overviews", True)
    return gallery


def look(page: Any, name: str) -> None:
    if folder := os.environ.get("VEIL_SCREENS"):
        page.wait_for_timeout(300)
        page.screenshot(path=Path(folder) / f"{name}.png")
    assert page.evaluate(CHECK_DESIGN) == [], name


def tile(page: Any, name: str) -> Any:
    return page.get_by_role("button", name=re.compile(f"^{re.escape(name)}"))


def rest_on(page: Any, card: Any) -> tuple[Any, dict[str, float]]:
    """Put a finger on the card, and leave it there."""
    places: dict[
        str, Any
    ] = {}  # A tile is drawn anew in the same place when Veil learns more about its file.

    def is_there() -> bool:
        places["card"] = card.bounding_box()
        return places["card"] is not None

    wait_for(is_there)
    spot = {"x": places["card"]["x"] + 40, "y": places["card"]["y"] + 40}
    touch = page.context.new_cdp_session(page)
    touch.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [spot]})
    return touch, spot


def no_mouse(page: Any) -> None:
    page.mouse.move(1, 1)


@SIZES
def test_files_are_wide_cards_until_somebody_wants_squares(open_page: OpenPage, gallery: GalleryAddon, size: dict[str, Any], request: pytest.FixtureRequest) -> None:  # fmt: skip
    page = open_page("#/gallery", **size)
    card = tile(page, "picture 000.png")
    expect(card).to_have_class(re.compile("wide"))
    picture = card.locator("img").bounding_box()
    assert picture["width"] / picture["height"] == pytest.approx(16 / 9, rel=0.02)
    expect(card.locator(".about")).to_contain_text("B")
    look(page, f"cards-{request.node.callspec.id}")
    press(page, "Show squares")
    expect(card).not_to_have_class(re.compile("wide"))
    box = card.bounding_box()
    assert box["width"] == pytest.approx(box["height"], abs=1)
    look(page, f"squares-{request.node.callspec.id}")
    assert gallery.context.settings.get("cards") == "Squares"
    page.reload()
    expect(page.get_by_role("button", name="Show wide cards")).to_be_visible()
    box = tile(page, "picture 000.png").bounding_box()
    assert box["width"] == pytest.approx(box["height"], abs=1), "the choice belongs to the person"


@pytest.mark.parametrize("name", list(LOOKS))
def test_cards_fit_every_screen(open_page: OpenPage, gallery: GalleryAddon, name: str) -> None:
    options, prefs = LOOKS[name]
    page = open_page("", **options)
    page.evaluate("prefs => localStorage.setItem('veil.prefs', JSON.stringify(prefs))", prefs)
    page.goto(page.url.split("#")[0] + "#/gallery")
    page.reload()
    page.locator(".tile img.ready").first.wait_for()
    look(page, f"cards-look-{name}")
    assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")


@needs_tools
def test_pointing_at_a_video_plays_its_preview(open_page: OpenPage, films: GalleryAddon) -> None:
    page = open_page("#/gallery", **MOVES)
    card = tile(page, "film wide.mp4")
    expect(card.locator(".play")).to_be_visible()
    card.hover()
    wait_for(lambda: page.evaluate(STATE) == [["film wide.mp4", True]])
    for covering in (".play", ".length"):
        expect(card.locator(covering)).to_be_hidden()
    look(page, "film-plays")
    no_mouse(page)
    wait_for(lambda: page.evaluate(STATE) == [])
    expect(card.locator(".play")).to_be_visible()
    assert page.locator("video").count() == 0, "nothing plays on in secret"
    # With the keyboard, and only one at a time.
    tile(page, "film tall.mp4").focus()
    wait_for(lambda: page.evaluate(STATE) == [["film tall.mp4", True]])
    card.hover()
    wait_for(lambda: page.evaluate(STATE) == [["film wide.mp4", True]])


@needs_tools
def test_films_on_the_screen_are_made_before_somebody_points_at_them(open_page: OpenPage, films: GalleryAddon) -> None:  # fmt: skip
    asked: list[str] = []
    page = open_page("", **MOVES)
    page.on("request", lambda request: asked.append(request.url) if "overviews/make" in request.url else None)
    page.goto(page.url.split("#")[0] + "#/gallery")
    wait_for(lambda: len(list((films.context.cache / "overviews").glob("*/*.mp4"))) == 2)
    page.wait_for_timeout(1500)
    assert len(asked) == 2, "each video is asked for once, and then there is silence"


@needs_tools
@pytest.mark.parametrize("why", ["blur", "motion", "off"])
def test_nothing_plays_when_nobody_wants_it(open_page: OpenPage, films: GalleryAddon, why: str) -> None:
    if why == "off":
        films.context.settings.set("overviews", False)
    page = open_page("#/gallery", **(DESKTOP if why == "motion" else MOVES))
    card = tile(page, "film wide.mp4")
    expect(card).to_be_visible()
    if why == "blur":
        card.hover()
        wait_for(lambda: page.evaluate(STATE) != [])
        page.keyboard.press("b")
        wait_for(lambda: page.evaluate(STATE) == [])
        no_mouse(page)
    card.hover()
    page.wait_for_timeout(900)
    assert page.locator(".tile video").count() == 0


@needs_tools
def test_the_sound_has_a_button_and_is_remembered(open_page: OpenPage, films: GalleryAddon) -> None:
    films.context.settings.set("overview_sound", True)
    page = open_page("#/gallery", **MOVES)
    card = tile(page, "film wide.mp4")
    card.hover()
    press(page, "Sound on")
    wait_for(lambda: page.evaluate(STATE) == [["film wide.mp4", False]])
    wait_for(lambda: films.context.settings.get("overview_mute") is False)
    look(page, "film-sound")
    page.keyboard.press("m")
    wait_for(lambda: films.context.settings.get("overview_mute") is True)
    assert page.evaluate(STATE) == [["film wide.mp4", True]]
    no_mouse(page)
    expect(page.locator(".tile-sound")).to_have_count(0)


@needs_tools
def test_without_permission_for_sound_it_plays_silently(open_page: OpenPage, films: GalleryAddon) -> None:
    films.context.settings.set("overview_sound", True)
    films.context.settings.set("overview_mute", False)
    page = open_page("", **MOVES)
    page.add_init_script(
        "const play = HTMLMediaElement.prototype.play; HTMLMediaElement.prototype.play = function () {"
        " return this.muted ? play.call(this) : Promise.reject(new DOMException('no', 'NotAllowedError')); };"
    )
    page.goto(page.url.split("#")[0] + "#/gallery")
    page.reload()
    tile(page, "film wide.mp4").hover()
    wait_for(lambda: page.evaluate(STATE) == [["film wide.mp4", True]])
    expect(page.get_by_role("button", name="Sound on")).to_be_visible()
    assert films.context.settings.get("overview_mute") is False, "the browser decided that, not the person"


@needs_tools
def test_a_finger_that_rests_plays_and_opens_nothing(
    open_page: OpenPage, filled: Application, films: GalleryAddon
) -> None:
    finish(filled.jobs, films.start_scan()["id"])  # So the list is not drawn again below the finger.
    page = open_page("#/gallery", **TALL)
    card = tile(page, "film wide.mp4")
    expect(card.locator("img.ready")).to_be_visible()
    touch, spot = rest_on(page, card)
    wait_for(lambda: page.evaluate(STATE) == [["film wide.mp4", True]])
    touch.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    page.wait_for_timeout(400)
    expect(page.locator("dialog[open]")).to_have_count(0)
    page.touchscreen.tap(**spot)
    expect(page.locator("dialog[open] video")).to_be_visible()


@needs_tools
def test_a_finger_still_rests_when_new_files_are_found(
    open_page: OpenPage, filled: Application, films: GalleryAddon, tmp_path: Path
) -> None:
    finish(filled.jobs, films.start_scan()["id"])
    page = open_page("#/gallery", **TALL)
    card = tile(page, "film wide.mp4")
    expect(card.locator("img.ready")).to_be_visible()
    touch, _ = rest_on(page, card)
    wait_for(lambda: page.evaluate(STATE) == [["film wide.mp4", True]])
    page.evaluate("() => { document.querySelector('.tile.playing').dataset.old = ''; }")
    old = tmp_path / "media" / "an older picture.png"
    old.write_bytes((tmp_path / "media" / "picture 000.png").read_bytes())
    os.utime(old, (1, 1))
    films.files_added(tmp_path / "media", [old])
    films.context.tell_pages()
    expect(page.locator("[data-old]")).to_have_count(0)
    wait_for(lambda: page.evaluate(STATE) == [["film wide.mp4", True]])
    touch.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    expect(page.locator("dialog[open]")).to_have_count(0)


@needs_tools
@SIZES
def test_the_settings_say_how_much_space_it_needs(open_page: OpenPage, films: GalleryAddon, size: dict[str, Any], request: pytest.FixtureRequest) -> None:  # fmt: skip
    films.context.settings.set("overviews", False)
    page = open_page("#/gallery/previews", **size)
    card = dialog(page).get_by_role("region", name="Space for moving previews")
    expect(card).to_contain_text(
        "For 2 videos, about 400 KB without sound. With sound, it would be about 470 KB."
    )
    dialog(page).get_by_role("switch", name="Moving previews of videos").click()
    dialog(page).get_by_role("switch", name="Previews with sound").click()
    expect(card).to_contain_text("For 2 videos, about 470 KB with sound.")
    dialog(page).get_by_role("switch", name="Make all moving previews in the background").click()
    card.scroll_into_view_if_needed()
    look(page, f"space-{request.node.callspec.id}")
    press(page, "Save")
    wait_for(lambda: len(list((films.context.cache / "overviews").glob("*/*.mp4"))) == 2)
    page.goto(page.url.split("#")[0] + "#/gallery/previews")
    expect(card).to_contain_text("2 of 2 previews are ready.")
    dialog(page).get_by_role("button", name="Delete these previews").click()
    look(page, f"space-{request.node.callspec.id}-delete")
    press(page, "Delete previews")
    expect(page.get_by_text("The previews are deleted.")).to_be_visible()


@needs_tools
def test_another_moment_becomes_the_small_picture(open_page: OpenPage, films: GalleryAddon) -> None:
    page = open_page("#/gallery", **DESKTOP)
    card = tile(page, "film wide.mp4")
    before = card.locator("img").get_attribute("src")
    card.click()
    video = page.locator("dialog[open] video")
    expect(video).to_be_visible()
    video.evaluate("video => { video.pause(); video.currentTime = 6; }")
    page.keyboard.press("i")
    press(page, "Use this moment")
    expect(page.get_by_text("This moment is the small picture now.")).to_be_visible()
    look(page, "film-moment")
    press(page, "Back to the usual picture")
    expect(page.get_by_text("The usual picture is back.")).to_be_visible()
    expect(page.get_by_role("button", name="Back to the usual picture")).to_be_hidden()
    press(page, "Use this moment")
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    expect(card).to_be_visible()
    wait_for(lambda: card.locator("img").get_attribute("src") not in (before, None))
