# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The dialogs in which people decide what an addon by somebody else may reach, and the page for its permissions."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.browser import FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.community import Repository, allow, install, manifest
from tests.helpers import FakeWeb
from tests.speaking import Mouth, open_mouth, says
from tests.test_community_reach import FIELDS, NEW, PROGRAM
from tests.test_ui_community import frame_of, inside, look
from tests.test_ui_dictation import MICROPHONE, NO_BROWSER
from tests.test_ui_folio import DARK, PHONE
from tests.tools import film, needs_tools, pretend_ears, use_tools
from veil.app import Application

expect = playwright.expect
NARROW = {**PHONE, "viewport": {"width": 320, "height": 640}}
PAGE = """
export default function start(host) {
  window.testHost = host;
  const status = host.h('p', { id: 'status', role: 'status' }, 'starting');
  host.fill(host.root, host.h('div', { class: 'tool' }, host.h('h1', { tabIndex: -1 }, 'Reach'), status));
  return {
    async show() { status.textContent = 'ready'; },
    receive(files) { status.textContent = `${files.length} files`; },
    receiveLink(url) { status.textContent = url; },
  };
}
"""


@pytest.fixture
def reach(filled: Application, web: FakeWeb) -> str:
    use_tools(filled)
    allow(filled)
    shop = Repository(web)
    shop.offer(manifest(permissions=NEW, accepts_links={"action": "Show the address"}, **FIELDS), {"ui/index.js": PAGE, "backend.js": PROGRAM})  # fmt: skip
    return install(filled)


@pytest.fixture
def mouth(filled: Application) -> Iterator[Mouth]:
    with open_mouth() as found:
        yield found


def begin(page: Any, work: str) -> Any:
    """Start something in the frame that waits for a person."""
    expect(frame_of(page).locator("#status")).to_have_text("ready")
    inside(page).evaluate(f"() => {{ window.result = 'waiting'; ({work})().then(found => {{ window.result = found; }}, error => {{ window.result = `problem: ${{error.message}}`; }}); }}")  # fmt: skip
    return page.get_by_role("dialog")


def result(page: Any) -> Any:
    inside(page).wait_for_function("() => window.result !== 'waiting'")
    return inside(page).evaluate("() => window.result")


@needs_tools
@pytest.mark.parametrize("options", [{}, {**DARK, **NARROW}])
def test_choosing_a_model_in_the_cloud(open_page: OpenPage, reach: str, veil: Application, mouth: Mouth, options: dict[str, Any]) -> None:  # fmt: skip
    mouth.connect(veil, "My program")
    veil.services.where = lambda service_id: "cloud"  # type: ignore[attr-defined]
    page = open_page(f"#/{reach}", **options)
    dialog = begin(page, "() => testHost.models.choose()")
    expect(dialog).to_contain_text("Which model may “Hello” use?")
    look(page, "reach-model")
    dialog.get_by_role("button", name="small", exact=False).first.click()
    page.wait_for_timeout(300)
    if page.get_by_role("button", name="I agree").count():
        look(page, "reach-agree")
        page.get_by_role("button", name="I agree").click()
    chosen = result(page)
    assert chosen["id"].endswith("/small") and "url" not in chosen
    mouth.answers = lambda question: says("Good ", "day.")
    found = inside(page).evaluate(f"async () => {{ const seen = []; const answer = await testHost.models.ask({{ model: '{chosen['id']}', turns: [{{ role: 'person', text: 'Hi' }}], onText: text => seen.push(text) }}); return [answer.text, seen.at(-1)]; }}")  # fmt: skip
    assert found == ["Good day.", "Good day."]


@needs_tools
def test_nothing_is_chosen_without_a_person(
    open_page: OpenPage, reach: str, mouth: Mouth, veil: Application
) -> None:
    mouth.connect(veil)
    page = open_page(f"#/{reach}")
    expect(begin(page, "() => testHost.models.choose()")).to_be_visible()
    page.keyboard.press("Escape")
    assert result(page) is None
    assert inside(page).evaluate("() => testHost.models.chosen()") == []


@needs_tools
@pytest.mark.parametrize("options", [{}, {**DARK, **NARROW}])
def test_each_use_of_another_tool_is_asked_for(
    open_page: OpenPage, reach: str, options: dict[str, Any]
) -> None:
    page = open_page(f"#/{reach}", **options)
    dialog = begin(
        page, "() => testHost.tools.use('notes_create', { title: 'From an addon', text: '<b>Hello</b>' })"
    )
    expect(dialog).to_contain_text("This changes something in the other tool.")
    expect(dialog).to_contain_text("<b>Hello</b>")
    expect(dialog.get_by_role("button", name="Do not allow")).to_be_focused()
    look(page, "reach-tool")
    dialog.get_by_role("button", name="Do not allow").click()
    assert result(page) is None
    dialog = begin(
        page, "() => testHost.tools.use('notes_create', { title: 'From an addon', text: 'Hello' })"
    )
    dialog.get_by_role("button", name="Allow once").click()
    assert set(result(page)) == {"text", "title"}


@needs_tools
def test_an_addon_gets_words_and_never_the_sound(open_page: OpenPage, reach: str, veil: Application, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    ears = pretend_ears(veil, monkeypatch)
    page = open_page("#/")
    page.context.add_init_script(MICROPHONE)
    page.context.add_init_script(NO_BROWSER)
    page.goto(page.url.split("#")[0] + f"#/{reach}")
    page.reload()
    begin(page, """async () => {
      testHost.root.append(testHost.searchField({ label: 'Find', search: () => {}, down: () => {} }).element);
      return await testHost.listen() + '!';
    }""")  # fmt: skip
    dialog = page.get_by_role("dialog", name="Speak")
    expect(dialog.get_by_text("gets the words that you say, but never your voice")).to_be_visible()
    page.wait_for_timeout(300)
    assert page.evaluate("window.microphone") is None, "it listens before somebody agreed"
    dialog.get_by_role("button", name="Cancel").click()
    assert result(page) == "!"
    frame = page.frame_locator("iframe")
    frame.get_by_role("button", name="Speak instead of typing").click()
    dialog.get_by_role("button", name="Start").click()
    expect(frame.get_by_role("searchbox", name="Find")).to_have_value("Hello there")
    assert len(ears.heard) == 1


@needs_tools
def test_files_and_links_go_to_others(open_page: OpenPage, reach: str, veil: Application) -> None:
    veil.addons.addons["downloader"].context.settings.set("enabled", True)
    page = open_page(f"#/{reach}")
    dialog = begin(page, "() => testHost.sendLink('https://example.org/film')")
    dialog.get_by_role("button").filter(has_text="Look for a video").first.click()
    expect(page).to_have_url(re.compile("#/downloader"))
    page = open_page(f"#/{reach}")
    expect(frame_of(page).locator("#status")).to_have_text("ready")
    assert "no address" in str(inside(page).evaluate("async () => { try { await testHost.sendLink('javascript:alert(1)'); } catch (error) { return error.message; } }"))  # fmt: skip
    dialog = begin(page, "async () => { const file = await testHost.library.add('a.txt', 'Hello'); return testHost.library.send([file.id]); }")  # fmt: skip
    expect(dialog).to_contain_text("The files come from “Hello”.")


@needs_tools
def test_pictures_and_videos_of_a_folder_in_the_viewer(open_page: OpenPage, reach: str, veil: Application, tmp_path: Path) -> None:  # fmt: skip
    folder = tmp_path / "films"
    folder.mkdir()
    film(folder / "one.mp4")
    veil.addons.addons[reach].context.settings.set("places", [str(folder)])
    page = open_page(f"#/{reach}")
    expect(frame_of(page).locator("#status")).to_have_text("ready")
    inside(page).evaluate("async () => { const { folders } = await testHost.folders.list(); const { files } = await testHost.folders.list(folders[0].id); void testHost.view(files); }")  # fmt: skip
    expect(page.locator("video")).to_be_visible()
    page.wait_for_function("() => document.querySelector('video').readyState >= 1")
    page.keyboard.press("Escape")


# --- Security and permissions ---


@pytest.mark.parametrize("options", [{}, DARK, NARROW, {"viewport": {"width": 2200, "height": 1200}}])
def test_the_page_says_what_everything_may_do(open_page: OpenPage, reach: str, veil: Application, options: dict[str, Any]) -> None:  # fmt: skip
    places = veil.own.guests.places
    places.refused.note(reach, "network", "evil.example")
    places.refused.crashed(reach)
    page = open_page("#/settings/addons", **options)
    page.get_by_role("link", name="Security & permissions").click()
    card = page.locator("li[data-addon]")
    expect(card).to_contain_text("High risk")
    expect(card).to_contain_text("evil.example")
    card.locator("summary").click()
    look(
        page,
        f"safety-{options.get('viewport', {}).get('width', 'usual')}-{options.get('color_scheme', 'light')}",
    )


def test_permissions_are_taken_away_with_one_press(
    open_page: OpenPage, reach: str, veil: Application
) -> None:
    page = open_page("#/settings/permissions")
    switch = page.get_by_role("switch", name="Use a language model")
    expect(switch).to_be_checked()
    switch.focus()
    page.keyboard.press("Space")
    expect(page.get_by_text("“Hello” may not do this any more.")).to_be_visible()
    expect(switch).not_to_be_checked()
    expect(switch).to_be_focused()
    assert not veil.addons.stands[reach].about.capabilities.language_models
    page.reload()
    expect(switch).not_to_be_checked()
    switch.click()
    expect(page.get_by_text("“Hello” may do this again.")).to_be_visible()
    expect(switch).to_be_checked()
    assert veil.addons.stands[reach].about.capabilities.language_models
    # What an addon cannot do without is only explained.
    expect(page.get_by_role("switch", name="Keep files of its own")).to_have_count(0)


def test_quarantine_and_back_with_a_gamepad(open_page: OpenPage, reach: str, veil: Application) -> None:
    page = open_page("#/settings/permissions")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    button = page.get_by_role("button", name="Put into quarantine: Hello")
    button.focus()
    pad = Pad(page)
    pad.press("A")
    expect(page.get_by_text("“Hello” is in quarantine. Nothing of it runs.")).to_be_visible()
    assert reach not in veil.addons.stands
    out = page.get_by_role("button", name="Let it out of quarantine: Hello")
    expect(out).to_be_focused()
    out.click()
    page.get_by_role("dialog").get_by_role("button", name="Let it run").click()
    expect(button).to_be_visible()
    assert reach in veil.addons.stands


def test_without_addons_the_page_says_so(open_page: OpenPage, filled: Application) -> None:
    page = open_page("#/settings/permissions")
    expect(page.get_by_text("Addons by other people are switched off.")).to_be_visible()
    look(page, "safety-empty")
