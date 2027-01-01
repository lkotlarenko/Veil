# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pictures that move, in a real browser: with a mouse, with fingers, with keys, and with nothing but a gamepad."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageDraw

from tests.animations import moving
from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.helpers import Browser, wait_for
from veil.app import Application

expect = playwright.expect
DESKTOP = {"viewport": {"width": 1280, "height": 800}}
SMALL_PHONE = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
COLOURS = ((230, 0, 0), (0, 160, 0), (0, 0, 230), (230, 200, 0), (180, 0, 180))
# A browser that cannot take pictures apart, like Safari, or one with an address that is not safe.
SHOTS = os.environ.get("SHOTS")  # A folder for pictures of the screens.
NO_DECODER = "delete globalThis.ImageDecoder;"
# Counts what a page waits for, so that nothing can hide.
COUNT_TIMERS = """(() => {
  const real = window.setTimeout; window.started = 0;
  window.setTimeout = (...all) => { window.started += 1; return real(...all); };
})();"""
MIDDLE = """canvas => { const pen = new OffscreenCanvas(1, 1).getContext('2d'); pen.drawImage(canvas, -canvas.width / 2, -canvas.height / 2); return [...pen.getImageData(0, 0, 1, 1).data]; }"""
API = "/api/addons/notes/"


def flags(count: int = 5, size: tuple[int, int] = (240, 160)) -> list[Image.Image]:
    """Each frame has a colour of its own, so that a test can see which one is shown."""
    frames = []
    for number in range(count):
        frame = Image.new("RGBA", size, (*COLOURS[number % 5], 255))
        ImageDraw.Draw(frame).rectangle((0, 0, 10 + number * 5, 10), fill=(255, 255, 255, 255))
        frames.append(frame)
    return frames


def drop(browser: Browser, name: str, data: bytes) -> None:
    sent = browser.send("POST", "/api/files/upload", data, {"Content-Type": "application/octet-stream", "X-Veil-Name": name})  # fmt: skip
    reply = browser.post("/api/files/keep", {"ref": sent.json["file"]["ref"], "keeper": "drop"})
    assert reply.status == 200, reply.json


def shows(canvas: Any, number: int) -> bool:
    colour = canvas.evaluate(MIDDLE)
    return all(abs(a - b) < 45 for a, b in zip(colour, COLOURS[number % 5], strict=False))


def view(page: Any, name: str = "flag.gif") -> Any:
    page.get_by_role("button", name=name).first.click()
    canvas = page.locator(".viewer canvas")
    expect(canvas).to_be_visible(timeout=20_000)
    expect(page.locator(".counter")).to_be_visible(timeout=20_000)  # Now there is something to see.
    return canvas


@pytest.mark.parametrize("engine", ["browser", "veil"])
@pytest.mark.parametrize("form", ["GIF", "WEBP", "PNG"])
def test_single_frames_with_keys_and_buttons(
    open_page: OpenPage, browser: Browser, form: str, engine: str
) -> None:
    name = f"flag.{form.lower()}"
    drop(browser, name, moving(form, flags(), [100] * 5))
    page = open_page()
    if engine == "veil":
        page.add_init_script(NO_DECODER)
    asked: list[str] = []
    page.on(
        "request", lambda request: asked.append(request.url) if "/animated/sheet" in request.url else None
    )
    page.goto(f"http://127.0.0.1:{browser.port}/#/drop")
    page.reload()
    canvas = view(page, name)
    expect(canvas).to_have_attribute("data-state", "paused")  # The tests ask for less motion.
    assert shows(canvas, 0) and bool(asked) == (engine == "veil")
    for key, expected in ((".", 1), (".", 2), (",", 1), (",", 0), (",", 4), (".", 0)):
        page.keyboard.press(key)
        expect(canvas).to_have_attribute("data-frame", str(expected))
        assert shows(canvas, expected)
    page.get_by_role("button", name="One frame forward").click()
    expect(page.locator(".counter")).to_have_text("2 / 5")
    page.get_by_role("button", name="One frame back").click()
    expect(page.locator(".counter")).to_have_text("1 / 5")
    speeds = [page.get_by_role("button", name="Speed").text_content()]
    for _ in range(5):
        page.get_by_role("button", name="Speed").click()
        speeds.append(page.get_by_role("button", name="Speed").text_content())
    assert speeds == ["1×", "1.5×", "2×", "0.25×", "0.5×", "1×"]
    assert page.evaluate(CHECK_DESIGN) == []


@pytest.mark.parametrize("engine", ["browser", "veil"])
def test_it_plays_and_nothing_runs_while_it_does_not(
    open_page: OpenPage, browser: Browser, engine: str
) -> None:
    drop(browser, "flag.gif", moving("GIF", flags(40), [60] * 40))
    page = open_page(reduced_motion="no-preference")
    page.add_init_script(COUNT_TIMERS + (NO_DECODER if engine == "veil" else ""))
    page.goto(f"http://127.0.0.1:{browser.port}/#/drop")
    page.reload()
    canvas = view(page)
    expect(canvas).to_have_attribute("data-state", "playing")
    wait_for(lambda: int(canvas.get_attribute("data-frame")) > 5, 10)
    page.keyboard.press("Space")
    expect(canvas).to_have_attribute("data-state", "paused")
    page.wait_for_timeout(3500)  # Until the bars would have gone.
    frame, before = canvas.get_attribute("data-frame"), page.evaluate("started")
    page.wait_for_timeout(700)
    assert canvas.get_attribute("data-frame") == frame and page.evaluate("started") == before
    page.keyboard.press("Space")
    wait_for(lambda: canvas.get_attribute("data-frame") != frame, 5)
    # Another tab hides the page. Then it waits, too.
    page.evaluate(
        "() => { Object.defineProperty(document, 'hidden', { value: true, configurable: true }); document.dispatchEvent(new Event('visibilitychange')); }"
    )
    page.wait_for_timeout(200)
    frame = canvas.get_attribute("data-frame")
    page.wait_for_timeout(400)
    assert canvas.get_attribute("data-frame") == frame
    page.evaluate("() => { delete document.hidden; document.dispatchEvent(new Event('visibilitychange')); }")
    wait_for(lambda: canvas.get_attribute("data-frame") != frame, 5)
    page.keyboard.press("Escape")
    expect(page.locator(".viewer")).to_have_count(0)


def test_the_speed_and_the_end(open_page: OpenPage, browser: Browser) -> None:
    drop(browser, "flag.gif", moving("GIF", flags(), [200] * 5, plays=1))
    page = open_page("#/drop")
    canvas = view(page)
    loop = page.get_by_role("group", name="Moving picture").get_by_role("button", name="Repeat")
    expect(loop).to_have_attribute("aria-pressed", "false")  # As its maker wanted it.
    start = "canvas => new Promise(done => { const from = performance.now(); const watch = new MutationObserver(() => { if (canvas.dataset.state === 'paused') { watch.disconnect(); done([performance.now() - from, canvas.dataset.frame]); } }); document.querySelector('.player-row [aria-label=Play]').click(); watch.observe(canvas, { attributes: true }); })"
    for speed, least, most in ((1, 900, 1900), (2, 420, 1100)):
        while page.get_by_role("button", name="Speed").text_content() != f"{speed}×":
            page.get_by_role("button", name="Speed").click()
        length, frame = canvas.evaluate(start)
        assert frame == "4" and least < length < most, (speed, length)
    loop.click()
    page.keyboard.press("Escape")


def test_less_motion_can_be_chosen_while_it_plays(open_page: OpenPage, browser: Browser) -> None:
    drop(browser, "flag.gif", moving("GIF", flags(), [100] * 5))
    page = open_page("#/drop", reduced_motion="no-preference")
    canvas = view(page)
    expect(canvas).to_have_attribute("data-state", "playing")
    page.emulate_media(reduced_motion="reduce")
    expect(canvas).to_have_attribute("data-state", "paused")


def test_less_motion_counts_before_the_first_frame_is_there(open_page: OpenPage, browser: Browser) -> None:
    drop(browser, "flag.gif", moving("GIF", flags(), [100] * 5))
    page = open_page(reduced_motion="no-preference")
    page.add_init_script(NO_DECODER)
    held: list[Any] = []
    page.route("**/api/animated/sheet*", held.append)
    page.goto(f"http://127.0.0.1:{browser.port}/#/drop")
    page.reload()
    page.get_by_role("button", name="flag.gif").first.click()
    wait_for(lambda: page.wait_for_timeout(20) or bool(held))
    page.emulate_media(reduced_motion="reduce")
    page.wait_for_function("() => matchMedia('(prefers-reduced-motion: reduce)').matches")
    for route in held:
        route.continue_()
    expect(page.locator(".counter")).to_be_visible(timeout=20_000)
    page.wait_for_timeout(300)
    expect(page.locator(".viewer canvas")).to_have_attribute("data-state", "paused")


def test_a_pause_counts_while_a_frame_is_still_on_its_way(open_page: OpenPage, browser: Browser) -> None:
    drop(browser, "flag.gif", moving("GIF", flags(40), [60] * 40))
    page = open_page(reduced_motion="no-preference")
    page.add_init_script(NO_DECODER)
    held: list[Any] = []
    page.route(
        "**/api/animated/sheet*",
        lambda route: held.append(route) if "number=1" in route.request.url else route.continue_(),
    )
    page.goto(f"http://127.0.0.1:{browser.port}/#/drop")
    page.reload()
    canvas = view(page)
    wait_for(lambda: held and canvas.get_attribute("data-frame") == "23", 20)
    page.wait_for_timeout(300)  # Now the player waits for the next sheet.
    page.keyboard.press("Space")
    expect(canvas).to_have_attribute("data-state", "paused")
    held[0].continue_()
    page.wait_for_timeout(1200)
    assert canvas.get_attribute("data-frame") == "24", held  # It came, and nothing after it.


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_a_small_phone(open_page: OpenPage, browser: Browser, theme: str, tmp_path: Path) -> None:
    drop(browser, "flag.gif", moving("GIF", flags(1200, (24, 16)), [100] * 1200))
    page = open_page("#/drop", color_scheme=theme, **SMALL_PHONE)
    canvas = view(page)
    page.get_by_role("button", name="Play", exact=True).tap()
    expect(canvas).to_have_attribute("data-state", "playing")
    page.get_by_role("button", name="Pause", exact=True).tap()
    expect(canvas).to_have_attribute("data-state", "paused")
    row = page.locator(".player-row").bounding_box()
    assert row["x"] >= 0 and row["x"] + row["width"] <= 320 and row["height"] < 60
    assert page.evaluate(CHECK_DESIGN) == []


def test_only_a_gamepad(open_page: OpenPage, browser: Browser) -> None:
    drop(browser, "flag.gif", moving("GIF", flags(), [100] * 5))
    page = open_page("#/drop")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.get_by_role("button", name="flag.gif").first).to_be_visible()
    pad = Pad(page)
    pad.walk_to("Open flag.gif")
    pad.press("A")
    canvas = page.locator(".viewer canvas")
    expect(canvas).to_be_visible(timeout=20_000)
    pad.press("A")
    expect(canvas).to_have_attribute("data-state", "playing")
    pad.press("A")
    expect(canvas).to_have_attribute("data-state", "paused")
    pad.press("DOWN")
    assert pad.focused() == "Play"
    before = int(canvas.get_attribute("data-frame"))
    pad.press("RIGHT")
    assert pad.focused() == "One frame forward"
    pad.press("A", "A")
    expect(canvas).to_have_attribute("data-frame", str((before + 2) % 5))
    pad.press("RIGHT", "A")
    expect(page.get_by_role("button", name="Speed")).to_have_text("1.5×")
    pad.press("UP", "B")
    expect(page.locator(".viewer")).to_have_count(0)


def test_still_pictures_look_as_before(open_page: OpenPage, browser: Browser) -> None:
    drop(browser, "still.gif", moving("GIF", flags(1), [100]))
    page = open_page("#/drop")
    page.get_by_role("button", name="still.gif").first.click()
    expect(page.locator(".viewer img")).to_be_visible()
    expect(page.locator(".player-row")).to_have_count(0)
    page.keyboard.press("Space")
    expect(page.get_by_text("Slideshow: every")).to_be_visible()


def test_a_browser_plays_it_itself_if_nothing_else_works(open_page: OpenPage, browser: Browser) -> None:
    drop(browser, "flag.gif", moving("GIF", flags(), [100] * 5))
    page = open_page("#/drop", expect="Failed to load resource")
    page.evaluate(NO_DECODER)
    page.route("**/api/animated/sheet**", lambda route: route.fulfill(status=404, body="{}"))
    page.get_by_role("button", name="flag.gif").first.click()
    expect(page.locator(".viewer img")).to_be_visible(timeout=20_000)
    expect(page.locator(".player-row")).to_have_count(0)


@pytest.mark.parametrize("motion", ["reduce", "no-preference"])
def test_a_moving_picture_in_a_note(open_page: OpenPage, browser: Browser, motion: str) -> None:
    data = moving("GIF", flags(), [100] * 5)
    reply = browser.send(
        "POST", f"{API}picture?name=Flag.gif&share=1", data, {"Content-Type": "application/octet-stream"}
    )
    image = reply.json["picture"]
    page = open_page(
        "#/notes", reduced_motion=motion, permissions=["clipboard-read", "clipboard-write"], **SMALL_PHONE
    )
    shown = page.locator(".notes-moving img")
    still, plays = f"{image['full']}?small=1", image["full"]
    expect(shown).to_have_attribute("src", still if motion == "reduce" else plays)
    expect(page.locator(".notes-clip")).to_contain_text("Moving picture, 240 × 160")
    page.get_by_role("button", name="Play Flag" if motion == "reduce" else "Pause Flag").tap()
    expect(shown).to_have_attribute("src", plays if motion == "reduce" else still)
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="Copy: Flag").tap()
    expect(page.get_by_text("The first picture was copied.")).to_be_visible()
    page.get_by_role("button", name="Show Flag in full size").tap()
    expect(page.locator(".viewer canvas")).to_be_visible(timeout=20_000)
    expect(page.locator(".counter")).to_contain_text("/ 5")


@pytest.mark.parametrize("size", [DESKTOP, SMALL_PHONE])
def test_the_converter_asks_for_moving_pictures_by_themselves(
    open_page: OpenPage, filled: Application, browser: Browser, tmp_path: Path, size: dict[str, Any]
) -> None:
    (tmp_path / "media" / "aa flag.gif").write_bytes(moving("GIF", flags(), [100] * 5))
    filled.addons.addons["gallery"].index.scan(lambda: None, lambda seen: None)  # type: ignore[attr-defined]
    items = browser.get("/api/files?source=gallery&search=aa+flag&limit=5").json["items"]
    page = open_page("#/gallery", **size)
    page.get_by_role("searchbox").fill("aa flag")
    page.get_by_role("button", name="Select", exact=True).click()
    page.get_by_role("button", name="aa flag").click()
    page.get_by_role("button", name="Use in another tool").click()
    page.get_by_role("dialog").get_by_role("button", name="Change the format").click()
    group = page.get_by_role("group", name="Moving pictures become")
    expect(group).to_be_visible(timeout=20_000)
    expect(page.get_by_role("group", name="Pictures become", exact=True)).to_have_count(0)
    expect(group.get_by_role("button", name=re.compile("^WebP"))).to_have_attribute("aria-pressed", "true")
    group.get_by_role("button", name=re.compile("^GIF")).click()
    expect(page.get_by_role("group", name="Dithering")).to_be_visible()
    page.get_by_role("group", name="Longer side").get_by_role("button", name="320 px").click()
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="Convert", exact=True).click()
    expect(page.get_by_role("link", name="Download").or_(page.get_by_text("Saved")).first).to_be_visible(
        timeout=20_000
    )
    assert len(items) == 1


def test_this_device_offers_moving_pictures(open_page: OpenPage) -> None:
    page = open_page("#/converter")
    accepted = page.locator("input[type=file]").first.get_attribute("accept") or ""
    assert {".gif", ".apng", ".webp"} <= set(accepted.split(","))
    kinds = page.evaluate(
        "async () => { const { kindOf } = await import('/kit/kinds.js'); return ['a.gif', 'b.APNG'].map(kindOf); }"
    )
    assert kinds == ["image", "image"]


@pytest.mark.parametrize(
    "prefs",
    [{"textSize": 150}, {"contrast": "high"}, {"theme": "light", "textSize": 130, "strongFocus": True}],
)
def test_the_player_with_every_help_for_the_eyes(
    open_page: OpenPage, browser: Browser, prefs: dict[str, Any]
) -> None:
    drop(browser, "flag.gif", moving("GIF", flags(120), [100] * 120))
    page = open_page("#/drop", **SMALL_PHONE)
    page.evaluate(
        "prefs => localStorage.setItem('veil.prefs', JSON.stringify({ guideSeen: true, ...prefs }))", prefs
    )
    page.reload()
    view(page)
    page.keyboard.press(",")
    expect(page.locator(".counter")).to_have_text("120 / 120")
    assert page.evaluate(CHECK_DESIGN) == []
    for item in page.locator(".player-row > *").all():
        box = item.bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= 320, item.text_content()
    if SHOTS:
        page.screenshot(path=f"{SHOTS}/eyes-{'-'.join(map(str, prefs.values()))}.png")


def test_still_pictures_can_become_webp(open_page: OpenPage) -> None:
    page = open_page("#/converter")
    page.locator("input[type=file]").first.set_input_files(
        [{"name": "still.png", "mimeType": "image/png", "buffer": moving("PNG", flags(1), [100])}]
    )
    group = page.get_by_role("group", name="Pictures become", exact=True)
    group.get_by_role("button", name=re.compile("^WebP")).click()
    expect(page.get_by_role("group", name="Longer side")).to_have_count(0)
    page.get_by_role("button", name="Convert", exact=True).click()
    expect(page.get_by_role("heading", name="Finished")).to_be_visible(timeout=20_000)


@pytest.mark.skipif(not SHOTS, reason="Only for looking at the screens")
@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [DESKTOP, SMALL_PHONE], ids=["desktop", "small"])
def test_pictures_of_the_screens(
    open_page: OpenPage, browser: Browser, theme: str, size: dict[str, Any], request: pytest.FixtureRequest
) -> None:
    name = f"{SHOTS}/{request.node.callspec.id}"
    drop(browser, "flag.gif", moving("GIF", flags(), [100] * 5))
    page = open_page("#/drop", color_scheme=theme, **size)
    view(page)
    page.get_by_role("button", name="One frame forward").focus()
    page.screenshot(path=f"{name}-viewer.png")
    page.keyboard.press("Escape")
    browser.send(
        "POST",
        f"{API}picture?name=Flag.gif&share=1",
        moving("GIF", flags(), [100] * 5),
        {"Content-Type": "application/octet-stream"},
    )
    page.goto(f"http://127.0.0.1:{browser.port}/#/notes")
    expect(page.locator(".notes-moving img")).to_be_visible()
    page.wait_for_timeout(400)
    page.screenshot(path=f"{name}-notes.png", full_page=True)
    page.goto(f"http://127.0.0.1:{browser.port}/#/converter")
    page.locator("input[type=file]").first.set_input_files(
        [{"name": "flag.gif", "mimeType": "image/gif", "buffer": moving("GIF", flags(), [100] * 5)}]
    )
    page.get_by_role("group", name="Moving pictures become").get_by_role(
        "button", name=re.compile("^GIF")
    ).click()
    page.screenshot(path=f"{name}-converter.png", full_page=True)
