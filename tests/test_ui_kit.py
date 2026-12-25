# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the pages of addons can do since version 1.3 of the kit, in a real browser."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.community import Repository, allow, install, manifest
from tests.helpers import Browser, wait_for
from tests.storage_servers import S3, Storage
from tests.test_ui_community import example, frame_of, inside, look, shop
from tests.test_ui_folio import DARK, PHONE
from tests.tools import needs_tools
from veil.app import Application

__all__ = ["example", "shop"]
expect = playwright.expect
PAGE = """export default host => {
  const { h, fill, button, textField } = host;
  const status = h('p', { id: 'status', role: 'status' }, 'ready');
  const field = textField({ label: 'Word' });
  window.testHost = host; window.heard = [];
  host.onChange(data => window.heard.push(data ?? null));
  host.onGamepad('count', () => fill(status, 'counted'));
  host.onGamepad('find', () => field.input.focus());
  return { show(path) { fill(host.root, h('h1', {}, 'Able'), button({ label: 'First', first: true, onClick: () => fill(status, 'first') }), field.element, status, h('p', { id: 'path' }, path)); } };
};"""
RIGHTS = {"database": True, "library": True, "offer_files": ["text", "image"], "keep_files": True, "badge": True, "input_files": True, "services": True}  # fmt: skip


@pytest.fixture
def able(shop: Repository, veil: Application) -> str:
    allow(veil)
    shop.offer(
        manifest(permissions=RIGHTS, migrations=["1.sql"], widgets=[{"id": "today", "name": "Today"}], settings_schema=[{"name": "place", "kind": "service", "label": "Place"}],
                 gamepad_actions=[{"name": "count", "label": "Count", "button": "west"}, {"name": "find", "label": "Find", "button": "north"}]),
        {"1.sql": "CREATE TABLE a (b, c);"}, page=PAGE,
    )  # fmt: skip
    return install(veil)


def ready(page: Any) -> Any:
    expect(frame_of(page).locator("#status")).to_have_text("ready")
    return inside(page).evaluate


def test_a_page_keeps_lists_and_files(open_page: OpenPage, able: str, veil: Application) -> None:
    run = ready(open_page(f"#/{able}", expect="Failed to load resource"))
    assert run("async () => { const { lastId } = await testHost.db.run('INSERT INTO a VALUES (?, ?)', ['ü', new Uint8Array([0, 255])]);"
               " const [row] = await testHost.db.all('SELECT * FROM a'); return [lastId, row.b, [...row.c], await testHost.db.get('SELECT 1 WHERE 0')]; }") == [1, "ü", [0, 255], None]  # fmt: skip
    assert "damaged" not in run("async () => { try { await testHost.db.all('ATTACH ? AS x', ['a']); } catch (error) { return error.message; } }")  # fmt: skip
    # A file goes straight to the disk, and comes back as a whole.
    file = run(
        "async () => testHost.library.add('large.txt', new Blob([new Uint8Array(12 * 1024 ** 2).fill(65)]))"
    )
    assert (file["kind"], file["size"]) == ("text", 12 * 1024**2)
    assert run("async id => { const blob = await testHost.library.open(id); return [blob.size, await blob.slice(0, 3).text()]; }", file["id"]) == [12 * 1024**2, "AAA"]  # fmt: skip
    assert run("async id => { const found = await testHost.library.list({ search: 'LARGE' }); await testHost.library.remove(id); return [found.total, (await testHost.library.list()).total]; }", file["id"]) == [1, 0]  # fmt: skip
    for name in ("page.html", "run.exe"):
        assert "does not know" in run("async name => { try { await testHost.library.add(name, 'x'); } catch (error) { return error.message; } }", name)  # fmt: skip


def test_a_file_is_only_downloaded_after_a_question(open_page: OpenPage, able: str) -> None:
    page = open_page(f"#/{able}")
    run = ready(page)
    run("async () => { window.made = await testHost.library.add('a.txt', 'hello'); }")
    run("() => { window.answer = testHost.library.save(made.id); }")
    page.get_by_role("dialog").get_by_role("button", name="Cancel").click()
    assert run("() => answer") is False
    run("() => { window.answer = testHost.library.save(made.id); }")
    with page.expect_download() as download:
        page.get_by_role("dialog").get_by_role("button", name="Save").click()
    assert run("() => answer") is True
    assert download.value.suggested_filename == "a.txt"
    assert Path(download.value.path()).read_text() == "hello"


def test_a_sign_shows_up_everywhere_at_once(open_page: OpenPage, able: str) -> None:
    page = open_page(f"#/{able}")
    other = open_page("#/", **PHONE)
    run = ready(page)
    run("() => testHost.badge(12)")
    expect(page.locator(".rail").get_by_role("link", name="Hello")).to_contain_text("12")
    expect(other.locator(f'.addon-card[data-addon="{able}"]')).to_contain_text("12")
    assert page.evaluate(CHECK_DESIGN) == [] and other.evaluate(CHECK_DESIGN) == []
    look(other, "kit-sign-phone")
    page.reload()  # It is remembered.
    expect(page.locator(".rail").get_by_role("link", name="Hello")).to_contain_text("12")
    ready(page)("() => testHost.badge('')")
    expect(page.locator(f'[data-sign="{able}"]').first).to_be_hidden()
    expect(other.locator(f'.addon-card [data-sign="{able}"]')).to_be_hidden()


def test_a_sign_that_changed_while_the_page_slept(open_page: OpenPage, able: str) -> None:
    page, other = open_page(f"#/{able}"), open_page("#/", **PHONE)
    sign = other.locator(f'.addon-card[data-addon="{able}"]')
    expect(sign).to_be_visible()
    other.evaluate("() => dispatchEvent(new Event('pagehide'))")
    ready(page)("() => testHost.badge(12)")
    expect(page.locator(".rail").get_by_role("link", name="Hello")).to_contain_text("12")
    expect(sign).not_to_contain_text("12")
    other.evaluate("() => dispatchEvent(new Event('pageshow'))")
    expect(sign).to_contain_text("12")


def test_a_late_list_does_not_bring_an_old_sign_back(open_page: OpenPage, able: str) -> None:
    page, other = open_page(f"#/{able}"), open_page("#/", **PHONE)
    sign = other.locator(f'.addon-card[data-addon="{able}"]')
    waiting: list[tuple[Any, Any]] = []
    expect(sign).to_be_visible()
    other.wait_for_timeout(500)
    other.route(
        "**/api/addons",
        lambda route: waiting.append((route, route.fetch())) if not waiting else route.continue_(),
    )
    other.evaluate("() => { dispatchEvent(new Event('pagehide')); dispatchEvent(new Event('pageshow')); }")
    wait_for(lambda: other.evaluate("1") and waiting)
    ready(page)("() => testHost.badge(12)")
    expect(sign).to_contain_text("12")
    route, answer = waiting[0]
    route.fulfill(response=answer)
    other.wait_for_timeout(500)
    expect(sign).to_contain_text("12")


def test_a_widget_shows_what_the_addon_said(open_page: OpenPage, able: str, browser: Browser) -> None:
    page = open_page(f"#/{able}")
    ready(page)("() => testHost.widget('today', { value: '5 words', text: 'since Monday', path: 'list/1', part: 0.5 })")  # fmt: skip
    browser.post("/api/home", {"widgets": [f"{able}/today"]})
    page.goto(page.url.split("#")[0] + "#/")
    glance = page.locator(".glance", has_text="5 words")
    expect(glance).to_contain_text("since Monday")
    glance.click()
    expect(frame_of(page).locator("#path")).to_have_text("list/1")


def test_buttons_of_a_gamepad_reach_the_page(open_page: OpenPage, able: str) -> None:
    page = open_page(f"#/{able}")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    ready(page)
    pad = Pad(page)
    frame_of(page).get_by_role("button", name="First").focus()
    pad.press("X")
    expect(frame_of(page).locator("#status")).to_have_text("counted")
    prompts = frame_of(page).locator(".prompts")
    expect(prompts).to_contain_text("Count")
    expect(prompts).to_contain_text("Find")
    pad.press("Y")
    expect(frame_of(page).get_by_label("Word")).to_be_focused()


def test_the_page_never_jumps_under_a_press_after_a_gamepad(open_page: OpenPage, able: str) -> None:
    """The room for the hints of the gamepad stays, or the first press at the end of a page would miss."""
    page = open_page(f"#/{able}")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    run = ready(page)
    run(
        "() => { window.pressed = 0; for (let i = 0; i < 30; i += 1) testHost.root.append(testHost.h('p', {}, 'x')); testHost.root.append(testHost.button({ label: 'Last', onClick: () => { pressed += 1; } })); }"
    )
    frame_of(page).get_by_role("button", name="First").focus()
    Pad(page).press("X")
    run("() => scrollTo(0, document.documentElement.scrollHeight)")
    end = "() => [...document.querySelectorAll('main button')].at(-1).getBoundingClientRect().bottom"
    assert run(end) <= run("() => document.querySelector('.prompts').getBoundingClientRect().top"), (
        "the hints cover the end"
    )
    frame_of(page).get_by_role("button", name="Last").click()
    assert run("() => pressed") == 1


def test_open_pages_hear_what_happened(open_page: OpenPage, able: str, veil: Application) -> None:
    page = open_page(f"#/{able}")
    run = ready(page)
    veil.addons.addons[able].context.tell_pages({"kept": "x"})
    veil.addons.addons[able].context.tell_pages()
    wait_for(lambda: run("() => window.heard") == [{"kept": "x"}, None])


def test_a_press_is_never_lost_while_a_list_changes(
    open_page: OpenPage, able: str, veil: Application
) -> None:
    """Lists change by themselves, also between pressing a button and letting it go."""
    page = open_page(f"#/{able}")
    run = ready(page)
    run("""() => {
      window.pressed = 0; window.drawn = 0;
      const list = testHost.h('ul', { class: 'list' });
      testHost.root.append(list);
      const live = testHost.live(async () => 1, () => { drawn += 1; testHost.fill(list, testHost.h('li', {}, testHost.button({ label: 'Press', onClick: () => { pressed += 1; } }))); });
      return live.reload();
    }""")
    box = frame_of(page).get_by_role("button", name="Press").bounding_box()
    page.mouse.move(box["x"] + 5, box["y"] + 5)
    page.mouse.down()
    veil.addons.addons[able].context.tell_pages("now")
    wait_for(lambda: run("() => window.heard") == ["now"])
    page.wait_for_timeout(100)
    page.mouse.up()
    wait_for(lambda: run("() => [pressed, drawn]") == [1, 2])
    # Nobody waits forever for a finger that stays.
    page.mouse.down()
    veil.addons.addons[able].context.tell_pages("again")
    wait_for(lambda: run("() => drawn") == 3)
    page.mouse.up()


def test_only_the_owner_chooses_a_service(open_page: OpenPage, able: str, veil: Application, browser: Browser, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr("veil.core.services.base.WAITS", ())
    storage = Storage()
    veil.services.client = storage.client()
    chosen = browser.post("/api/services", {"type": "s3", "name": "My cloud", "values": S3}).json["id"]
    storage.close()
    page = open_page(f"#/{able}")
    run = ready(page)
    assert "Only you" in run("async id => { try { await testHost.saveSettings({ place: id }); } catch (error) { return error.message; } }", chosen)  # fmt: skip
    assert veil.addons.addons[able].context.settings.get("place") == ""
    browser.post("/api/settings", {"addon": able, "values": {"place": chosen}})
    page.reload()
    run = ready(page)
    assert run("() => testHost.addon.values") == {"place": True}
    assert chosen not in run("() => JSON.stringify([testHost.addon, document.documentElement.outerHTML])")


@pytest.mark.parametrize("options", [{}, PHONE, DARK], ids=["light", "phone", "dark"])
def test_the_risks_are_plain_before_and_after(open_page: OpenPage, shop: Repository, veil: Application, options: dict[str, Any]) -> None:  # fmt: skip
    allow(veil)
    shop.offer(manifest(permissions={"network": ["*"], "library": True, "badge": True, "storage": True}))
    from tests.community import INDEX

    veil.community.add_repository(INDEX)
    page = open_page("#/settings/addons", **options)
    page.get_by_role("button", name="Look for addons and updates").click()
    page.get_by_role("button", name="Install: Hello").click()
    dialog = page.get_by_role("dialog")
    for name in ("Low risk", "High risk"):
        expect(dialog.get_by_text(name).first).to_be_visible()
    # What is most dangerous comes first.
    assert dialog.locator(".wants .risk").first.inner_text() == "High risk"
    look(page, f"kit-risks-{'dark' if options is DARK else 'phone' if options else 'light'}")
    dialog.get_by_role("button", name="Install").click()
    wait_for(lambda: "x-hello" in veil.addons.addons)
    page.get_by_role("button", name="Details: Hello").click()
    expect(page.get_by_role("dialog").get_by_text("High risk")).to_be_visible()


# --- The example of the documentation ---


@needs_tools
def test_the_example_shows_all_of_it(open_page: OpenPage, example: str, veil: Application, browser: Browser, tmp_path: Path) -> None:  # fmt: skip
    """The database, a task, live news, files for other tools, a sign, a widget and a gamepad."""
    page = open_page(f"#/{example}")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    frame = frame_of(page)
    other = open_page(f"#/{example}", **PHONE)  # A second device.
    expect(frame_of(other).get_by_text("No texts here.")).to_be_visible()
    frame.get_by_label("Your text").fill("Once upon a time")
    Pad(page).press("X")
    expect(frame.locator(".numbers")).to_contain_text("4 words")
    expect(frame_of(other).get_by_role("list", name="Counted texts")).to_contain_text("Once upon a time")
    # Files are counted in the background. The other device follows, and the report can be used by other tools.
    frame.get_by_role("button", name="Choose files").click()
    (tmp_path / "tale.txt").write_text("one two three")
    with page.expect_file_chooser() as chooser:
        page.get_by_role("dialog").get_by_role("button", name="From this device").click()
    chooser.value.set_files([str(tmp_path / "tale.txt")])
    page.get_by_role("button", name="Hand to Word count").click()
    frame.get_by_role("button", name="Count words").click()
    expect(frame.get_by_text("3 words · 1 file", exact=True)).to_be_visible()
    expect(frame_of(other).get_by_role("list", name="Counted texts")).to_contain_text("tale.txt")
    expect(frame_of(other).get_by_role("list", name="Reports")).to_contain_text("words.csv")
    expect(page.locator(".rail").get_by_role("link", name="Word count")).to_contain_text("New")
    assert veil.addons.inputs.find(example, "", ["text"], 0, 5)["items"][0]["name"] == "words.csv"
    browser.post("/api/home", {"widgets": [f"{example}/total"]})
    (glance,) = browser.get("/api/home/glances").json["glances"]
    assert (glance["value"], glance["text"]) == ("7 words", "in 2 texts")
    Pad(page).press("Y")
    expect(frame.get_by_label("Search")).to_be_focused()
    frame.get_by_label("Search").fill("tale")
    expect(frame.get_by_role("list", name="Counted texts").get_by_role("listitem")).to_have_count(1)
    frame.get_by_role("button", name="Remove: tale.txt").click()
    expect(frame_of(other).get_by_role("list", name="Counted texts")).not_to_contain_text("tale.txt")
    look(page, "kit-example")
    look(other, "kit-example-phone")
    assert inside(page).evaluate(CHECK_DESIGN) == [] and inside(other).evaluate(CHECK_DESIGN) == []
    page.goto(page.url.split("#")[0] + "#/")
    page.goto(page.url.split("#")[0] + f"#/{example}")  # Whoever looks has seen the news.
    expect(page.locator(f'.rail [data-sign="{example}"]')).to_be_hidden()
