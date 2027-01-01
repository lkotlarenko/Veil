# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Everything the tests in a real browser need: example files, sites and a page."""

from __future__ import annotations

import base64
import importlib.util
import os
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tests.files import picture
from tests.geometry import CHECK_ALIGNMENT
from tests.helpers import Answer, Browser, FakeWeb, Seen, open_api_page, wait_for
from veil.app import Application

REQUIRED = bool(os.environ.get("VEIL_REQUIRE_BROWSER"))  # CI must not skip these tests.
if REQUIRED or importlib.util.find_spec("playwright"):
    import playwright.sync_api as playwright  # type: ignore[import-not-found,unused-ignore]

    playwright.expect.set_options(timeout=10_000)  # Computers that run many tests at once are slow.
else:
    # Files with other tests can still be read. The ones without other tests are left out, see conftest.py.
    playwright = SimpleNamespace(expect=None, Error=Exception)  # type: ignore[assignment,unused-ignore]

PICTURES = 60
RECORD_VIDEO = """async () => {
  const canvas = document.createElement('canvas');
  canvas.width = 160; canvas.height = 90;
  const context = canvas.getContext('2d');
  const recorder = new MediaRecorder(canvas.captureStream(20), { mimeType: 'video/webm' });
  const parts = [];
  recorder.ondataavailable = event => parts.push(event.data);
  const stopped = new Promise(resolve => { recorder.onstop = resolve; });
  recorder.start();
  for (let n = 0; n < 20; n += 1) {
    context.fillStyle = `hsl(${n * 18} 60% 50%)`;
    context.fillRect(0, 0, 160, 90);
    await new Promise(resolve => setTimeout(resolve, 40));
  }
  recorder.stop();
  await stopped;
  const bytes = new Uint8Array(await new Blob(parts).arrayBuffer());
  return btoa(String.fromCharCode(...bytes));
}"""


@pytest.fixture(scope="session")
def chromium() -> Iterator[Any]:
    if playwright.expect is None:
        pytest.skip("Playwright is not installed.")
    if sys.platform == "linux":  # The same letters on every computer.
        os.environ.setdefault("FONTCONFIG_FILE", str(Path(__file__).with_name("fonts.conf")))
    with playwright.sync_playwright() as engine:
        try:
            browser = engine.chromium.launch()
        except playwright.Error as exc:
            if REQUIRED:
                raise
            pytest.skip(f"No browser is installed for these tests: {str(exc).splitlines()[0]}")
        yield browser
        browser.close()


@pytest.fixture(scope="session")
def video(chromium: Any) -> bytes:
    page = chromium.new_page()
    try:
        return base64.b64decode(page.evaluate(RECORD_VIDEO))
    finally:
        page.close()


@pytest.fixture
def filled(veil: Application, web: FakeWeb, tmp_path: Path, video: bytes) -> Application:
    """Veil with a folder of pictures and a source with posts."""
    media = tmp_path / "media"
    (media / "holiday").mkdir(parents=True)
    for number in range(PICTURES):
        path = media / f"picture {number:03}.png"
        path.write_bytes(picture(number))
        os.utime(path, (1_700_000_000 - number, 1_700_000_000 - number))
    (media / "holiday" / "beach.webm").write_bytes(video)
    (media / "holiday" / "broken.jpg").write_bytes(b"not a picture")
    for path in (media / "holiday").iterdir():
        os.utime(path, (1_600_000_000, 1_600_000_000))
    veil.addons.addons["gallery"].context.settings.set("folders", [str(media)])

    def answer(seen: Seen) -> Answer:
        if "/index.php" in seen.path:
            total = 0 if "nothing" in seen.path else 45
            return Answer(headers={"Content-Type": "text/xml"}, body=open_api_page(seen.path, total))
        return Answer(headers={"Content-Type": "image/png"}, body=picture(sum(seen.path.encode())))

    web.pages["open.example"] = answer
    return veil


OpenPage = Callable[..., Any]


@pytest.fixture
def open_page(chromium: Any, filled: Application, browser: Browser) -> Iterator[OpenPage]:
    """Open logged-in pages. The test fails if one of them reports a problem, unless it is about blocked attacks."""
    contexts: list[Any] = []
    problems: list[str] = []

    def start(
        place: str = "",
        *,
        login: bool = True,
        expect: str = "",
        attacks: bool = False,
        own_picker: bool = False,
        **options: Any,
    ) -> Any:
        context = chromium.new_context(
            **{"viewport": {"width": 1280, "height": 800}, "reduced_motion": "reduce", **options}
        )
        contexts.append(context)
        context.set_default_timeout(8000)
        if login:
            name, _, value = browser.cookie.partition("=")
            context.add_cookies([{"name": name, "value": value, "url": f"http://127.0.0.1:{browser.port}"}])
        if not own_picker:  # The tests hand files to the older window, which every browser has.
            context.add_init_script("window.showOpenFilePicker = undefined")
        page = context.new_page()

        def note(text: str) -> None:
            # The rule for frames that not every browser knows yet, see ``frame_policy``.
            unknown_rule = text.startswith("Unrecognized Content-Security-Policy directive 'webrtc'.")
            if not unknown_rule and not attacks and (not expect or expect not in text):
                problems.append(text)

        def console(item: Any) -> None:
            # A picture without a preview is an answer like any other, but browsers report it.
            if item.type in {"error", "warning"} and "/gallery/tile/" not in item.location["url"]:
                note(f"{item.text} {item.location['url']}")

        page.on("console", console)
        page.on("pageerror", lambda error: note(str(error)))
        page.goto(f"http://127.0.0.1:{browser.port}/{place}")
        return page

    yield start
    for context in contexts:
        context.close()
    assert not problems, "\n".join(problems)


# Replaces the gamepads of the browser with one that the test controls.
FAKE_PAD = """(() => {
  const pad = { id: 'Xbox Wireless Controller (Vendor: 045e)', index: 0, connected: true, mapping: 'standard',
    axes: [0, 0, 0, 0], buttons: Array.from({ length: 17 }, () => ({ pressed: false, value: 0 })) };
  window.padReads = 0;
  navigator.getGamepads = () => { window.padReads += 1; return [pad]; };
  window.testPad = pad;
})()"""
PAD = {
    "A": 0, "B": 1, "X": 2, "Y": 3, "LB": 4, "RB": 5, "LT": 6, "RT": 7, "SELECT": 8, "START": 9, "L3": 10, "R3": 11,
    "UP": 12, "DOWN": 13, "LEFT": 14, "RIGHT": 15, "HOME": 16,
}  # fmt: skip
TWO_FRAMES = "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))"

STEER = """([x, y]) => new Promise(done => {
  let tries = 0;
  const step = () => {
    const [left, top = 0] = (document.querySelector('.pad-pointer:popover-open')?.style.translate || 'x').split(' ').map(parseFloat);
    const [dx, dy] = [x - left, y - top]; const far = Math.hypot(dx, dy);
    tries += 1;
    if (far < 3 || Number.isNaN(far) || tries > 400) { testPad.axes = [testPad.axes[0], testPad.axes[1], 0, 0]; requestAnimationFrame(() => done(far < 3)); return; }
    const strength = Math.min(1, 0.4 + far / 400);
    testPad.axes = [testPad.axes[0], testPad.axes[1], dx / far * strength, dy / far * strength];
    requestAnimationFrame(step);
  };
  step();
})"""


class Pad:
    """Presses buttons of the fake gamepad."""

    def __init__(self, page: Any) -> None:
        self.page = page
        # Veil loads what reads gamepads only when there is one. A button that is pressed earlier does nothing.
        page.wait_for_function("() => window.padReads > 3")
        page.evaluate(TWO_FRAMES)

    def press(self, *names: str) -> None:
        for name in names:
            for state in ("true", "false"):
                self.page.evaluate(
                    f"() => {{ testPad.buttons[{PAD[name]}] = {{ pressed: {state}, value: {int(state == 'true')} }}; }}"
                )
                self.page.evaluate(TWO_FRAMES)

    def hold(self, name: str, *, down: bool = True) -> None:
        """Press a button and keep it, or let it go."""
        state = "{ pressed: true, value: 1 }" if down else "{ pressed: false, value: 0 }"
        self.page.evaluate(f"() => {{ testPad.buttons[{PAD[name]}] = {state}; }}")
        self.page.evaluate(TWO_FRAMES)

    def stick(self, left: tuple[float, float] = (0, 0), right: tuple[float, float] = (0, 0)) -> None:
        self.page.evaluate("axes => { testPad.axes = axes; }", [*left, *right])
        self.page.evaluate(TWO_FRAMES)

    def point_at(self, target: Any, part: tuple[float, float] = (0.5, 0.5)) -> None:
        """Steer the pointer to something with the right stick, like a person who watches it."""
        box = target.bounding_box()
        assert box, "There is nothing to point at."
        place = [box["x"] + box["width"] * part[0], box["y"] + box["height"] * part[1]]
        arrived = self.page.evaluate(STEER, place)
        assert arrived, f"The pointer does not get to {place}."

    def focused(self) -> str:
        """Return the name of the focused element."""
        name = self.page.evaluate(
            "() => { const e = document.activeElement; return e === document.body ? 'nothing' : e.getAttribute('aria-label') || e.textContent"
            " || e.placeholder || e.labels?.[0]?.textContent || e.tagName; }"
        )
        return str(name)

    def _along(self, name: str, way: str, *, inside: bool = False) -> bool:
        """Walk in one direction until the element or the end is there, or the end of the region like the bar."""
        leaves = """() => { const [a, b] = [window.before, document.activeElement].map(e => e.closest('[data-region]'));
          if (a !== b) window.before.focus({ preventScroll: true }); return a !== b; }"""
        for _ in range(50):
            if name in self.focused():
                return True
            if not self._step(way) or (inside and self.page.evaluate(leaves)):
                break
        return name in self.focused()

    def _step(self, way: str) -> bool:
        self.page.evaluate("() => { window.before = document.activeElement; }")
        self.press(way)
        return bool(self.page.evaluate("() => window.before !== document.activeElement"))

    def go_to(self, name: str, ways: tuple[str, ...] = ("DOWN", "RIGHT", "LEFT", "UP")) -> None:
        """Walk with the direction buttons until the element has the focus, like a person who looks for it."""
        if any(self._along(name, way) for way in ways):
            return
        self._along(name, "RIGHT")  # Out of the bar, and to the top.
        self._along(name, "UP", inside=True)
        for _ in range(50):  # Then row by row.
            if self._along(name, "RIGHT", inside=True) or self._along(name, "LEFT", inside=True):
                return
            if not self._step("DOWN"):
                break
        raise AssertionError(f"{name!r} cannot be reached. The focus is on {self.focused()!r}.")

    def walk_to(self, name: str) -> None:
        """Walk towards a button like a person who sees it: first to its row, then along the row."""
        find = """name => {
          const box = document.activeElement.getBoundingClientRect();
          const scope = [...document.querySelectorAll('dialog[open]')].at(-1) || document.querySelector('main');
          const seen = kind => [...scope.querySelectorAll(kind)].filter(item => item.checkVisibility());
          const target = seen('button').find(item => [item.textContent.trim(), item.getAttribute('aria-label')].includes(name))
            || seen('button').find(item => item.textContent.includes(name))
            || seen('a[href], input, summary').find(item => [item.textContent.trim(), item.getAttribute('aria-label'), item.labels?.[0]?.textContent].includes(name));
          if (target === document.activeElement) return '';
          if (!target) return 'WAIT';
          const to = target.getBoundingClientRect(); const y = to.y + to.height / 2;
          const gap = 6; // Between two rows, both are near enough to go on along the row.
          return y < box.top - gap ? 'UP' : y > box.bottom + gap ? 'DOWN' : to.x < box.x ? 'LEFT' : 'RIGHT';
        }"""
        # Somebody who does not see the button yet waits for it.
        wait_for(lambda: self.page.evaluate(find, name) != "WAIT", 15)
        for _ in range(80):  # The list of all addons is long.
            way = self.page.evaluate(find, name)
            if not way:
                return
            self.press(way)
        raise AssertionError(f"{name!r} cannot be reached. The focus is on {self.focused()!r}.")

    def type(self, text: str) -> None:
        """Type with the on-screen keyboard, only by moving and pressing."""
        # The first time, it has to be loaded.
        self.page.locator(".key:visible").first.wait_for()
        for char in text:
            if char == " ":
                self.press("Y")
                continue
            layer = "Accents" if not char.isascii() else "Signs" if not char.isalnum() else ""
            if layer:
                self.key(layer)
            if char.isupper():
                self.key("Capital letters")
            self.key(char)
            if layer:
                self.key(layer)

    def key(self, name: str) -> None:
        find = """name => {
          const box = element => { const r = element.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; };
          const target = [...document.querySelectorAll('.key')].find(key => key.dataset.key === name);
          const [x, y] = box(target); const [ax, ay] = box(document.activeElement);
          if (target === document.activeElement) return '';
          return Math.abs(y - ay) > 10 ? (y > ay ? 'DOWN' : 'UP') : (x > ax ? 'RIGHT' : 'LEFT');
        }"""
        for _ in range(80):  # The list of all addons is long.
            way = self.page.evaluate(find, name)
            if not way:
                self.press("A")
                return
            self.press(way)
        raise AssertionError(f"The key {name!r} cannot be reached.")


# Finds text that is too small or too pale, and buttons that are too small to touch.
CHECK_COLOURS_AND_SIZES = """() => {
  const problems = [];
  const parse = text => { const n = text.match(/[\\d.]+/g).map(Number); return n.length < 4 ? [...n, 1] : n; };
  const over = (top, below) => [0, 1, 2].map(i => top[i] * top[3] + below[i] * (1 - top[3])).concat(1);
  const light = c => { const [r, g, b] = c.map(v => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const behind = element => {
    const layers = [];
    for (let e = element; e; e = e.parentElement) { const c = parse(getComputedStyle(e).backgroundColor); if (c[3]) layers.push(c); if (c[3] === 1) break; }
    return layers.reverse().reduce((below, top) => over(top, below), [255, 255, 255, 1]);
  };
  const scope = [...document.querySelectorAll('dialog[open]')].at(-1) || document.body;
  const visible = e => e.checkVisibility({ visibilityProperty: true, opacityProperty: true }) && e.getBoundingClientRect().width > 1;
  const texts = document.createTreeWalker(scope, NodeFilter.SHOW_TEXT);
  while (texts.nextNode()) {
    const element = texts.currentNode.parentElement; const text = texts.currentNode.textContent.trim();
    if (!text || !visible(element) || element.closest('noscript, :disabled, .tile, option')) continue;
    const style = getComputedStyle(element);
    // Text inside of a drawing grows and shrinks with it.
    const size = parseFloat(style.fontSize) * (element instanceof SVGGraphicsElement ? element.getScreenCTM().a : 1);
    if (size < 12) problems.push(`small text: ${text}`);
    const back = behind(element); const [a, b] = [light(over(parse(style.color), back)), light(back)].sort((x, y) => y - x);
    const ratio = (a + 0.05) / (b + 0.05);
    if (ratio < 4.5) problems.push(`contrast ${ratio.toFixed(2)}: ${text}`);
  }
  for (const element of scope.querySelectorAll('button, a[href], input, textarea, summary')) {
    if (!visible(element) || element.closest('p') || element.matches('.skip')) continue;
    // Pressing the words of a switch works, too.
    const box = ((element.matches('[role=switch]') && element.closest('label')) || element.closest('.switch') || element).getBoundingClientRect();
    if (box.height < 43.5 || (box.width < 43.5 && !element.matches('.key'))) problems.push(`small target ${Math.round(box.width)}x${Math.round(box.height)}: ${element.getAttribute('aria-label') || element.textContent}`);
  }
  for (const element of scope.querySelectorAll('button, .nav-item, .addon-card, h1, h2, h3, p, label')) if (visible(element) && element.clientWidth && getComputedStyle(element).textOverflow !== 'ellipsis' && element.scrollWidth > element.clientWidth + 1) problems.push(`text wider than its place: ${element.textContent}`);
  // Phones zoom out if a page is too wide, and then say that everything fits.
  const room = Math.min(innerWidth, screen.width);
  if (document.documentElement.scrollWidth > room + 1) problems.push(`wider than the screen by ${document.documentElement.scrollWidth - room}`);
  return problems;
}"""
# Everything together. The tests use it for every page and dialog that they open.
CHECK_DESIGN = f"() => [...({CHECK_COLOURS_AND_SIZES})(), ...({CHECK_ALIGNMENT})()]"


class SlowAnswer:
    """Holds back the first answer to a question, which already says what was true before."""

    def __init__(self, page: Any, address: str) -> None:
        self._page = page
        self._held: list[tuple[Any, Any]] = []
        page.route(address, self._answer)

    def _answer(self, route: Any) -> None:
        if self._held:
            route.continue_()
        else:
            self._held.append((route, route.fetch()))

    def wait(self) -> None:
        for _ in range(500):
            if self._held:
                return
            self._page.wait_for_timeout(20)
        raise AssertionError("No one asked.")

    def arrive(self) -> None:
        route, answer = self._held[0]
        route.fulfill(response=answer)
        self._page.wait_for_timeout(300)
