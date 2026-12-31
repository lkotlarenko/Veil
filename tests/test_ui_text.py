# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Text in a real browser: its rules, attacks on them, and its page with every kind of input."""

from __future__ import annotations

import base64
import re
from pathlib import Path
from typing import Any

import pytest

from tests.browser import (  # type: ignore[attr-defined]
    CHECK_DESIGN,
    FAKE_PAD,
    OpenPage,
    Pad,
    playwright,
)
from veil.app import Application

expect = playwright.expect
DESKTOP = {"viewport": {"width": 1280, "height": 800}}
PHONE = {"viewport": {"width": 360, "height": 740}, "has_touch": True, "is_mobile": True}
CLIPBOARD = {"permissions": ["clipboard-read", "clipboard-write"]}
CLEAN = "async text => (await import('/addons/text/hidden.js')).clean(text)"
FAMILY, HEART, KEYCAP = "👩\u200d👩\u200d👧", "❤\ufe0f", "1\ufe0f\u20e3"
SCOTLAND = "🏴" + "".join(chr(0xE0000 + ord(letter)) for letter in "gbsct") + "\U000e007f"


def area(page: Any) -> Any:
    return page.get_by_role("textbox", name="Your text")


def tool(page: Any, name: str) -> None:
    page.get_by_role("group", name="Tools").get_by_role("button", name=name, exact=True).click()


def press(page: Any, name: str) -> None:
    page.get_by_role("button", name=name, exact=True).click()


def write(page: Any, text: str) -> None:
    area(page).fill(text)


# --- The rules ---


@pytest.mark.parametrize(
    ("dirty", "tidy", "groups"),
    [
        ("a\u200bb\u2060c\ufeffd\u00ade", "abcde", ["zero"]),
        ("a\u202fb\u00a0c\u2009d\u3000e", "a b c d e", ["space"]),
        ("\u202eabc\u202c \u2066x\u2069 \u200ey", "abc x y", ["direction"]),
        ("hi" + "".join(chr(0xE0000 + ord(c)) for c in "secret") + "!", "hi!", ["tag"]),
        ("😀" + "".join(chr(0xE0100 + n) for n in range(40)) + "!", "😀!", ["variation"]),
        ("a\ufe0fb 7\ufe0f", "ab 7", ["variation"]),
        ("a\x00b\x07c\x1bd\x7fe\x9ff", "abcdef", ["control"]),
        ("a\u2028b\u2029c\x0bd\x85e", "a\nb\nc\nd\ne", ["line"]),
        ("Cafe\u0301 a\u0303o A\u030a \u1112\u1161\u11ab", "Café ão Å 한", ["accent"]),
        ("So \ue200cite\ue202turn0search1\ue201.", "So .", ["marker"]),
        ("a\u200db", "ab", ["zero"]),
        ("cafe\u200b\u0301", "café", ["zero", "accent"]),
        ("👩\u200d", "👩", ["zero"]),
        ("🏴" + "".join(chr(0xE0000 + ord(c)) for c in "data") + "\U000e007f", "🏴", ["tag"]),
        ("half \ud83d end", "half  end", ["control"]),
    ],
    ids=["zero", "space", "direction", "tag", "variation", "stray", "control", "line", "accent", "marker",
         "joiner", "between", "last", "flag", "half"],
)  # fmt: skip
def test_what_is_hidden_is_found_and_removed(
    open_page: OpenPage, dirty: str, tidy: str, groups: list[str]
) -> None:
    page = open_page("#/text")
    # Halves of characters cannot be passed to a browser as they are.
    result = page.evaluate(
        "async codes => (await import('/addons/text/hidden.js')).clean(String.fromCharCode(...codes))",
        [
            int.from_bytes(data, "little")
            for data in re.findall(rb"(?s)..", dirty.encode("utf-16-le", "surrogatepass"))
        ],
    )
    assert result["text"] == tidy
    assert [group["id"] for group in result["removed"]] == groups


@pytest.mark.parametrize(
    "text",
    [
        "Olá, ação, coração, você, às três; pêssego! “Aspas” – e… reticências?",
        f"{FAMILY} {HEART} {KEYCAP} {SCOTLAND} 👍🏽 🏳\ufe0f\u200d🌈 🇧🇷 ©\ufe0f ⌨\ufe0e",
        "می\u200cخواهم क्\u200dष שלום\u200f.",
        "line one\n\n\tindented\r\n" + "日本\u3000語 葛\U000e0100",
        "x < y && a - b * 'c' \\ /* */ \N{EM DASH} naïve Ångström",
    ],
    ids=["words", "emoji", "scripts", "spaces", "code"],
)
def test_what_belongs_there_stays(open_page: OpenPage, text: str) -> None:
    result = open_page("#/text").evaluate(CLEAN, text)
    assert result == {"text": text, "removed": []}


def test_the_whole_toolkit(open_page: OpenPage) -> None:
    page = open_page("#/text")
    act = "async ([name, text]) => (await import('/addons/text/tidy.js')).ACTIONS[name](text)"
    for name, before, after in [
        ("trim", "  a  \n\t b\n", "a\nb"),
        ("spaces", "a   b\t\tc", "a b c"),
        ("empty", "a\n\n  \nb\n", "a\nb\n"),
        ("twice", "b\na\n\nb\n\na", "b\na\n\n"),
        ("a-z", "pear\nÁgua\nbanana", "Água\nbanana\npear"),
        ("z-a", "a\nc\nb\n", "c\nb\na\n"),
        ("natural", "file10\nfile9\nfile1", "file1\nfile9\nfile10"),
        ("length", "ccc\na\nbb", "a\nbb\nccc"),
        ("curly", "\"Hi\" it's ('ok')", "“Hi” it’s (‘ok’)"),
        ("straight", "“Hi” it’s «ok»", '"Hi" it\'s "ok"'),
        ("tags", "<h1>A &amp; B</h1><p>x<br>y</p><script>evil()</script> 1 < 2", "A & B\nx\ny\n 1 < 2"),
        ("lower", "ÁBC", "ábc"),
        ("upper", "ação", "AÇÃO"),
        ("sentence", "HELLO WORLD. IS IT? “YES”\nágua 3.5 kg", "Hello world. Is it? “Yes”\nÁgua 3.5 kg"),
        ("title", "the água é boa, it's", "The Água É Boa, It's"),
        ("camel", "my file-name", "myFileName"),
        ("snake", "myFile Name", "my_file_name"),
        ("kebab", "XMLHttp Request", "xml-http-request"),
        ("slug", "Olá, Coração & Straße!", "ola-coracao-strasse"),
    ]:
        assert page.evaluate(act, [name, before]) == after, name
    convert = "async ([name, text]) => { try { return (await import('/addons/text/convert.js')).CONVERSIONS[name](text); } catch (e) { return `! ${e.message}`; } }"
    for name, before, after in [
        ("base64", "Olá 👍", "T2zDoSDwn5GN"),
        ("from-base64", "T2zDoSDw\nn5GN", "Olá 👍"),
        ("from-base64", "T2z*", "! This is not complete Base64. Check that nothing is missing."),
        ("from-base64", "/9j/4AAQ", "! This Base64 holds a file or other data, not text."),
        ("address", "a b&ç/", "a%20b%26%C3%A7%2F"),
        ("from-address", "a+b%26%C3%A7", "a b&ç"),
        ("html", "<a href=\"x\">'&", "&lt;a href=&quot;x&quot;&gt;&#39;&amp;"),
        ("from-html", "&lt;b&gt; &eacute; &#233; &#x1F44D; &nope; &yuml;&copy;", "<b> é é 👍 &nope; ÿ©"),
        ("json", '{"id":12345678901234567890,"a":[],"b":[1,{"c":null}]}',
         '{\n  "id": 12345678901234567890,\n  "a": [],\n  "b": [\n    1,\n    {\n      "c": null\n    }\n  ]\n}'),
        ("json-short", ' { "a" : [ 1 , "x y" ] } ', '{"a":[1,"x y"]}'),
        ("json", '{"a": 1,\n "b" 2}', "! A colon is missing. Look at line 2, character 6."),
        ("json", "[1, 2", "! The end is missing. Look at line 1, character 6."),
        ("json", "{'a': 1}", "! This is not valid JSON. Look at line 1, character 2."),
    ]:  # fmt: skip
        assert page.evaluate(convert, [name, before]) == after, (name, before)


def test_comparing(open_page: OpenPage) -> None:
    compare = "async ([a, b, loose]) => (await import('/addons/text/diff.js')).compare(a, b, loose)"
    page = open_page("#/text")
    before, after = "one\ntwo old words\nthree\nfour", "one\ntwo new words\nthree\nfour\nfive"
    result = page.evaluate(compare, [before, after, False])
    assert (result["less"], result["more"]) == (1, 2)
    assert [row["kind"] for row in result["rows"]] == ["same", "less", "more", "same", "same", "more"]
    marked = [[piece["text"] for piece in row["pieces"] if piece["changed"]] for row in result["rows"][1:3]]
    assert marked == [["old"], ["new"]]
    same = page.evaluate(compare, ["A  b", "a b", True])
    assert (same["less"], same["more"]) == (0, 0)
    # Whatever the difference is, both texts can be put together again from the result.
    texts = ["\n".join(str(n * k % 7) for n in range(40)) for k in range(1, 7)]
    for left in texts:
        for right in texts:
            rows = page.evaluate(compare, [left, right, False])["rows"]
            if any(row["kind"] == "gap" for row in rows):
                continue
            lines = [(row["kind"], "".join(piece["text"] for piece in row["pieces"])) for row in rows]
            assert "\n".join(text for kind, text in lines if kind != "more") == left
            assert "\n".join(text for kind, text in lines if kind != "less") == right


# --- Attacks ---


def test_a_pattern_that_never_ends_is_stopped(open_page: OpenPage) -> None:
    page = open_page("#/text")
    write(page, "a" * 5000 + "!")
    tool(page, "Find")
    page.get_by_text("Pattern", exact=True).click()
    page.get_by_role("textbox", name="Find", exact=True).fill("(a+)+$")
    # The page keeps working meanwhile.
    assert page.evaluate("() => new Promise(done => { const s = performance.now(); setTimeout(() => done(performance.now() - s), 50); })") < 1000  # fmt: skip
    expect(page.get_by_text("This pattern takes too long", exact=False)).to_be_visible(timeout=8000)
    expect(page.get_by_role("button", name="Replace all")).to_be_disabled()
    page.get_by_role("textbox", name="Find", exact=True).fill("a!")
    expect(page.get_by_text("Found once.")).to_be_visible()


def test_a_text_can_never_become_a_part_of_the_page(open_page: OpenPage) -> None:
    page = open_page("#/text")
    evil = "<img src=x onerror=window.hacked=1><script>window.hacked=1</script>\u200b<svg onload=window.hacked=1>"
    write(page, evil)
    page.get_by_role("button", name="1 hidden character. Show them").click()
    expect(page.locator(".tx-reveal mark")).to_have_text("U+200B")
    press(page, "Back to writing")
    tool(page, "Find")
    page.get_by_role("textbox", name="Find", exact=True).fill("img")
    expect(page.locator(".tx-hit")).to_have_count(1)
    tool(page, "Compare")
    page.get_by_role("textbox", name="The other text").fill("<b onclick=x>" + evil)
    page.get_by_role("button", name="Compare", exact=True).last.click()
    expect(page.get_by_role("heading", name="What is different")).to_be_visible()
    tool(page, "Convert")
    press(page, "Show every character")
    expect(page.locator(".tx-chars tbody tr").first).to_contain_text("U+003C")
    assert page.evaluate("() => [window.hacked, document.querySelectorAll('.addon-text img, .addon-text script').length]") == [None, 0]  # fmt: skip


def test_large_and_hostile_texts_do_not_stop_the_page(open_page: OpenPage) -> None:
    page = open_page("#/text")
    slow = page.evaluate("""async () => {
      const { ACTIONS } = await import('/addons/text/tidy.js');
      const { CONVERSIONS } = await import('/addons/text/convert.js');
      const { clean } = await import('/addons/text/hidden.js');
      const size = 300_000;
      const texts = { spaces: ' '.repeat(size) + 'x', lines: '\\n '.repeat(size / 2), open: '<'.repeat(size), tag: '<a ="'.repeat(size / 5),
        quotes: '."'.repeat(size / 2), signs: '&a'.repeat(size / 2), capitals: 'aB'.repeat(size / 2), marks: 'e' + '\\u0301'.repeat(size), brackets: '['.repeat(size),
        zero: '\\u200b\\u200c'.repeat(size / 2), flags: '🏴' + '\\u{e0067}'.repeat(size / 2), joiners: '👍' + '🏻\\u200d'.repeat(size / 3), markers: '\\ue200'.repeat(size) };
      const found = [];
      for (const [text, value] of Object.entries(texts)) {
        for (const [name, run] of [...Object.entries(ACTIONS), ...Object.entries(CONVERSIONS), ['clean', clean]]) {
          const start = performance.now();
          try { run(value); } catch (error) { if (!/Look at line|no JSON/.test(error.message) && name !== 'from-base64' && name !== 'from-address') found.push(`${name} ${text}: ${error}`); }
          if (performance.now() - start > 2500) found.push(`${name} ${text}: ${performance.now() - start}`);
        }
      }
      return found;
    }""")
    assert slow == []
    huge = page.evaluate("""async () => {
      const { formatJson } = await import('/addons/text/convert.js');
      const { replaceAll } = await import('/addons/text/find.js');
      const tried = [() => formatJson('['.repeat(1e6), '  '), () => formatJson('['.repeat(150) + '1,'.repeat(9e5), '  '),
        () => replaceAll('a'.repeat(1e6), { find: 'a', replace: 'b'.repeat(1000), pattern: false, exact: false, words: false })];
      return tried.map(run => { try { run(); return 'done'; } catch (error) { return error.message; } });
    }""")
    assert "inside each other" in huge[0]
    assert "2,000,000" in huge[1] and "2,000,000" in huge[2]


def test_too_much_text_is_refused_and_never_cut(open_page: OpenPage) -> None:
    page = open_page("#/text", **CLIPBOARD)
    write(page, "start ")
    page.evaluate("() => navigator.clipboard.writeText('x'.repeat(2_000_001))")
    press(page, "Paste")
    expect(page.get_by_text("Text can have up to 2,000,000 characters here.")).to_be_visible()
    assert area(page).input_value() == "start "
    area(page).focus()
    page.keyboard.press("Control+v")
    assert area(page).input_value() == "start "


# --- The page ---


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_a_text_is_checked_and_cleaned(open_page: OpenPage, theme: str, size: dict[str, Any]) -> None:
    page = open_page("#/text", color_scheme=theme, **size, **CLIPBOARD)

    def check(place: str) -> None:
        assert page.evaluate(CHECK_DESIGN) == [], place

    check("empty")
    page.evaluate(
        "text => navigator.clipboard.writeText(text)",
        f"Olá\u200b mundo\u202f{HEART} {FAMILY}\nCafe\u0301\u200b\u200b",
    )
    press(page, "Paste")
    expect(page.get_by_text("5 hidden or unusual characters found.")).to_be_visible()
    expect(page.get_by_text(re.compile(r"^21 characters · 3 words · 2 lines"))).to_be_visible()
    expect(page.get_by_text("Zero width space U+200B ×3", exact=False)).to_be_visible()
    check("found")
    page.get_by_role("button", name="5 hidden characters. Show them").click()
    marks = page.locator(".tx-reveal mark")
    expect(marks).to_have_text(["U+200B", "U+202F", "é split", "U+200B ×2"])
    press(page, "Next")
    expect(page.get_by_text("1 of 4: Zero width space")).to_be_visible()
    check("shown")
    page.get_by_role("switch", name=re.compile("^Unusual spaces")).click()
    press(page, "Clean the text")
    expect(page.get_by_text(re.compile(r"^Cleaned: Characters without a width \(3\), Split accents \(1\)\."))).to_be_visible()  # fmt: skip
    press(page, "Back to writing")
    assert area(page).input_value() == f"Olá mundo\u202f{HEART} {FAMILY}\nCafé"
    press(page, "Undo")
    assert area(page).input_value().count("\u200b") == 3
    press(page, "Redo")
    press(page, "Copy")
    assert page.evaluate("() => navigator.clipboard.readText()") == f"Olá mundo\u202f{HEART} {FAMILY}\nCafé"
    for name in ("Clean up", "Letters", "Find", "Compare", "Convert"):
        tool(page, name)
        check(name)


def test_only_the_marked_part_changes(open_page: OpenPage) -> None:
    page = open_page("#/text")
    write(page, "one two three")
    area(page).evaluate("field => field.setSelectionRange(4, 7)")
    tool(page, "Letters")
    press(page, "ALL CAPITALS")
    expect(page.get_by_text("Only the marked part was changed.", exact=False)).to_be_visible()
    expect(area(page)).to_have_value("one TWO three")
    press(page, "all small")
    expect(area(page)).to_have_value("one two three")
    area(page).press("Control+z")
    expect(area(page)).to_have_value("one TWO three")
    area(page).press("Control+Shift+z")
    expect(area(page)).to_have_value("one two three")
    press(page, "all small")
    expect(page.get_by_text("Nothing to change.")).to_be_visible()


def test_finding_and_replacing(open_page: OpenPage) -> None:
    page = open_page("#/text")
    write(page, "Cat, cat and category\n" + "filler\n" * 200 + "the last cat")
    page.keyboard.press("Tab")
    tool(page, "Find")
    find = page.get_by_role("textbox", name="Find", exact=True)
    find.fill("cat")
    expect(page.get_by_text("Found 4 times.")).to_be_visible()
    page.get_by_text("Whole words only").click()
    expect(page.get_by_text("Found 3 times.")).to_be_visible()
    page.locator(".folder", has_text="the last").click()
    assert (
        area(page).evaluate("f => f.value.slice(f.selectionStart, f.selectionEnd) + (f.scrollTop > 500)")
        == "cattrue"
    )
    page.get_by_role("textbox", name="Replace with").fill("$1dog")
    press(page, "Replace all")
    expect(page.get_by_text("Replaced 3 times.")).to_be_visible()
    assert area(page).input_value().startswith("$1dog, $1dog and category\n")
    press(page, "Undo")
    page.get_by_text("Pattern", exact=True).click()
    find.fill("(c)(at)")
    page.get_by_role("textbox", name="Replace with").fill("$2$1$$")
    expect(page.get_by_text("Found 3 times.")).to_be_visible()
    press(page, "Replace all")
    expect(page.get_by_text("Replaced 3 times.")).to_be_visible()
    assert area(page).input_value().startswith("atC$, atc$ and")
    find.fill("(")
    expect(page.get_by_text("does not understand this pattern", exact=False)).to_be_visible()


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_seeing_what_is_different(open_page: OpenPage, size: dict[str, Any]) -> None:
    page = open_page("#/text", **size)
    write(page, "one\ntwo old words here\nthree")
    tool(page, "Compare")
    press(page, "Take your text")
    write(page, "one\ntwo new words here\nthree\nfour")
    page.get_by_role("button", name="Compare", exact=True).last.click()
    expect(page.get_by_role("heading", name="What is different")).to_be_focused()
    expect(page.get_by_text("1 line is only in the other text (−), and 2 only in yours (+).")).to_be_visible()
    expect(page.locator(".tx-diff mark")).to_have_text(["old", "new"])
    for never in ("They are very different", "The first 2,000 lines"):
        expect(page.get_by_text(never, exact=False)).to_have_count(0)
    assert page.evaluate(CHECK_DESIGN) == []
    other = "One below the other" if size is DESKTOP else "Side by side"
    press(page, other)
    expect(page.locator(".tx-diff mark")).to_have_text(["old", "new"])
    assert page.evaluate(CHECK_DESIGN) == []


def test_files_of_this_device_and_of_drop(open_page: OpenPage, filled: Application, tmp_path: Path) -> None:
    page = open_page("#/text")
    write(page, "typed before")
    sent: list[str] = []
    page.on("request", lambda request: sent.append(request.url))
    path = tmp_path / "windows.txt"
    path.write_bytes(b"\xef\xbb\xbfcaf\xc3\xa9\r\nsecond\r\n")
    press(page, "Open")
    with page.expect_file_chooser() as chooser:
        page.get_by_role("button", name="From this device").click()
    chooser.value.set_files(path)
    expect(page.get_by_text("Opened “windows.txt”", exact=False)).to_be_visible()
    assert area(page).input_value() == "\ufeffcafé\nsecond\n"
    expect(page.get_by_text("Byte order mark U+FEFF", exact=False)).to_be_visible()
    assert not [url for url in sent if "upload" in url or "text/save" in url]
    press(page, "Clean the text")

    press(page, "Save")
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("textbox", name="Name").fill("clean")
    with page.expect_download() as download:
        press(page, "Save on this device")
    assert download.value.suggested_filename == "clean.txt"
    assert Path(download.value.path()).read_bytes() == "café\r\nsecond\r\n".encode()
    press(page, "Save")
    press(page, "Usual")
    press(page, "Save to Drop")
    expect(page.get_by_text("Saved “clean.txt” to Drop.")).to_be_visible()

    write(page, "")
    press(page, "Open")
    page.get_by_role("button", name="From Drop").click()
    page.get_by_role("dialog").get_by_role("button", name="clean.txt").click()
    press(page, "Use 1 file")
    expect(page.get_by_text("Opened “clean.txt”", exact=False)).to_be_visible()
    assert area(page).input_value() == "café\nsecond\n"

    page.goto(re.sub("#.*", "#/drop", page.url))
    page.get_by_role("button", name="Use clean.txt").click()
    page.get_by_role("dialog").get_by_role("button", name="Open as text").click()
    expect(area(page)).to_have_value("café\nsecond\n")


@pytest.mark.parametrize(
    ("data", "text"),
    [(b"caf\xe9", "café"), ("café".encode("utf-16"), "café"), (b"\x89PNG\r\n\x1a\n\0\0\0\r", None), (b"x" * 2_000_001, None)],
    ids=["old", "wide", "picture", "large"],
)  # fmt: skip
def test_other_kinds_of_files(open_page: OpenPage, data: bytes, text: str | None) -> None:
    page = open_page("#/text")
    result = page.evaluate(
        "async bytes => { const { decode } = await import('/addons/text/versions.js');"
        " try { return decode(Uint8Array.from(atob(bytes), c => c.charCodeAt(0)).buffer).text; } catch { return null; } }",
        base64.b64encode(data).decode(),
    )
    assert result == text


def test_the_text_never_leaves_the_browser(open_page: OpenPage) -> None:
    page = open_page("#/text")
    sent: list[str] = []
    page.on("request", lambda request: sent.append(f"{request.method} {request.url} {request.post_data}"))
    write(page, "my secret\u200b text")
    press(page, "Clean the text")
    for name in ("Clean up", "Letters", "Find", "Compare", "Convert"):
        tool(page, name)
    press(page, "Text to Base64")
    expect(area(page)).to_have_value("bXkgc2VjcmV0IHRleHQ=")
    # Only that the tool was opened is counted, for the statistics of this person.
    opened = '/api/navigation/opened {"addon":"text"}'
    sent = [
        line for line in sent if not (line.startswith("POST http://127.0.0.1:") and line.endswith(opened))
    ]
    assert not [line for line in sent if "secret" in line or not line.startswith("GET")]
    # Only the look of the page is kept in the browser.
    assert page.evaluate("() => [...Object.keys(localStorage), ...Object.keys(sessionStorage)]") in (
        [],
        ["veil.prefs"],
    )
    assert "secret" not in page.evaluate("() => JSON.stringify([localStorage, sessionStorage])")


def test_nothing_but_a_gamepad(open_page: OpenPage) -> None:
    page = open_page("#/text")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(area(page)).to_be_visible()
    pad = Pad(page)
    pad.go_to("Your text", ("DOWN", "UP"))
    pad.press("A")
    pad.type("ab  c")
    pad.press("START")
    expect(area(page)).to_have_value("ab  c")
    pad.press("RB")
    expect(page.get_by_role("button", name="Clean up")).to_be_focused()
    pad.walk_to("Single spaces")
    pad.press("A")
    expect(area(page)).to_have_value("ab c")
    pad.press("Y")
    pad.press("A")
    pad.type("b")
    pad.press("START")
    expect(page.get_by_text("Found once.")).to_be_visible()
    pad.press("X")
    expect(page.get_by_role("region", name="Text with its hidden characters")).to_be_focused()
    pad.press("X")
    expect(area(page)).to_be_focused()
    pad.go_to("Undo", ("UP", "RIGHT", "LEFT"))
    pad.press("A")
    expect(area(page)).to_have_value("ab  c")


def test_leaving_the_page_in_the_middle_of_a_task_is_no_fault(open_page: OpenPage) -> None:
    page = open_page("#/text")
    write(page, "some words")
    tool(page, "Convert")
    page.evaluate("""() => {
      [...document.querySelectorAll('button')].find(item => item.textContent.includes('Show every character')).click();
      location.hash = '#/math';
    }""")
    expect(page.get_by_role("heading", name="Math", exact=True).first).to_be_visible()
    page.wait_for_timeout(300)  # open_page fails if the page reports a problem.
