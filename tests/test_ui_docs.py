# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Docs in a real browser: writing with every kind of input, paper, versions and files."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.files import picture
from tests.helpers import wait_for
from tests.looks import LOOKS
from tests.test_docs_formats import BLOCKS
from veil.addons.docs.addon import DocsAddon
from veil.app import Application

expect = playwright.expect
PHONE: dict[str, Any] = {"viewport": {"width": 360, "height": 740}, "has_touch": True, "is_mobile": True}


@pytest.fixture
def docs(filled: Application) -> DocsAddon:
    addon = filled.addons.addons["docs"]
    assert isinstance(addon, DocsAddon)
    return addon


def number(page: Any) -> int:
    """Which document is open, once it is saved."""
    wait_for(lambda: re.search(r"^#/docs/document/\d+$", page.evaluate("location.hash")) is not None)
    return int(page.evaluate("location.hash").rsplit("/", 1)[1])


def text_of(blocks: list[dict[str, Any]]) -> list[str]:
    return [
        "".join(run if isinstance(run, str) else run["x"] for run in block.get("r", [])) for block in blocks
    ]


def saved(
    docs: DocsAddon, page: Any, right: Callable[[list[dict[str, Any]]], object]
) -> list[dict[str, Any]]:
    """The text as Veil has it, once it is what the test expects."""
    key = number(page)
    try:
        wait_for(lambda: bool(right(docs.documents.get(key)["blocks"])), 15)
    except AssertionError:
        raise AssertionError(docs.documents.get(key)["blocks"]) from None
    blocks: list[dict[str, Any]] = docs.documents.get(key)["blocks"]
    return blocks


def write(open_page: OpenPage, **size: Any) -> Any:
    page = open_page("#/docs/document/new", **size)
    expect(page.get_by_label("Title", exact=True)).to_be_focused()
    return page


def area(page: Any) -> Any:
    return page.get_by_role("textbox", name="Text of the document")


def press(page: Any, name: str) -> None:
    page.get_by_role("group", name="Looks of the text").get_by_role("button", name=name, exact=True).click()


def test_writing_like_in_a_word_processor(open_page: OpenPage, docs: DocsAddon) -> None:
    page = write(open_page)
    page.keyboard.type("Trip to the coast")
    page.keyboard.press("Enter")
    expect(area(page)).to_be_focused()
    page.keyboard.type("# Plan")
    page.keyboard.press("Enter")
    page.keyboard.type("We leave ")
    page.keyboard.press("Control+b")
    page.keyboard.type("early")
    page.keyboard.press("Control+b")
    page.keyboard.type(" on Monday.")
    page.keyboard.press("Enter")
    page.keyboard.type("- Tent")
    page.keyboard.press("Enter")
    page.keyboard.type("Stove")
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    page.keyboard.type("The end")
    blocks = saved(docs, page, lambda found: text_of(found)[-1] == "The end")
    assert blocks[0] == {"t": "h", "n": 1, "r": ["Plan"]}
    assert blocks[1]["r"] == ["We leave ", {"x": "early", "b": 1}, " on Monday."]
    assert blocks[2]["t"] == "list" and [text_of(item["b"]) for item in blocks[2]["items"]] == [
        ["Tent"],
        ["Stove"],
    ]
    assert docs.documents.get(number(page))["title"] == "Trip to the coast"
    expect(page.get_by_text("Saved", exact=True)).to_be_visible()
    expect(page.locator(".docs-count")).to_have_text("10 words · about 1 page")
    for _ in range(30):
        page.keyboard.press("Control+z")
    expect(area(page)).to_have_text("")
    for _ in range(30):
        page.keyboard.press("Control+y")
    expect(area(page)).to_contain_text("The end")
    page.reload()
    expect(area(page)).to_contain_text("We leave early on Monday.")
    assert page.evaluate(CHECK_DESIGN) == []


def test_the_buttons_change_what_is_marked(open_page: OpenPage, docs: DocsAddon) -> None:
    page = write(open_page)
    area(page).click()
    page.keyboard.type("one two")
    page.keyboard.press("Enter")
    page.keyboard.type("three")
    page.keyboard.press("Control+a")
    for name in ("Italic", "Underlined", "Struck through", "Numbered list"):
        press(page, name)
        expect(page.get_by_role("button", name=name, exact=True)).to_have_attribute("aria-pressed", "true")
    page.get_by_role("button", name="Text colour").click()
    page.get_by_role("dialog").get_by_role("button", name="Red").click()
    page.get_by_role("button", name="Highlight").click()
    page.get_by_role("dialog").get_by_role("button", name="Yellow").click()
    blocks = saved(docs, page, lambda found: "yellow" in str(found))
    assert [item["b"][0]["r"] for item in blocks[0]["items"]] == [
        [{"x": words, "i": 1, "u": 1, "s": 1, "c": "red", "m": "yellow"}] for words in ("one two", "three")
    ]
    press(page, "Remove looks")
    press(page, "Numbered list")
    press(page, "Alignment")
    page.get_by_role("dialog").get_by_role("button", name="Right").click()
    page.get_by_role("group", name="Looks of the text").get_by_role("button", name="Text", exact=True).click()
    page.get_by_role("dialog").get_by_role("button", name="Heading 2").click()
    wanted = [{"t": "h", "n": 2, "r": [words], "al": "right"} for words in ("one two", "three")]
    assert saved(docs, page, lambda found: found == wanted)
    page.keyboard.press("End")
    press(page, "Insert")
    page.get_by_role("dialog").get_by_role("button", name="Link").click()
    page.get_by_role("dialog").get_by_label("Address").fill("example.org")
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    link = {"x": "example.org", "href": "https://example.org"}
    assert saved(docs, page, lambda found: link in found[-1]["r"])


def test_a_table_is_made_filled_and_changed(open_page: OpenPage, docs: DocsAddon) -> None:
    page = write(open_page)
    area(page).click()
    press(page, "Insert")
    page.get_by_role("dialog").get_by_role("button", name="Table").click()
    page.get_by_role("dialog").get_by_role("button", name="Insert").click()
    expect(page.locator(".docs-text table")).to_be_visible()
    for words in ("a", "b", "c", "d"):
        page.keyboard.type(words)
        page.keyboard.press("Tab")
    tools = page.get_by_role("group", name="Table", exact=True)
    tools.get_by_role("button", name="Column right").click()
    tools.get_by_role("button", name="Row above").click()
    tools.get_by_role("button", name="Delete row").click()
    assert page.evaluate(CHECK_DESIGN) == []

    def cells(found: list[dict[str, Any]]) -> list[list[str]]:
        table = next((block for block in found if block["t"] == "table"), None)
        return [["".join(text_of(cell["b"])) for cell in row] for row in table["rows"]] if table else []

    wanted = [["a", "b", "", "c"], ["d", "", "", ""], ["", "", "", ""]]
    assert saved(docs, page, lambda found: cells(found) == wanted)
    tools.get_by_role("button", name="Delete table").click()
    assert saved(docs, page, lambda found: not cells(found))


def test_pages_show_where_the_paper_ends(open_page: OpenPage, docs: DocsAddon) -> None:
    text = [{"t": "p", "r": [f"Line {at}. " + "Some words follow here. " * 12]} for at in range(40)]
    document = docs.documents.save(
        {"title": "Long", "blocks": [*text, {"t": "page"}, {"t": "p", "r": ["Last"]}]}
    )
    page = open_page(f"#/docs/document/{document['id']}")
    expect(page.locator(".docs-count")).to_contain_text("about")
    press(page, "Show pages")
    expect(page.locator(".docs-count")).not_to_contain_text("about")
    sheets = page.locator(".docs-paper")
    count = sheets.count()
    assert count >= 3
    # No line lies between two sheets or on the edge of one.
    wrong = """() => { const sheets = [...document.querySelectorAll('.docs-paper')].map(item => item.getBoundingClientRect());
      return [...document.querySelectorAll('.docs-text > p')].map(item => item.getBoundingClientRect()).filter(box => !sheets.some(sheet => box.top > sheet.top + 20 && box.bottom < sheet.bottom - 20)).length; }"""
    assert page.evaluate(wrong) == 0
    page.reload()
    expect(sheets).to_have_count(count)


def test_another_device_was_faster(open_page: OpenPage, docs: DocsAddon) -> None:
    document = docs.documents.save({"title": "Shared", "blocks": [{"t": "p", "r": ["Start"]}]})
    page = open_page(f"#/docs/document/{document['id']}", expect="409")
    expect(area(page)).to_have_text("Start")
    docs.documents.save(
        {"id": document["id"], "version": document["version"], "blocks": [{"t": "p", "r": ["Other"]}]}
    )
    expect(area(page)).to_have_text("Other")  # Without changes here, the new text simply appears.
    now = docs.documents.get(document["id"])
    page.keyboard.press("Control+End")
    page.keyboard.type(" mine")
    docs.documents.save({"id": now["id"], "version": now["version"], "blocks": [{"t": "p", "r": ["Third"]}]})
    dialog = page.get_by_role("dialog", name="This document was changed on another device")
    dialog.get_by_role("button", name="Keep both").click()
    wait_for(lambda: number(page) != document["id"])
    assert saved(docs, page, lambda found: text_of(found) == ["Other mine"])
    assert text_of(docs.documents.get(document["id"])["blocks"]) == ["Third"]


def test_older_texts_come_back(open_page: OpenPage, docs: DocsAddon) -> None:
    document = docs.documents.save({"title": "Letter", "blocks": [{"t": "p", "r": ["First words"]}]})
    page = open_page(f"#/docs/document/{document['id']}")
    more = page.get_by_role("button", name="More")
    more.click()
    page.get_by_role("dialog").get_by_role("button", name="Versions").click()
    page.get_by_role("dialog").get_by_role("button", name="Keep this version").click()
    page.get_by_role("dialog", name="Keep this version").get_by_label("Name").fill("Before the change")
    page.get_by_role("dialog", name="Keep this version").get_by_role(
        "button", name="Keep", exact=True
    ).click()
    expect(page.get_by_text("Before the change")).to_be_visible()
    page.keyboard.press("Escape")
    area(page).click()
    page.keyboard.press("Control+a")
    page.keyboard.type("Everything new")
    assert saved(docs, page, lambda found: text_of(found) == ["Everything new"])
    more.click()
    page.get_by_role("dialog").get_by_role("button", name="Versions").click()
    page.get_by_role("dialog").get_by_role("button", name="Look at it").last.click()
    expect(page.get_by_role("dialog", name="Before the change")).to_contain_text("First words")
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="Take this version").click()
    expect(area(page)).to_have_text("First words")
    assert docs.documents.versions(document["id"])[0]["name"] == ""  # The text from before is kept, too.


def test_pictures_and_formatted_texts_are_pasted(open_page: OpenPage, docs: DocsAddon) -> None:
    page = write(open_page)
    area(page).click()
    paste = """([kind, words]) => { const data = new DataTransfer(); data.setData('text/plain', 'plain'); data.setData(kind, words);
      document.activeElement.dispatchEvent(new ClipboardEvent('paste', { clipboardData: data, bubbles: true, cancelable: true })); }"""
    harm = "<h2 onclick='alert(1)'>Title</h2><p>Some <b>bold</b><script>alert(1)</script> words</p><ul><li>One</li></ul>"
    page.evaluate(paste, ["text/html", harm])
    blocks = saved(docs, page, lambda found: len(found) >= 3)
    assert blocks[0] == {"t": "h", "n": 2, "r": ["Title"]}
    assert blocks[1]["r"] == ["Some ", {"x": "bold", "b": 1}, " words"]
    page.keyboard.press("Control+End")
    press(page, "Insert")
    page.get_by_role("dialog").get_by_role("button", name="Pictures").click()
    with page.expect_file_chooser() as chooser:
        page.get_by_role("dialog").get_by_role("button", name="From this device").click()
    chooser.value.set_files([{"name": "boat.png", "mimeType": "image/png", "buffer": picture(3, 400, 300)}])
    page.get_by_role("dialog").get_by_role("button", name="Insert").click()
    blocks = saved(docs, page, lambda found: any(block["t"] == "img" for block in found))
    shown = page.locator(".docs-text figure img")
    wait_for(lambda: shown.evaluate("item => item.naturalWidth") == 400)
    shown.click()
    tools = page.get_by_role("group", name="Picture", exact=True)
    tools.get_by_role("slider", name="Width").fill("50")
    tools.get_by_role("button", name="Description").click()
    page.get_by_role("dialog").get_by_label("What the picture shows").fill("A boat")
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    right = {"p": 50, "alt": "A boat"}
    assert saved(docs, page, lambda found: any(right.items() <= block.items() for block in found))
    assert page.evaluate(CHECK_DESIGN) == []


@pytest.mark.parametrize(
    "form", ["PDF", "Word document", "OpenDocument text", "Web page", "Markdown", "Plain text"]
)
def test_a_document_becomes_a_file(open_page: OpenPage, docs: DocsAddon, form: str) -> None:
    document = docs.documents.save({"title": "Everything", "blocks": BLOCKS})
    page = open_page(f"#/docs/document/{document['id']}")
    page.get_by_role("button", name="Save as a file").click()
    page.get_by_role("dialog").get_by_role("button", name=form).click()
    dialog = page.get_by_role("dialog", name="Save as a file")
    ready = dialog.get_by_role("region").get_by_role("button", name="Download")
    expect(ready).to_be_visible(timeout=60_000)
    assert page.evaluate(CHECK_DESIGN) == []
    with page.expect_download() as download:
        ready.click()
    assert download.value.suggested_filename.startswith("Everything.")


def test_writing_with_only_a_gamepad(open_page: OpenPage, docs: DocsAddon) -> None:
    page = open_page("#/docs")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    page.get_by_role("button", name="New document").wait_for()
    pad = Pad(page)
    pad.walk_to("New document")
    pad.press("A")
    expect(page.get_by_label("Title", exact=True)).to_be_focused()
    pad.press("DOWN")
    pad.go_to("Text of the document")
    pad.press("A")
    pad.type("Hi you")
    pad.press("START")
    assert text_of(saved(docs, page, lambda found: text_of(found) == ["Hi you"])) == ["Hi you"]
    pad.press("B")
    pad.press("X")
    pad.walk_to("Select")
    pad.press("A")
    pad.walk_to("Everything")
    pad.press("A")
    pad.press("X")
    pad.walk_to("Bold")
    pad.press("A")
    assert saved(docs, page, lambda found: found[0]["r"] == [{"x": "Hi you", "b": 1}])


@pytest.mark.parametrize("look", ["small-largest", "phone-wide-letters", "window-largest"])
def test_docs_fits_everywhere(open_page: OpenPage, docs: DocsAddon, look: str) -> None:
    options, prefs = LOOKS[look]
    document = docs.documents.save(
        {"title": "Everything together with a long title", "blocks": BLOCKS, "folder": "Travel and holidays"}
    )
    page = open_page("#/docs", **options)
    page.evaluate("prefs => localStorage.setItem('veil.prefs', JSON.stringify(prefs))", {"guideSeen": True, **prefs})  # fmt: skip
    page.reload()
    expect(page.get_by_text("Everything together")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == [], "list"
    page.goto(page.url.split("#")[0] + f"#/docs/document/{document['id']}")
    expect(area(page)).to_contain_text("On the next page")
    assert page.evaluate(CHECK_DESIGN) == [], "document"
    press(page, "Show pages")
    expect(page.locator(".docs-paper").first).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth - Math.min(innerWidth, screen.width)") <= 1
    press(page, "Show pages")
    for name in ("Text colour", "Alignment", "Insert"):
        press(page, name)
        expect(page.get_by_role("dialog")).to_be_visible()
        assert page.evaluate(CHECK_DESIGN) == [], name
        page.keyboard.press("Escape")


@pytest.mark.parametrize("language", ["es", "pt-BR"])
@pytest.mark.parametrize("look", ["small-largest", "phone-wide-letters"])
def test_the_translated_pages_fit(open_page: OpenPage, docs: DocsAddon, language: str, look: str) -> None:
    options, prefs = LOOKS[look]
    document = docs.documents.save({"title": "Todo", "blocks": BLOCKS})
    paper = docs.papers.make("Todo", [], (400, 300))
    page = open_page("#/docs", locale=language, **options)
    page.evaluate("prefs => localStorage.setItem('veil.prefs', JSON.stringify(prefs))", {"guideSeen": True, **prefs})  # fmt: skip
    page.reload()
    expect(page.locator(".docs-link")).to_have_count(2)
    assert page.evaluate(CHECK_DESIGN) == [], "list"
    start = page.url.split("#")[0]
    page.goto(f"{start}#/docs/document/{document['id']}")
    expect(page.locator(".docs-text")).to_contain_text("On the next page")
    page.locator(".docs-text td").first.click()
    assert page.evaluate(CHECK_DESIGN) == [], "document"
    page.goto(f"{start}#/docs/paper/{paper}")
    expect(page.locator(".docs-canvas")).to_be_visible()
    page.locator(".docs-bar .docs-tools > .button").nth(2).click()
    expect(page.locator(".docs-thing")).to_have_count(1)
    assert page.evaluate(CHECK_DESIGN) == [], "paper"


# Changes texts at random, as somebody could who presses every button, and looks whether something got lost.
SHAKE = """async ([seed, rounds]) => {
  const m = await import('/addons/docs/model.js'); const tables = await import('/addons/docs/tables.js');
  const rnd = n => { seed = (seed * 1103515245 + 12345) & 0x7fffffff; return (seed >> 8) % n; };
  const pick = list => list[rnd(list.length)];
  const run = () => pick(['ab ', 'word', { x: 'bold', b: 1 }, { x: 'red', c: 'red' }, { x: 'link', href: 'https://a.b/' }, { br: 1 }]);
  const text = () => ({ t: 'p', r: m.joined(Array.from({ length: rnd(4) }, run)) });
  const many = deep => Array.from({ length: 1 + rnd(3) }, () => block(deep));
  const block = deep => {
    const kind = rnd(deep > 2 ? 4 : 11);
    if (kind < 3) return text();
    if (kind === 3) return { t: 'h', n: 1 + rnd(3), r: m.joined([run()]) };
    if (kind === 4) return { t: 'pre', x: 'a\\nb' };
    if (kind === 5) return { t: 'img', src: 'x' };
    if (kind === 6) return { t: 'hr' };
    if (kind === 7) return { t: 'quote', b: many(deep + 1) };
    if (kind < 10) return { t: 'list', k: pick(['ul', 'ol', 'check']), items: Array.from({ length: 1 + rnd(3) }, () => ({ b: many(deep + 1) })) };
    return { t: 'table', rows: Array.from({ length: 1 + rnd(3) }, () => Array.from({ length: 2 }, () => ({ b: many(deep + 1) }))) };
  };
  const acts = {
    format: (b, s) => m.format(b, s, pick(['b', 'i', 'sup', 'all', 'c']), pick([undefined, 0, 1])), kind: (b, s) => m.kind(b, s, pick(['p', 'h1', 'h3', 'pre'])),
    align: (b, s) => m.align(b, s, pick(['left', 'center'])), quote: (b, s) => m.quote(b, s, !!rnd(2)), list: (b, s) => m.toggleList(b, s, pick(['ul', 'ol', 'check'])),
    outdent: m.outdent, indent: m.indent, remove: m.remove, write: (b, s) => m.write(b, s, pick(['x', 'new\\nline', ' '])), split: m.split,
    insert: (b, s) => m.insert(b, s, many(1)), table: (b, s) => tables.changeTable(b, s, pick(['above', 'below', 'left', 'right', 'row', 'column', 'table', 'head'])),
  };
  const keeps = ['format', 'kind', 'align', 'quote', 'list', 'outdent', 'indent'];
  const words = blocks => m.leavesOf(blocks).map(leaf => m.textOf(leaf.block)).join('').replaceAll('\\n', '');
  const problems = [];
  for (let round = 0; round < rounds && problems.length < 5; round += 1) {
    let blocks = m.normal(many(0));
    for (let step = 0; step < 4; step += 1) {
      const leaves = m.leavesOf(blocks);
      const place = () => { const leaf = rnd(leaves.length); return { leaf, at: rnd(m.size(leaves[leaf].block) + 1) }; };
      let [a, b] = [place(), place()];
      if (a.leaf > b.leaf || (a.leaf === b.leaf && a.at > b.at)) [a, b] = [b, a];
      const marked = { a, b: rnd(2) ? b : a }; const before = JSON.stringify(blocks); const name = pick(Object.keys(acts));
      const next = acts[name](blocks, marked);
      if (JSON.stringify(blocks) !== before) problems.push(`${name} changed the older text`);
      if (!next) continue;
      const now = m.leavesOf(next.blocks);
      if (JSON.stringify(m.normal(next.blocks)) !== JSON.stringify(next.blocks)) problems.push(`${name} is not tidy`);
      for (const spot of [next.marked.a, next.marked.b]) if (!now[spot.leaf] || spot.at < 0 || spot.at > m.size(now[spot.leaf].block)) problems.push(`${name} puts the cursor nowhere`);
      if (keeps.includes(name) && words(next.blocks) !== words(blocks)) problems.push(`${name} lost text`);
      if (name === 'remove' && m.isCaret(marked) && words(next.blocks) !== words(blocks)) problems.push('nothing was marked, but something is gone');
      blocks = next.blocks;
    }
  }
  return problems;
}"""


def test_no_change_loses_text(open_page: OpenPage) -> None:
    page = open_page("#/docs")
    for seed in (1, 2026):
        assert page.evaluate(SHAKE, [seed, 3000]) == []


def test_the_buttons_of_a_table_leave_room_for_the_text_on_a_phone(
    open_page: OpenPage, docs: DocsAddon
) -> None:
    cell = {"b": [{"t": "p", "r": ["one"]}]}
    made = docs.documents.save({"title": "Table", "blocks": [{"t": "table", "rows": [[cell, cell]]}]})
    page = open_page(f"#/docs/document/{made['id']}", **PHONE)
    area(page).get_by_text("one").first.click()
    above = page.get_by_role("button", name="Row above")
    expect(above).to_be_visible()
    assert page.locator(".docs-special").bounding_box()["height"] <= 80
    last = page.get_by_role("button", name="Delete table")
    last.focus()
    box = last.bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= 361
    assert page.evaluate(CHECK_DESIGN) == []
