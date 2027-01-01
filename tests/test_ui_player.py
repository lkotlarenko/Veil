# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The controls over a video hide by themselves and by hand, and a click leaves no ring behind."""

from __future__ import annotations

from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]

expect = playwright.expect
DESKTOP = {"viewport": {"width": 1280, "height": 800}, "color_scheme": "light"}
PHONE = {
    "viewport": {"width": 320, "height": 640},
    "has_touch": True,
    "is_mobile": True,
    "color_scheme": "dark",
}
SIZES = pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
OPACITY = "e => Number(getComputedStyle(e).opacity)"
RING = """() => { const e = document.activeElement; const style = getComputedStyle(e);
  return e === document.body || e.matches('.stage-media') ? null : style.outlineStyle !== 'none' && parseFloat(style.outlineWidth) > 0; }"""


def play(open_page: OpenPage, size: dict[str, Any], *, pad: bool = False, letters: int = 100) -> Any:
    page = open_page("", **size)
    if pad:
        page.add_init_script(FAKE_PAD)
    page.evaluate(
        "textSize => localStorage.setItem('veil.prefs', JSON.stringify({ guideSeen: true, loop: true, muted: true, textSize }))",
        letters,
    )
    page.reload()
    page.evaluate("location.hash = '#/gallery'")
    page.get_by_role("searchbox").fill("beach")
    # On a very small screen, only one tile is drawn before the search has ended, too.
    page.get_by_role("button", name="beach").first.click()
    page.wait_for_function(
        "() => { const v = document.querySelector('.stage video'); return v && !v.paused && v.currentTime > 0; }"
    )
    return page


def shown(page: Any) -> bool:
    return bool(page.locator(".stage-bar.top").evaluate(OPACITY) > 0.9)


def wait_quiet(page: Any, seconds: float = 4.5) -> None:
    page.wait_for_function(
        "() => getComputedStyle(document.querySelector('.stage-bar.top')).opacity === '0'",
        timeout=seconds * 1000,
    )


@SIZES
def test_the_controls_hide_while_a_video_plays(open_page: OpenPage, size: dict[str, Any]) -> None:
    page = play(open_page, size)
    assert shown(page)
    wait_quiet(page)
    # A press on a button leaves the focus on it. That must not keep the controls there.
    if size is PHONE:
        page.touchscreen.tap(160, 300)
        page.get_by_role("button", name="Sound").tap()
    else:
        page.mouse.move(640, 790)  # The mouse finds them where they are.
        page.get_by_role("button", name="Sound").click()
        page.mouse.move(400, 320)
    assert shown(page)
    wait_quiet(page)


def test_they_stay_while_somebody_needs_them(open_page: OpenPage) -> None:
    page = play(open_page, DESKTOP)
    page.get_by_role("button", name="Sound").hover()
    page.wait_for_timeout(3600)
    assert shown(page), "the mouse is on them"
    page.keyboard.press("Tab")
    page.mouse.move(400, 300)
    page.keyboard.press("Tab")
    page.wait_for_timeout(3600)
    assert shown(page), "the keyboard is in them"
    page.get_by_role("button", name="Play or pause").click()
    page.mouse.move(400, 300)
    page.wait_for_timeout(3600)
    assert shown(page), "the video waits"


@SIZES
def test_the_controls_can_be_put_away(open_page: OpenPage, size: dict[str, Any]) -> None:
    page = play(open_page, size)
    bar, back = page.locator(".stage-bar.top"), page.get_by_role("button", name="Show controls")
    page.get_by_role("button", name="Hide controls").click()
    expect(bar).to_be_hidden()
    expect(back).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    if size is DESKTOP:
        page.mouse.move(300, 300)
        page.mouse.move(500, 300)
        expect(bar).to_be_hidden()  # They only come back when somebody asks for them.
    back.click()
    expect(bar).to_be_visible()
    page.get_by_role("button", name="Hide controls").click()
    # The video itself brings them back, and goes on.
    if size is PHONE:
        page.touchscreen.tap(160, 250)
    else:
        page.mouse.click(400, 300)
    expect(bar).to_be_visible()
    assert page.evaluate("document.querySelector('.stage video').paused") is False


# --- A finger ---


class Finger:
    """Real touches, as the browser gets them from the screen of a phone."""

    def __init__(self, page: Any) -> None:
        self.wire = page.context.new_cdp_session(page)

    def _send(self, kind: str, *points: tuple[float, float]) -> None:
        self.wire.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [{"x": x, "y": y} for x, y in points]})  # fmt: skip

    def down(self, x: float, y: float) -> None:
        self._send("touchStart", (x, y))

    def move(self, x: float, y: float) -> None:
        self._send("touchMove", (x, y))

    def up(self) -> None:
        self._send("touchEnd")

    def tap(self, x: float, y: float) -> None:
        self.down(x, y)
        self.up()


QUIET = "() => document.querySelector('.stage').classList.contains('quiet')"


def stays(page: Any, quiet: bool, seconds: float = 0.6) -> None:
    """Nothing that comes after a touch, such as the click that browsers make of it, may turn this around."""
    page.wait_for_function(f"() => document.querySelector('.stage').classList.contains('quiet') === {str(quiet).lower()}")  # fmt: skip
    page.wait_for_timeout(seconds * 1000)
    assert page.evaluate(QUIET) is quiet


@pytest.mark.parametrize("used", [False, True], ids=["fresh", "after a button"])
def test_a_tap_hides_the_controls_and_the_next_one_shows_them(open_page: OpenPage, used: bool) -> None:
    page = play(open_page, PHONE)
    finger = Finger(page)
    if used:  # Then the picture gets the focus from the button, which is one more reason to look.
        page.get_by_role("button", name="Sound").tap()
    for _ in range(2):
        finger.tap(160, 250)
        stays(page, True)
        finger.tap(160, 250)
        stays(page, False)
    assert page.evaluate("document.querySelector('.stage video').paused") is False
    page.wait_for_function(QUIET, timeout=3_500)  # And by themselves, soon after the last touch.


def test_buttons_and_the_timeline_work_with_a_finger(open_page: OpenPage) -> None:
    page = play(open_page, PHONE)
    finger = Finger(page)
    page.get_by_role("button", name="Play or pause").tap()
    page.wait_for_function("document.querySelector('.stage video').paused")
    page.wait_for_timeout(3_200)
    assert page.evaluate(QUIET) is False, "a video that waits keeps its controls"
    page.get_by_role("button", name="Play or pause").tap()
    page.wait_for_function("!document.querySelector('.stage video').paused")
    box = page.get_by_role("slider", name="Position", exact=True).bounding_box()
    middle = box["y"] + box["height"] / 2
    finger.down(box["x"] + box["width"] * 0.2, middle)
    for step in range(10):  # Longer than the controls stay by themselves.
        finger.move(box["x"] + box["width"] * (0.2 + step * 0.04), middle)
        page.wait_for_timeout(350)
        assert page.evaluate(QUIET) is False, "someone holds the handle"
    finger.up()
    page.wait_for_function(QUIET, timeout=3_500)


def test_two_taps_zoom_and_leave_the_controls_as_they_were(open_page: OpenPage) -> None:
    page = play(open_page, PHONE)
    finger = Finger(page)
    finger.tap(160, 250)
    stays(page, True)
    for zoomed in (True, False):
        finger.tap(160, 250)
        finger.tap(160, 250)
        page.wait_for_function(f"() => !!document.querySelector('.stage video').style.transform === {str(zoomed).lower()}")  # fmt: skip
        stays(page, True)


INSIDE = """() => [...document.querySelectorAll('.stage-bar :is(button, a, input, p, span)')].filter(e => e.checkVisibility()).filter(e => {
  const { left, right, top, bottom, width } = e.getBoundingClientRect(); return left < 0 || top < 0 || right > innerWidth + 1 || bottom > innerHeight + 1 || width < 8;
}).map(e => e.getAttribute('aria-label') || e.textContent)"""


def test_a_ring_goes_when_the_hand_goes_to_the_mouse(open_page: OpenPage) -> None:
    """Browsers keep the ring of the last key until something else has the focus."""
    page = open_page("#/", **DESKTOP)
    expect(page.locator(".addon-card").first).to_be_visible()
    card = page.locator(".addon-card").first
    page.keyboard.press("Tab")
    card.focus()
    for kind, ring in (("keyboard", "solid"), ("mouse", "none"), ("gamepad", "solid"), ("touch", "none")):
        page.evaluate("kind => { document.documentElement.dataset.input = kind; }", kind)
        expect(card).to_have_css("outline-style", ring)


@pytest.mark.parametrize("size", [320, 375, 768])
@pytest.mark.parametrize("letters", [100, 150])
def test_no_control_is_cut_off(open_page: OpenPage, size: int, letters: int) -> None:
    page = play(open_page, {**PHONE, "viewport": {"width": size, "height": 640}}, letters=letters)
    page.keyboard.press("Tab")
    assert page.evaluate(INSIDE) == []
    assert page.evaluate(CHECK_DESIGN) == []


def test_keys_and_gamepad_put_them_away_as_well(open_page: OpenPage) -> None:
    page = play(open_page, DESKTOP, pad=True)
    bar = page.locator(".stage-bar.top")
    page.keyboard.press("h")
    expect(bar).to_be_hidden()
    page.keyboard.press("h")
    expect(bar).to_be_visible()
    pad = Pad(page)
    pad.press("START")
    expect(bar).to_be_hidden()
    pad.press("DOWN")
    expect(page.get_by_role("button", name="Play or pause")).to_be_focused()
    assert page.evaluate(RING) is True
    expect(bar).to_be_visible()


# --- Rings ---

PRESSABLE = 'main :is(button, summary, a[href^="#"], input[type=checkbox], input[type=range], select), nav :is(a, button)'


@pytest.mark.parametrize(
    "place", ["", "settings/appearance", "settings/addons", "gallery", "cards", "tunes", "math", "converter"]
)
@SIZES
def test_a_click_leaves_no_ring_but_a_key_shows_it(
    open_page: OpenPage, size: dict[str, Any], place: str
) -> None:
    page = open_page(f"#/{place}", **size)
    page.wait_for_load_state("networkidle")
    assert (
        page.evaluate(
            "getComputedStyle(document.querySelector('main') || document.body).webkitTapHighlightColor"
        )
        == "rgba(0, 0, 0, 0)"
    )
    found = page.locator(PRESSABLE)
    for number in range(min(found.count(), 25)):
        item = found.nth(number)
        if not item.is_visible() or not item.is_enabled():
            continue
        # The press alone gives the focus. What the click opens is not needed here.
        item.evaluate(
            "e => e.addEventListener('click', event => { event.preventDefault(); event.stopImmediatePropagation(); }, { capture: true, once: true })"
        )
        item.scroll_into_view_if_needed()
        box = item.bounding_box()
        if not box:
            continue
        spot = {"x": box["x"] + box["width"] / 2, "y": box["y"] + box["height"] / 2}
        if size is PHONE:
            page.touchscreen.tap(**spot)
        else:
            page.mouse.click(**spot)
        name = page.evaluate("document.activeElement.outerHTML.slice(0, 90)")
        writes = page.evaluate(
            "document.activeElement.matches('input:not([type=checkbox], [type=range], [type=radio]), textarea')"
        )
        assert page.evaluate(RING) in (None, False) or writes, name
    page.keyboard.press("Tab")
    page.keyboard.press("Tab")
    assert page.evaluate(RING) is True
