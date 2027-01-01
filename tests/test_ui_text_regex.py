# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Patterns as blocks: taken apart, put together again, explained, tried and kept."""

from __future__ import annotations

import os
import random
from pathlib import Path
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad
from tests.helpers import Browser
from tests.test_ui_text_rules import rules
from tests.test_ui_text_tools import API, CLIPBOARD, DESKTOP, SMALL, area, expect, open_tool, press

__all__ = ["rules"]
PARSE = "async text => (await import('/regex.js')).parse(text)"
WRITE = "async pieces => (await import('/regex.js')).write(pieces)"
AGAIN = "async text => { const { parse, write } = await import('/regex.js'); const found = parse(text); return found && write(found); }"
EXPLAIN = """async text => { const { parse, explain } = await import('/regex.js');
  const flat = steps => steps.map(({ text, inside }) => (inside ? [text, flat(inside)] : text)); return flat(explain(parse(text))); }"""
# What a browser says about a pattern: whether it understands it, and what it finds.
FINDS = """([a, b, text]) => { const all = source => [...text.matchAll(new RegExp(source, 'gmu'))].map(found => [found.index, ...found]); return JSON.stringify(all(a)) === JSON.stringify(all(b)); }"""
SAME = [
    r"abc", r"^\d+$", r"a|b|c", r"(\d{4})-(\d{2})-(\d{2})", r"(?<year>\d{4})", r"[a-z0-9_]+", r"[^\s,;]{2,}", r"colou?r", r"(?:ab)+",
    r"\bword\b", r"(?<=\$)\d+(?:\.\d{2})?", r"(?<!\d)\d{3}(?!\d)", r"(\w+)\s\1", r"(?<a>x)\k<a>", r".*?;", r"a{2,5}?", r"\.\*\+\?\(\)\[\]\{\}\|\\\/\^\$",
    r"\n\t", r"\p{L}+\p{N}*", r"[\p{L}\p{N}_]+", r"\u{1F600}", r"\x41\u0042", r"(a(b(c)?)+|d)*", r"(?=.*\d)(?=.*[a-z]).{8,}", r"[\]\\]", r"[^]", r"\p{Lu}\p{Ll}+",
    r"", r"()", r"a||b", r"日本+",
]  # fmt: skip
BROKEN = ["(", ")", "[a", "*a", "a**", "(?<1", "(?", "a{2,1", "\\", "\\q", "^*", "(?=a)+", "\\k<", "{", "]", "(" * 30 + ")" * 30, "(?i)a"]  # fmt: skip


@pytest.mark.parametrize("pattern", SAME)
def test_a_pattern_is_the_same_after_being_blocks(rules: Any, pattern: str) -> None:
    again = rules.evaluate(AGAIN, pattern)
    text = "abc 2026-12-31 word colour color $12.50 xx the the a;b; (x) [] \\ 日本本 Anna aabb 123 dabcbcd Abcd1234 {}|^$./*+?\n\t😀 AB ,x-"
    assert again is not None and rules.evaluate(FINDS, [pattern, again, text]), (pattern, again)
    assert rules.evaluate(AGAIN, again) == again, "nothing changes any more"


@pytest.mark.parametrize("pattern", BROKEN)
def test_what_is_no_pattern_is_not_guessed(rules: Any, pattern: str) -> None:
    assert rules.evaluate(PARSE, pattern) is None


def test_whatever_somebody_types_ends_at_once(rules: Any) -> None:
    chance = random.Random(5)  # noqa: S311
    some = [
        "".join(chance.choices(r"ab1()[]{}?*+|\^$.,-<>=!:dwskpnu", k=chance.randrange(1, 60)))
        for _ in range(3000)
    ]
    wrong = rules.evaluate(
        """async all => { const { parse, write, explain, risky } = await import('/regex.js'); const began = performance.now(); const wrong = [];
          for (const text of all) { const found = parse(text); if (!found) continue; explain(found); risky(found);
            let fine = true; try { new RegExp(text, 'gmu'); } catch { fine = false; }
            if (fine) try { new RegExp(write(found), 'gmu'); } catch { wrong.push(text); } }
          return [wrong, performance.now() - began]; }""",
        [*some, "(" * 1000, "a" * 1000, "[" * 1000, "(a|" * 300],
    )
    assert wrong[0] == [] and wrong[1] < 3000


def test_blocks_become_a_pattern(rules: Any) -> None:
    def write(*pieces: dict[str, Any]) -> Any:
        return rules.evaluate(WRITE, list(pieces))

    assert (
        write({"is": "start"}, {"is": "set", "value": "digit", "min": 2, "max": 4}, {"is": "end"})
        == r"^\d{2,4}$"
    )
    assert write({"is": "text", "value": "a.b"}) == r"a\.b"
    assert write({"is": "text", "value": "ab", "min": 0, "max": None}) == "(?:ab)*"
    assert write({"is": "text", "value": "😀", "min": 1, "max": None, "lazy": True}) == "😀+?"
    assert write({"is": "one", "value": "a-z]["}) == r"[a-z\]\[]"
    assert write({"is": "one", "value": "^\\", "not": True}) == r"[^\^\\]"
    assert write({"is": "group", "kind": "catch", "name": "day", "inside": [{"is": "text", "value": "x"}, {"is": "or"}, {"is": "text", "value": "y"}], "min": 0, "max": 1}) == "(?<day>x|y)?"  # fmt: skip
    assert write({"is": "again", "value": "1"}, {"is": "text", "value": "2"}) == r"(?:\1)2"
    assert write({"is": "start", "min": 2, "max": 2}) == "^", "a place cannot come twice"
    ready = write({"is": "ready", "value": "emails"}, {"is": "text", "value": "!"})
    assert rules.evaluate(PARSE, ready) == [{"is": "ready", "value": "emails"}, {"is": "text", "value": "!"}]


def test_every_step_is_explained(rules: Any) -> None:
    assert rules.evaluate(EXPLAIN, r"^(?<year>\d{4})-([a-z]+|\.)?\s*$") == [
        "The beginning of a line",
        ["Group 1 “year”", ["Any digit: exactly 4 times"]],
        "The text “-”",
        [
            "Group 2: once or not at all",
            ["One of these characters: “a-z”: once or more often", "Or", "The text “.”"],
        ],
        "Any space, tab or new line: any number of times, or not at all",
        "The end of a line",
    ]
    assert rules.evaluate(EXPLAIN, r"((a)b)(c)")[1] == ["Group 3", ["The text “c”"]]
    assert rules.evaluate(EXPLAIN, r" a{2,}?\n")[0] == "The text “␣”"


def test_patterns_that_could_take_forever_are_named(rules: Any) -> None:
    ask = "async text => { const { parse, risky } = await import('/regex.js'); return risky(parse(text)); }"
    for pattern, risky in {r"(a+)+$": True, r"(?:\d*,)*x": True, r"(a{2,90})+": True, r"(\d{1,3}\.){3}": False, r"a+b+": False, r"(ab)+": False}.items():  # fmt: skip
        assert rules.evaluate(ask, pattern) is risky, pattern


@pytest.mark.parametrize(
    ("name", "yes", "no"),
    [("phones", ["+55 11 91234-5678", "(030) 123 456", "555-1234", "+1 (212) 555-0100"], ["12", "a1234", "2026"]),
     ("hex", ["0xFF", "#1a2b3c", "#fff"], ["dead", "#ab", "0xZZ", "x#abcdef1234"])],
)  # fmt: skip
def test_ready_made_patterns(rules: Any, name: str, yes: list[str], no: list[str]) -> None:
    ask = "async ([id, text]) => { const { QUICK } = await import('/quick.js'); return text.match(new RegExp(QUICK.find(item => item.id === id).find, 'gmui')); }"
    for text in yes:
        assert rules.evaluate(ask, [name, f"x {text}."]) == [text], text
    for text in no:
        assert rules.evaluate(ask, [name, text]) is None, text


def test_groups_get_places(rules: Any) -> None:
    found = rules.evaluate(
        """async () => { const { test } = await import('/patterns.js'); return test('ab-c ab-c xx', { find: '(a(b))-(c)|(x)(?=x)', replace: '', pattern: true, exact: true, words: false }); }"""
    )
    first = [[0, 1, 1, 0], [1, 2, 2, 0], [2, 3, 0, 0], [3, 4, 3, 0]]
    assert found["marks"] == [*first, *([a + 5, b + 5, group, 1] for a, b, group, _ in first), [10, 11, 4, 2]]


# --- Kept patterns ---


def kept(name: str = "Years", **more: Any) -> dict[str, Any]:
    return {
        "name": name,
        "pattern": r"\d{4}",
        "instead": "",
        "exact": False,
        "dot": True,
        "tags": ["dates"],
        **more,
    }


def test_patterns_are_kept_changed_and_deleted(browser: Browser) -> None:
    (one,) = browser.post(f"{API}/pattern", kept()).json["patterns"]
    assert one == {"id": one["id"], **kept()}
    browser.post(f"{API}/pattern", kept("cars"))
    changed = browser.post(f"{API}/pattern", kept("Dates", id=one["id"], tags=[])).json["patterns"]
    assert [item["name"] for item in changed] == ["cars", "Dates"] and changed[1]["tags"] == []
    assert [item["name"] for item in browser.post(f"{API}/pattern-delete", {"id": one["id"]}).json["patterns"]] == ["cars"]  # fmt: skip
    assert browser.post(f"{API}/pattern", kept(id=one["id"])).status == 404


@pytest.mark.parametrize(
    "wrong",
    [{"name": ""}, {"name": "x" * 61}, {"name": "a\nb"}, {"name": 5}, {"pattern": ""}, {"pattern": "x" * 1001}, {"pattern": None}, {"instead": "x" * 1001},
     {"instead": 1}, {"tags": "x"}, {"tags": ["x"] * 11}, {"tags": ["x" * 31]}, {"tags": [1]}, {"tags": [""]}, {"id": "1"}, {"id": True}, {"id": 2**70}],
)  # fmt: skip
def test_wrong_patterns_are_refused(browser: Browser, wrong: dict[str, Any]) -> None:
    assert browser.post(f"{API}/pattern", kept(**wrong)).status in (400, 404)
    assert browser.get(f"{API}/patterns").json["patterns"] == []


def test_not_endless_many_patterns(browser: Browser, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("veil.addons.text.memory.MAX_PATTERNS", 2)
    assert [browser.post(f"{API}/pattern", kept(str(number))).status for number in range(3)] == [
        200,
        200,
        400,
    ]


# --- On the page ---


def look(page: Any, name: str) -> None:
    if folder := os.environ.get("VEIL_SCREENS"):
        page.screenshot(path=Path(folder) / f"{name}.png", full_page=True)
    assert page.evaluate(CHECK_DESIGN) == [], name


def add(page: Any, block: str) -> None:
    press(page, "Add a block")
    page.get_by_role("dialog").get_by_role("button", name=block).first.click()


def done(page: Any) -> None:
    page.get_by_role("dialog").get_by_role("button", name="Done").click()


@pytest.mark.parametrize("size", [DESKTOP, SMALL], ids=["desktop", "small"])
def test_a_pattern_is_built_from_blocks(
    open_page: OpenPage, size: Any, request: pytest.FixtureRequest
) -> None:
    name = request.node.callspec.id
    page = open_page("#/text", **size, **CLIPBOARD)
    area(page).fill("Anna was born on 2001-04-30.\nBen: 1999-12-01")
    open_tool(page, "pattern")
    pattern = page.get_by_role("textbox", name="Pattern", exact=True)
    add(page, "A group")
    page.get_by_role("dialog").get_by_role("textbox", name="Name").fill("year")
    look(page, f"regex-group-{name}")
    done(page)
    press(page, "Open: Group “year”")
    add(page, "Any digit")
    expect(pattern).to_have_value(r"(?<year>\d)")
    press(page, "Change: Any digit")
    page.get_by_role("dialog").get_by_role("button", name="Something else").click()
    page.get_by_role("dialog").get_by_role("spinbutton", name="At least").fill("4")
    page.get_by_role("dialog").get_by_role("spinbutton", name="At most").fill("4")
    done(page)
    press(page, "Back")
    add(page, "A text")
    page.get_by_role("dialog").get_by_role("textbox", name="Text").fill("-")
    done(page)
    add(page, "Any digit")
    press(page, "Change: Any digit")
    page.get_by_role("dialog").get_by_role("button", name="Once or more often").click()
    done(page)
    expect(pattern).to_have_value(r"(?<year>\d{4})-\d+")
    expect(page.get_by_text("Found 2 times.")).to_be_visible()
    expect(page.locator(".tx-seen > mark.tx-group-1").first).to_have_text("2001")
    expect(page.locator(".tx-steps").first).to_contain_text("Any digit: exactly 4 times")
    look(page, f"regex-{name}")
    # Blocks can change their places, and what is typed becomes blocks.
    page.locator(".order > li").first.get_by_role("button", name="Down").click()
    expect(pattern).to_have_value(r"-(?<year>\d{4})\d+")
    pattern.fill(r"^(Ben|Anna)")
    expect(page.locator(".order > li")).to_have_count(2)
    pattern.fill(r"^(Ben")
    expect(page.get_by_text("This pattern cannot be shown as blocks.")).to_be_visible()
    pattern.fill(r"(a+)+$")
    expect(page.get_by_text("Something without a limit is inside")).to_be_visible()


def test_my_patterns_are_found_again(open_page: OpenPage) -> None:
    page = open_page("#/text", **DESKTOP)
    area(page).fill("a1b22")
    open_tool(page, "pattern")
    pattern = page.get_by_role("textbox", name="Pattern", exact=True)
    for source, name, tags in ((r"\d+", "Only numbers", "math, short"), ("[a-z]", "Only letters", "short")):
        pattern.fill(source)
        press(page, "Save this pattern")
        page.get_by_role("dialog").get_by_role("textbox", name="Name").fill(name)
        page.get_by_role("dialog").get_by_role("textbox", name="Tags").fill(tags)
        page.get_by_role("dialog").get_by_role("button", name="Save").click()
        expect(page.get_by_role("dialog")).to_have_count(0)
    page.reload()
    area(page).fill("a1b22")
    open_tool(page, "pattern")
    press(page, "My patterns")
    dialog = page.get_by_role("dialog")
    rows = dialog.locator(".tx-tools > li")
    expect(rows).to_have_count(2)
    dialog.get_by_role("button", name="math", exact=True).click()
    expect(rows).to_have_count(1)
    dialog.get_by_role("button", name="math", exact=True).click()
    dialog.get_by_role("searchbox").fill("letters")
    expect(rows).to_have_count(1)
    look(page, "regex-mine")
    dialog.get_by_role("searchbox").fill("")
    rows.filter(has_text="Only numbers").get_by_role("button").first.click()
    expect(pattern).to_have_value(r"\d+")
    expect(page.get_by_text("Found 2 times.")).to_be_visible()


def test_a_block_with_a_gamepad(open_page: OpenPage) -> None:
    page = open_page("#/text", **DESKTOP)
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    open_tool(page, "pattern")
    pad = Pad(page)
    page.get_by_role("button", name="Add a block").focus()
    pad.press("A")
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible()
    dialog.get_by_role("button", name="Any digit").focus()
    pad.press("A")
    expect(page.get_by_role("textbox", name="Pattern", exact=True)).to_have_value(r"\d")
    expect(page.get_by_role("button", name="Add a block")).to_be_focused()
