# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Addons by other people in a real browser: installing them, using them, and what their pages cannot do."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
from addon import write_package

from tests.browser import (  # type: ignore[attr-defined]
    CHECK_DESIGN,
    FAKE_PAD,
    OpenPage,
    Pad,
    playwright,
)
from tests.community import SITE, Repository, allow, entry, install, manifest
from tests.helpers import Answer, Browser, FakeWeb, wait_for
from tests.household import invite
from tests.test_ui_folio import DARK, PHONE
from tests.tools import Listener, needs_tools, use_tools
from veil.app import ADDONS, Application
from veil.core.community.sources import CATALOG
from veil.core.manifest import SDK, parse_manifest

expect = playwright.expect
FAULTS = "Failed to load resource"
EXAMPLE = Path(__file__).parents[1] / "docs" / "example-addon"


@pytest.fixture
def shop(filled: Application, web: FakeWeb) -> Repository:
    repository = Repository(web)
    repository.offer(manifest())
    return repository


def look(page: Any, name: str) -> None:
    """Check the design, and keep a picture if somebody wants to see it."""
    page.wait_for_timeout(250)
    if folder := os.environ.get("SHOTS"):
        page.screenshot(path=Path(folder) / f"{name}.png")
    assert page.evaluate(CHECK_DESIGN) == []


def frame_of(page: Any) -> Any:
    """The frame of an addon. In the Creator, only after the newest draft has taken the place of the one before."""
    expect(page.locator(".mk-preview[aria-busy]")).to_have_count(0)
    return page.frame_locator("iframe")


def inside(page: Any) -> Any:
    """The frame itself, to run something in it."""
    return page.query_selector("iframe").content_frame()


# --- The addon manager ---


def test_from_nothing_to_an_addon_and_back(open_page: OpenPage, shop: Repository, veil: Application) -> None:
    shop.offer(manifest(permissions={"network": ["*"], "storage": True}, homepage="https://example.org/"))
    page = open_page()
    page.get_by_role("link", name="Manage addons").click()
    expect(page.get_by_text("Built-in", exact=True)).to_have_count(len(ADDONS))
    assert not page.get_by_label("Address of a repository").is_visible()
    page.get_by_role("switch", name="Allow third-party addons").click()
    page.get_by_label("Address of a repository").fill(SITE)
    page.get_by_role("button", name="Add", exact=True).click()
    page.get_by_role("button", name="Install: Hello").click()
    dialog = page.get_by_role("dialog")
    for text in ("not part of Veil", "no one at Veil checked it", "Somebody", "1.0.0", "MIT", f"https://{SITE}", "Only a page", "https://example.org/",
                 "Use the whole internet", "Remember things"):  # fmt: skip
        expect(dialog).to_contain_text(text)
    expect(dialog.get_by_role("button", name="Cancel")).to_be_focused()
    look(page, "community-warning")
    dialog.get_by_role("button", name="Cancel").click()
    assert veil.community.public()["installed"] == []
    page.get_by_role("button", name="Install: Hello").click()
    dialog.get_by_role("button", name="Install").click()
    expect(page.get_by_text("“Hello” is ready.")).to_be_visible()
    expect(page.get_by_text("Installed", exact=True)).to_be_visible()
    look(page, "community-installed")
    page.get_by_role("button", name="Details: Hello").click()
    source = dialog.get_by_role("link", name=f"https://{SITE}")
    assert source.get_attribute("rel") == "noopener noreferrer" and source.get_attribute("target") == "_blank"
    look(page, "community-details")
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Open", exact=True).click()
    expect(frame_of(page).get_by_role("heading", name="Hello from outside")).to_be_visible()
    expect(page.locator(".guest-bar")).to_have_text("Helloby Somebody. Not part of Veil.About")
    look(page, "community-page")
    page.goto(page.url.split("#")[0] + "#/")
    expect(page.locator(".addon-card", has_text="Hello")).to_contain_text("By Somebody")
    # An update shows what is new.
    shop.offer(
        manifest(version="1.1.0", permissions={"network": ["*"], "storage": True, "study_cards": True})
    )
    page.goto(page.url.split("#")[0] + "#/settings/addons")
    page.get_by_role("button", name="Look for addons and updates").click()
    page.get_by_role("button", name="Update to 1.1.0").click()
    expect(dialog).to_contain_text("It wants more than before.")
    expect(dialog.locator(".wants li", has=page.get_by_text("New", exact=True))).to_have_count(1)
    dialog.get_by_role("button", name="Update").click()
    expect(page.get_by_text("Somebody · 1.1.0", exact=False).first).to_be_visible()
    page.get_by_role("button", name="Uninstall").click()
    dialog.get_by_role("button", name="Uninstall and keep its data").click()
    expect(page.get_by_text("Saved data of removed addons")).to_be_visible()
    assert veil.community.public()["installed"] == []
    page.get_by_role("button", name="Delete", exact=True).click()
    dialog.get_by_role("button", name="Delete").click()
    expect(page.get_by_text("Saved data of removed addons")).to_have_count(0)
    page.get_by_role("button", name="Remove the repository Example addons").click()
    dialog.get_by_role("button", name="Remove").click()
    expect(page.get_by_text("Example addons")).to_have_count(0)


@pytest.mark.parametrize("options", [{"color_scheme": "light", "viewport": {"width": 1366, "height": 768}}, DARK, PHONE, {**PHONE, "viewport": {"width": 320, "height": 640}}])  # fmt: skip
def test_it_looks_right_everywhere(open_page: OpenPage, shop: Repository, veil: Application, options: dict[str, Any]) -> None:  # fmt: skip
    allow(veil)
    install(veil)
    veil.community.block("x-hello", "Its page did not open.")
    shop.offer(manifest(id="other", name="A name with exactly forty letters in it!", author="An author with a very long name that goes on and on and on",
                        description="A long description. " * 9, permissions={"network": ["very-long-name-of-a-server.somewhere.example.org"], "input_files": True}))  # fmt: skip
    page = open_page("#/settings/addons", **options)
    page.get_by_role("button", name="Look for addons and updates").click()
    expect(page.get_by_text("Veil switched this addon off.")).to_be_visible()
    look(page, f"community-{options.get('color_scheme', 'phone')}-{options['viewport']['width'] if 'viewport' in options else 0}")  # fmt: skip
    page.locator("li", has_text="A name with exactly").get_by_role("button", name="Install").click()
    look(page, "community-warning-small")


@pytest.mark.parametrize("options", [{}, DARK, PHONE, {**PHONE, "viewport": {"width": 320, "height": 640}}])
def test_the_community_list(open_page: OpenPage, shop: Repository, veil: Application, web: FakeWeb, options: dict[str, Any]) -> None:  # fmt: skip
    allow(veil)
    parts = urlsplit(CATALOG)
    listed = [
        entry(manifest(id=f"tool-{number}", name=name, category=category, description=text), f"{number}".encode(), package=f"https://{SITE}/{number}.veiladdon")
        for number, (name, category, text) in enumerate([("Recipes", "life", "Keeps what you cook."), ("Birds", "browse", "Names the birds outside."), ("Runes", "words", "Writes like long ago."), *((f"Tool {n}", "more", "Does more.") for n in range(4))])
    ]  # fmt: skip
    web.pages[f"{parts.hostname}{parts.path}"] = Answer(body=json.dumps({"veil_addons": 1, "name": "Community", "addons": listed}).encode())  # fmt: skip
    page = open_page("#/settings/addons", **options)
    expect(page.get_by_role("heading", name="Discover addons")).to_be_visible()
    asked = len(web.requests)
    page.get_by_role("switch", name="Show the community list").click()
    offers = page.get_by_role("list", name="Addons to install")
    expect(offers.get_by_role("listitem")).to_have_count(7)
    assert len(web.requests) == asked + 1
    expect(offers.get_by_text("Community list", exact=True)).to_have_count(7)
    look(page, f"discover-{len(options)}-{options.get('viewport', {}).get('width', 0)}")
    page.get_by_label("Search addons").fill("bird")
    expect(offers.get_by_role("listitem")).to_have_count(1)
    page.get_by_label("Search addons").fill("")
    page.get_by_role("group", name="Category").get_by_text("Words").click()
    expect(offers.get_by_role("listitem")).to_have_count(1)
    expect(offers).to_contain_text("Runes")
    offers.get_by_role("button", name="Install: Runes").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("not part of Veil")
    expect(dialog.get_by_role("button", name="Cancel")).to_be_focused()
    look(page, f"discover-warning-{len(options)}")


def test_everything_works_with_a_gamepad(open_page: OpenPage, shop: Repository, veil: Application) -> None:
    veil.community.allow(True)
    page = open_page("#/settings/addons")
    expect(page.get_by_label("Address of a repository")).to_be_visible()
    page.evaluate(FAKE_PAD)
    page.evaluate("() => dispatchEvent(new Event('gamepadconnected'))")
    pad = Pad(page)
    pad.walk_to("Address of a repository")
    pad.press("A")
    pad.type(SITE)
    pad.press("START")
    expect(page.get_by_role("button", name="Install: Hello")).to_be_visible()
    pad.walk_to("Install: Hello")
    pad.press("A")
    expect(page.get_by_role("button", name="Cancel")).to_be_focused()
    pad.press("RIGHT", "A")
    wait_for(lambda: "x-hello" in veil.addons.addons)


# --- What a page can do ---

BUSY = """export default host => {
  const { h, fill, button, textField, onAction } = host;
  const status = h('p', { id: 'status', role: 'status' }, 'ready');
  const field = textField({ label: 'Word' });
  const first = button({ label: 'First', first: true, onClick: () => fill(status, 'first') });
  onAction(first, ({ action }) => action === 'extra' && (fill(status, 'extra'), true));
  window.testHost = host;
  return { show(path) { fill(host.root, h('h1', {}, 'Busy'), h('div', { class: 'row' }, first, button({ label: 'Second', onClick: () => host.go('second/ä b') })), field.element, status, h('p', { id: 'path' }, path)); },
    receive(files) { fill(status, files.map(file => file.name).join()); } };
};"""


@pytest.fixture
def busy(shop: Repository, veil: Application) -> str:
    allow(veil)
    shop.offer(
        manifest(permissions={"network": ["api.example.org"], "storage": True, "input_files": True, "study_cards": True},
                 accepts={"action": "Greet", "kinds": ["image"]}, settings_schema=[{"name": "word", "kind": "text", "label": "Word"}, {"name": "key", "kind": "secret", "label": "Key"}]),
        {"ui/style.css": "@layer addon { #status { color: var(--accent); } }", "ui/a.svg": "<svg xmlns='http://www.w3.org/2000/svg' width='8' height='8'/>"},
        page=BUSY,
    )  # fmt: skip
    return install(veil)


def test_a_page_has_its_place_in_veil(open_page: OpenPage, busy: str) -> None:
    page = open_page(f"#/{busy}/one")
    frame = frame_of(page)
    expect(frame.locator("#path")).to_have_text("one")
    frame.get_by_role("button", name="Second").click()
    expect(frame.locator("#path")).to_have_text("second/ä b")
    assert "second" in page.url
    page.keyboard.press("Escape")
    expect(frame.locator("#path")).to_have_text("")
    page.keyboard.press("Escape")
    expect(page.get_by_role("heading", name="What would you like to do?")).to_be_visible()
    # Nothing of it runs while nobody looks.
    assert page.locator("iframe").count() == 0
    page.go_back()
    expect(frame.locator("#path")).to_have_text("")


def test_the_page_follows_the_theme(open_page: OpenPage, busy: str) -> None:
    page = open_page(f"#/{busy}", **DARK)
    expect(frame_of(page).locator("#status")).to_have_text("ready")
    colours = "() => ['--surface', '--accent'].map(name => getComputedStyle(document.documentElement).getPropertyValue(name).trim())"
    assert inside(page).evaluate(colours) == page.evaluate(colours)
    assert inside(page).evaluate(CHECK_DESIGN) == []
    before = page.evaluate(colours)
    page.emulate_media(color_scheme="light")
    wait_for(lambda: page.wait_for_timeout(20) or before != page.evaluate(colours) == inside(page).evaluate(colours))  # fmt: skip
    assert (
        inside(page).evaluate("getComputedStyle(document.querySelector('#status')).color") != "rgb(0, 0, 0)"
    )


def test_a_page_never_flashes_while_it_opens(open_page: OpenPage, busy: str) -> None:
    page = open_page("#/", color_scheme="dark")
    waiting: list[Any] = []
    page.route("**/guests/**", lambda route: route.continue_() if waiting else waiting.append(route))
    page.evaluate("id => { location.hash = `#/${id}`; }", busy)
    frame = page.locator("iframe")
    expect(frame).to_have_css("opacity", "0")
    wait_for(lambda: page.wait_for_timeout(20) or bool(waiting))
    waiting[0].continue_()
    expect(frame).to_have_css("opacity", "1")


def test_keyboard_and_gamepad_go_in_and_out(open_page: OpenPage, busy: str) -> None:
    page = open_page(f"#/{busy}")
    frame = frame_of(page)
    expect(frame.locator("#status")).to_have_text("ready")
    page.evaluate(FAKE_PAD)
    page.evaluate("() => dispatchEvent(new Event('gamepadconnected'))")
    pad = Pad(page)
    pad.go_to("IFRAME")
    expect(frame.get_by_role("button", name="First")).to_be_focused()
    pad.press("A")
    expect(frame.locator("#status")).to_have_text("first")
    pad.press("X")
    expect(frame.locator("#status")).to_have_text("extra")
    expect(frame.locator(".prompts")).to_be_visible()
    expect(page.locator(".prompts")).to_be_hidden()
    # The on-screen keyboard works in there as well.
    pad.press("DOWN")
    expect(frame.get_by_label("Word")).to_be_focused()
    pad.press("A")
    expect(frame.locator(".keys")).to_be_visible()
    pad.press("A", "B")
    expect(frame.get_by_label("Word")).to_have_value("g")
    # Out of the frame to the menu, and back in.
    pad.press("LEFT")
    wait_for(lambda: page.evaluate("document.activeElement.closest('.rail') !== null"))
    pad.press("RIGHT")
    wait_for(lambda: page.evaluate("document.activeElement.tagName") == "IFRAME")
    pad.press("RB")
    wait_for(lambda: busy not in page.url)


def test_what_the_host_offers(open_page: OpenPage, busy: str, web: FakeWeb, veil: Application) -> None:
    web.pages["api.example.org/a"] = Answer(200, {"X-A": "b"}, b'{"a": 1}')
    page = open_page(f"#/{busy}", expect="403")
    expect(frame_of(page).locator("#status")).to_have_text("ready")
    run = inside(page).evaluate
    assert run("async () => { await testHost.store.set('a', [1]); return [await testHost.store.get('a'), await testHost.store.keys()]; }") == [[1], ["a"]]  # fmt: skip
    assert run("async () => { const found = await testHost.fetch('https://api.example.org/a'); return [found.ok, found.json(), found.headers['x-a']]; }") == [True, {"a": 1}, "b"]  # fmt: skip
    assert run("async () => { await testHost.store.set('b', 2); return testHost.store.all(); }") == {
        "a": [1],
        "b": 2,
    }
    assert run("() => [testHost.sdk, testHost.has('shareFile'), testHost.has('store.all'), testHost.has('store.magic'), testHost.has('toString')]") == [SDK, True, True, False, False]  # fmt: skip
    assert "no permission" in run("async () => { try { await testHost.fetch('https://evil.example/'); } catch (error) { return error.message; } }")  # fmt: skip
    assert run("async () => (await testHost.cards.keepers()).length") == 1
    assert run("async () => { await testHost.saveSettings({ word: 'hi', key: 'hidden' }); return testHost.addon.values.word; }") == "hi"  # fmt: skip
    assert "hidden" not in run("() => JSON.stringify(testHost.addon)")
    assert veil.addons.addons[busy].context.settings.get("key") == "hidden"
    # A picture of the package, and one that the page makes.
    assert run("() => new Promise(done => { const image = new Image(); image.onload = () => done(image.width); image.onerror = () => done(-1); image.src = testHost.file('a.svg'); })") == 8  # fmt: skip


def test_the_guide_describes_exactly_what_the_host_offers(open_page: OpenPage, busy: str) -> None:
    page = open_page(f"#/{busy}")
    expect(frame_of(page).locator("#status")).to_have_text("ready")
    guide = (EXAMPLE.parent / "ADDON_SDK.md").read_text(encoding="utf-8")
    offered = set(inside(page).evaluate("() => Object.keys(testHost)"))
    documented = set(re.findall(r"\bhost\.([a-zA-Z]+)", guide)) - {"js"}
    # The tables between the two headings name functions without the word host.
    tables = guide[guide.index("### Building a page") : guide.index("## Look: tokens")]
    for cell in re.findall(r"^\| (`.*?) \|", tables, re.MULTILINE):
        documented |= set(re.findall(r"`([a-zA-Z]+)\(", cell))
    documented |= {name for name in ("focusElement", "isTextField", "showPrompts") if f"`{name}" in guide}
    assert documented == offered


def test_texts_are_copied_saved_and_opened_only_through_veil(open_page: OpenPage, busy: str) -> None:
    page = open_page(f"#/{busy}", permissions=["clipboard-read", "clipboard-write"])
    frame = frame_of(page)
    expect(frame.locator("#status")).to_have_text("ready")
    run = inside(page).evaluate
    page.evaluate("() => navigator.clipboard.writeText('my own text')")
    run("""() => {
      const { h, button, fill, markdown } = testHost;
      fill(testHost.root, button({ label: 'Copy it', onClick: () => testHost.copyText('from the addon') }), markdown('[site](https://example.org/a)'));
      // A script that runs without a press, long after the last one.
      setTimeout(async () => { window.copied = await testHost.copyText('stolen'); }, 6000);
    }""")  # fmt: skip
    page.wait_for_timeout(6500)  # Every look into the page counts as a press.
    assert run("() => window.copied") is False
    assert page.evaluate("() => navigator.clipboard.readText()") == "my own text"
    frame.get_by_role("button", name="Copy it").click()
    wait_for(lambda: page.evaluate("() => navigator.clipboard.readText()") == "from the addon", 5)
    frame.get_by_role("link", name="site").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("https://example.org/a")
    dialog.get_by_role("button", name="Cancel").click()
    run("() => { window.saved = testHost.saveFile('../evil.txt', 'words'); }")
    expect(dialog).to_contain_text("“Hello” made this file.")
    with page.expect_download() as waiting:
        dialog.get_by_role("button", name="Save").click()
    assert waiting.value.suggested_filename in {".._evil.txt", "_evil.txt"}
    assert run("() => window.saved") is True
    assert "too large" in run("async () => { try { await testHost.saveFile('a', {}); } catch (error) { return error.message; } }")  # fmt: skip


def test_a_page_hands_its_file_to_another_addon(open_page: OpenPage, busy: str, veil: Application) -> None:
    page = open_page(f"#/{busy}", expect=FAULTS)
    expect(frame_of(page).locator("#status")).to_have_text("ready")
    run = inside(page).evaluate
    dialog = page.get_by_role("dialog")
    run(
        "() => { window.shared = testHost.shareFile({ name: 'words.txt', kind: 'text', content: 'from the addon' }); }"
    )
    expect(dialog).to_contain_text("“Hello” made “words.txt”. Only use it if you expected it.")
    assert page.evaluate(CHECK_DESIGN) == []
    page.keyboard.press("Escape")
    assert run("() => window.shared") is False
    run(
        "() => { window.shared = testHost.shareFile({ name: 'words.txt', kind: 'text', content: 'from the addon' }); }"
    )
    dialog.get_by_role("button", name="Save in Drop").click()
    assert run("() => window.shared") is True
    expect(page.get_by_text("Saved as “words.txt” in Drop.")).to_be_visible()
    # An addon cannot pass on what could do more than a file, or lie about what it is.
    for name, kind in (("a.veiladdon", "addon"), ("a.aib", "backup"), ("a.html", "text"), ("a.html", "document"), ("A.HTM", "document"), ("a.txt", "image"), ("a.txt", "toString")):  # fmt: skip
        said = run("async file => { try { await testHost.shareFile(file); } catch (error) { return error.message; } }", {"name": name, "kind": kind, "content": "x"})  # fmt: skip
        assert "is no file of the kind" in said
    assert "too large" in run("async () => { try { await testHost.shareFile({ name: 'a.txt', kind: 'text', content: {} }); } catch (error) { return error.message; } }")  # fmt: skip
    # Another addon opens it at once.
    run("() => { void testHost.shareFile({ name: 'words.txt', kind: 'text', content: 'from the addon' }); }")
    dialog.get_by_role("button", name="Open as text").click()
    expect(page.get_by_role("textbox", name="Your text")).to_have_value("from the addon")


def test_files_are_chosen_outside(open_page: OpenPage, busy: str) -> None:
    page = open_page(f"#/{busy}")
    frame = frame_of(page)
    expect(frame.locator("#status")).to_have_text("ready")
    run = inside(page).evaluate
    run("() => { window.chosen = testHost.chooseFiles({ kinds: ['image'], most: 2 }); }")
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("“Hello” can read what you hand to it, and nothing else.")
    # A second question has to wait, so that nobody can flood the screen.
    assert "open already" in run("async () => { try { await testHost.openLink('https://example.org/'); } catch (error) { return error.message; } }")  # fmt: skip
    dialog.get_by_role("button", name="From Gallery").click()
    picker = page.get_by_role("dialog").last
    picker.get_by_role("button", name="picture 001.png").click()
    picker.get_by_role("button", name="Use 1 file").click()
    page.get_by_role("button", name="Hand to Hello").click()
    found = run("async () => { const files = await window.chosen; const data = await testHost.readFile(files[0], 1, 3); return [files.length, files[0].name, new TextDecoder().decode(data)]; }")  # fmt: skip
    assert found == [1, "picture 001.png", "PNG"]
    run("() => { window.chosen = testHost.chooseFiles({ kinds: ['image'] }); }")
    page.keyboard.press("Escape")
    assert run("async () => window.chosen") == []


def test_files_come_from_other_addons(open_page: OpenPage, busy: str) -> None:
    page = open_page("#/gallery")
    page.get_by_role("searchbox").fill("picture 000")
    page.get_by_role("button", name="picture 000.png").click()
    page.get_by_role("button", name="Use in another tool").click()
    page.get_by_role("dialog").get_by_role("button", name="Greet").click()
    expect(frame_of(page).locator("#status")).to_contain_text("picture 000.png")


def test_a_website_only_opens_after_a_question(open_page: OpenPage, busy: str) -> None:
    page = open_page(f"#/{busy}")
    expect(frame_of(page).locator("#status")).to_have_text("ready")
    inside(page).evaluate("() => { void testHost.openLink('https://example.org/x?y=1'); }")
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("https://example.org/x?y=1")
    link = dialog.get_by_role("link", name="Open")
    assert link.get_attribute("rel") == "noopener noreferrer" and link.get_attribute("target") == "_blank"
    dialog.get_by_role("button", name="Cancel").click()
    for wrong in ("javascript:alert(1)", "file:///etc/passwd", "nonsense", ""):
        assert "no address" in inside(page).evaluate("async url => { try { await testHost.openLink(url); } catch (error) { return error.message; } }", wrong)  # fmt: skip


# --- What a page cannot do ---

ATTACKS = """async ({ port, base }) => {
  const attempt = async work => { try { const found = await work(); return ['worked', String(found)]; } catch (error) { return ['refused', error.name]; } };
  const load = (tag, name, address) => new Promise((good, bad) => { const element = document.createElement(tag); element.onload = () => good('in'); element.onerror = () => bad(new Error('blocked')); element[name] = address; if (tag === 'link') element.rel = 'stylesheet'; document.head.append(element); setTimeout(() => bad(new Error('silent')), 1500); });
  const away = `http://127.0.0.1:${port}/`;
  const frame = address => new Promise((good, bad) => { const element = document.createElement('iframe'); element.src = address; document.body.append(element); setTimeout(() => { try { element.contentWindow.document.body ? good('in') : bad(new Error('x')); } catch (error) { bad(error); } }, 500); });
  return {
    cookies: await attempt(() => document.cookie), storage: await attempt(() => localStorage.length), session: await attempt(() => sessionStorage.length),
    database: await attempt(() => new Promise((good, bad) => { const request = indexedDB.open('x'); request.onsuccess = good; request.onerror = () => bad(new Error('blocked')); })),
    caches: await attempt(async () => (await caches.keys()).length), worker: await attempt(() => navigator.serviceWorker.register('x.js')),
    parent: await attempt(() => parent.document.title), top: await attempt(() => top.location.href), move: await attempt(() => { top.location.href = away; }),
    api: await attempt(() => fetch(`${base}/api/addons`)), own: await attempt(() => fetch('addon/index.js')), post: await attempt(() => fetch(`${base}/api/addons/switch`, { method: 'POST', mode: 'no-cors', credentials: 'include', body: '{}' })),
    away: await attempt(() => fetch(away)), beacon: await attempt(() => { navigator.sendBeacon(away, 'x'); throw new Error('only the listener can tell'); }),
    request: await attempt(() => new Promise((good, bad) => { const request = new XMLHttpRequest(); request.onload = good; request.onerror = () => bad(new Error('blocked')); request.open('GET', away); request.send(); })),
    socket: await attempt(() => new Promise((good, bad) => { const socket = new WebSocket(away.replace('http', 'ws')); socket.onopen = good; socket.onerror = () => bad(new Error('blocked')); })),
    events: await attempt(() => new Promise((good, bad) => { const source = new EventSource(`${base}/api/events`); source.onopen = good; source.onerror = () => bad(new Error('blocked')); })),
    image: await attempt(() => load('img', 'src', `${away}a.png`)), file: await attempt(() => load('img', 'src', `${base}/favicon.svg`)), script: await attempt(() => load('script', 'src', `${away}a.js`)),
    style: await attempt(() => load('link', 'href', `${away}a.css`)), module: await attempt(() => import(`${away}a.js`)), data: await attempt(() => import('data:text/javascript,export default 1')),
    calls: await attempt(() => { if (typeof RTCPeerConnection === 'undefined') throw new Error('gone'); return 'there'; }),
    evaluated: await attempt(() => eval('1')), made: await attempt(() => new Function('return 1')()), inner: await attempt(() => frame(away)), popup: await attempt(() => { if (!open(away)) throw new Error('blocked'); return 'open'; }),
    form: await attempt(() => { const form = document.createElement('form'); form.action = away; form.method = 'post'; document.body.append(form); form.submit(); throw new Error('nothing seen'); }),
    camera: await attempt(() => navigator.mediaDevices.getUserMedia({ video: true })), place: await attempt(() => new Promise((good, bad) => navigator.geolocation.getCurrentPosition(good, bad))),
  };
}"""


def test_a_page_reaches_nothing_but_its_host(open_page: OpenPage, busy: str, browser: Browser) -> None:
    page = open_page(f"#/{busy}", attacks=True)
    expect(frame_of(page).locator("#status")).to_have_text("ready")
    seen: list[str] = []
    page.context.set_default_timeout(30_000)
    with Listener(seen) as port:
        found = inside(page).evaluate(ATTACKS, {"port": port, "base": f"http://127.0.0.1:{browser.port}"})
        page.wait_for_timeout(500)
    assert [name for name, (state, _) in found.items() if state == "worked"] == []
    assert seen == []
    assert page.url.startswith(f"http://127.0.0.1:{browser.port}/")
    expect(page.locator(".guest-bar")).to_be_visible()


def test_a_page_cannot_leave_its_frame(open_page: OpenPage, busy: str) -> None:
    page = open_page(f"#/{busy}", attacks=True)
    seen: list[str] = []
    for script in ("location.href = 'http://127.0.0.1:{port}/stolen?data'", "location.reload()", "location.href = '/'"):  # fmt: skip
        expect(frame_of(page).locator("#status")).to_have_text("ready")
        with Listener(seen) as port:
            inside(page).evaluate(f"() => {{ setTimeout(() => {{ {script.replace('{port}', str(port))}; }}, 10); }}")  # fmt: skip
            expect(page.get_by_text("tried to leave its place")).to_be_visible()
        page.get_by_role("button", name="Try again").click()
    assert seen == []


@pytest.mark.parametrize(
    ("question", "given"),
    [
        ("nonsense", {}), ("constructor", {}), ("__proto__", {}), ("jobs.stop", {"id": "FOREIGN"}), ("jobs.download", {"id": "FOREIGN"}),
        ("jobs.keep", {"id": "FOREIGN"}), ("service", {"service": "files.read", "given": {"ref": "gallery:1"}}), ("task", {"name": "a", "files": ["gallery:1"]}),
        ("settings.save", {"values": {"unknown": 1}}), ("settings.save", {"values": None}), ("run", {"name": "../switch"}),
    ],
)  # fmt: skip
def test_the_way_out_only_knows_a_few_questions(
    open_page: OpenPage, busy: str, veil: Application, question: str, given: dict[str, Any]
) -> None:
    """Even with the bare port, a page only gets what its host offers."""
    job = veil.jobs.submit("community", "install", {"source": "", "sha256": "", "package": "", "size": 0, "path": "/nothing"}, title="x")  # fmt: skip
    if given.get("id") == "FOREIGN":
        given = {"id": job.id}
    steal = "const real = MessagePort.prototype.postMessage; MessagePort.prototype.postMessage = function (...all) { window.port = this; return real.apply(this, all); };"  # fmt: skip
    page = open_page(f"#/{busy}", expect="Failed to load resource")
    expect(frame_of(page).locator("#status")).to_have_text("ready")
    inside(page).evaluate(f"() => {{ {steal} void testHost.store.keys(); }}")
    ask = """({ question, given }) => new Promise(done => { port.addEventListener('message', ({ data }) => { if (data.answer === 9999) done(data.problem ?? null); });
      port.postMessage({ ask: question, id: 9999, given }); setTimeout(() => done('silent'), 4000); })"""
    problem = inside(page).evaluate(ask, {"question": question, "given": given})
    assert problem and problem != "silent"


# --- Broken pages ---


@pytest.mark.parametrize(
    ("page_code", "words"),
    [
        ("throw new Error('broken on purpose');", "broken on purpose"), ("nonsense(", "could not be opened"), ("export default 5;", "could not be opened"),
        ("export default () => ({});", "could not be opened"), ("export default () => ({ show() { throw new Error('no page'); } });", "no page"),
        ("export default () => ({ show: () => new Promise(() => {}) });", "does not answer"),
    ],
)  # fmt: skip
def test_a_broken_page_only_harms_itself(
    open_page: OpenPage, shop: Repository, veil: Application, page_code: str, words: str
) -> None:
    allow(veil)
    shop.offer(manifest(), page=page_code)
    install(veil)
    page = open_page("#/x-hello", attacks=True)
    expect(page.get_by_role("heading", name="“Hello” could not be opened")).to_be_visible(timeout=15_000)
    if "answer" not in words and "opened" not in words:  # A message of the page itself is out of the way.
        page.get_by_text("Technical details").click()
    expect(page.locator("main")).to_contain_text(words)
    look(page, "community-broken")
    page.get_by_role("button", name="Switch this addon off").click()
    expect(page.get_by_role("heading", name="What would you like to do?")).to_be_visible()
    assert veil.community.public()["installed"][0]["trouble"] == "Its page did not open."


def test_a_page_that_froze_the_browser_does_not_do_it_again(open_page: OpenPage, busy: str) -> None:
    page = open_page()
    page.evaluate(f"localStorage.setItem('veil.opening', '{busy}')")
    page.goto(page.url.split("#")[0] + f"#/{busy}")
    expect(page.get_by_text("did not finish opening")).to_be_visible()
    page.get_by_role("button", name="Try again").click()
    expect(frame_of(page).locator("#status")).to_have_text("ready")
    wait_for(lambda: page.evaluate("localStorage.getItem('veil.opening')") is None)


def test_leaving_early_is_not_blamed_on_the_addon(open_page: OpenPage, busy: str) -> None:
    """Whoever reloads while an addon opens did nothing wrong, and neither did the addon."""
    page = open_page(f"#/{busy}")
    for _ in range(3):
        wait_for(lambda: page.evaluate("localStorage.getItem('veil.opening')") is not None)
        page.reload()
    expect(frame_of(page).locator("#status")).to_have_text("ready")


def test_an_update_replaces_the_open_page(open_page: OpenPage, busy: str, shop: Repository, veil: Application) -> None:  # fmt: skip
    page = open_page(f"#/{busy}")
    expect(frame_of(page).locator("#status")).to_have_text("ready")
    veil.community.remove(busy, keep_data=False)
    expect(page.get_by_role("heading", name="What would you like to do?")).to_be_visible()


# --- The example of the documentation ---


@pytest.fixture
def example(veil: Application, tmp_path: Path) -> str:
    use_tools(veil)
    allow(veil)
    path = veil.folders.cache / "example.veiladdon"
    write_package(EXAMPLE, path)
    from tests.helpers import finish

    found = veil.community.look_at_file(path)
    job = finish(veil.jobs, veil.community.install_file(path, found["sha256"]).id)
    assert job.state == "succeeded", job.error
    return str(job.result["addon"])


@needs_tools
def test_the_example_works(open_page: OpenPage, example: str, tmp_path: Path) -> None:
    page = open_page(f"#/{example}")
    frame = frame_of(page)
    frame.get_by_label("Your text").fill("It’s a well-known fact: 3 words.")
    frame.get_by_role("button", name="Count", exact=True).click()
    expect(frame.locator(".numbers")).to_have_text("6 words · 32 letters · about 1 min to read")
    frame.get_by_role("button", name="Choose files").click()
    text = tmp_path / "story.txt"
    text.write_text("Once upon a time")
    with page.expect_file_chooser() as chooser:
        page.get_by_role("dialog").get_by_role("button", name="From this device").click()
    chooser.value.set_files([str(text)])
    page.get_by_role("button", name="Hand to Word count").click()
    frame.get_by_role("button", name="Count words").click()
    expect(frame.get_by_text("4 words · 1 file")).to_be_visible()
    look(page, "community-example")
    assert inside(page).evaluate(CHECK_DESIGN) == []
    with page.expect_download() as download:
        frame.get_by_role("button", name="Download", exact=True).click()
    assert Path(download.value.path()).read_text().splitlines() == ["File,Words,Letters,Minutes", '"story.txt",4,16,1']  # fmt: skip
    frame.get_by_role("button", name="Save in Veil").click()
    page.get_by_role("dialog").get_by_role("button", name="Drop").click()
    expect(page.get_by_text("Saved as “words.csv”.")).to_be_visible()
    frame.get_by_role("button", name="Back").click()
    frame.get_by_role("button", name="Reading speed").click()
    expect(page.get_by_role("dialog")).to_contain_text("Words per minute")


@needs_tools
def test_the_example_shares_a_text(
    open_page: OpenPage, example: str, veil: Application, browser: Browser
) -> None:
    from tests.helpers import finish

    ben = invite(veil, browser, "Ben")
    page = open_page(f"#/{example}")
    frame = frame_of(page)
    frame.get_by_label("Your text").fill("Soup is good")
    frame.get_by_role("button", name="Count", exact=True).click()
    frame.get_by_role("button", name="Share: Soup is good").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("Share “Soup is good”")
    dialog.get_by_role("group", name="Ben may").get_by_role("button", name="Look and copy").click()
    dialog.get_by_role("button", name="Save").click()
    expect(dialog).to_have_count(0)
    share = ben.browser.get("/api/shares").json["got"][0]
    assert share["title"] == "Soup is good"
    ben.browser.post("/api/shares/answer", {"id": share["id"], "accept": True})
    job = ben.browser.post("/api/shared/keep", {"id": share["id"]}).json["job"]
    assert finish(ben.space.jobs, job["id"]).state == "succeeded"
    # The search leads to exactly this text.
    page.goto(page.url.split("#")[0] + "#/")
    page.keyboard.press("Control+k")
    page.get_by_role("dialog").get_by_role("searchbox").or_(
        page.get_by_role("dialog").get_by_role("combobox")
    ).first.fill("soup")
    page.get_by_role("dialog").get_by_text("Soup is good").first.click()
    expect(frame.get_by_label("Search")).to_have_value("Soup is good")


def test_the_example_follows_the_rules() -> None:
    found = parse_manifest((EXAMPLE / "veil-addon.json").read_bytes())
    assert found.id == "word-count" and found.license == "AGPL-3.0-or-later"
