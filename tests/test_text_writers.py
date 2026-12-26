# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Texts that go out as Markdown and come back, the names of colours, and what a browser may send as a text."""

from __future__ import annotations

from typing import Any

import pytest

from veil.core.errors import Problem
from veil.core.text.checked import Checker, web_link
from veil.core.text.colours import INKS, PAINTS, ink_name, paint_name
from veil.core.text.markdown_reader import MarkdownReader
from veil.core.text.markdown_writer import MarkdownWriter


def p(*runs: Any) -> dict[str, Any]:
    return {"t": "p", "r": list(runs)}


def listed(kind: str, *items: list[dict[str, Any]], **more: Any) -> dict[str, Any]:
    return {"t": "list", "k": kind, "items": [{"b": item} for item in items], **more}


TEXT = [
    {"t": "h", "n": 2, "r": ["A plan with *stars* and [brackets]"]},
    p("One ", {"x": "bold", "b": 1}, " and ", {"x": "slanted", "i": 1}, ", ", {"x": "both", "b": 1, "i": 1}, " and ", {"x": "gone", "s": 1}, "."),
    p({"x": "Veil", "href": "https://veil.example/a_b?c=1"}, " with ", {"x": "a `tick`", "code": 1}, " and ", {"x": "yellow", "m": "yellow"}),
    p("First line", {"br": 1}, "Second line"),
    p("# no heading"), p("1. no list"), p("- no list either"), p("> no quote"), p("snake_case and _this_ and 2 * 3 * 4 <b>"),
    listed("ul", [p("One")], [p("Two"), listed("ol", [p("a")], [p("b")])], [p("Three")]),
    listed("ul", [p("Another list")]),
    listed("ol", [p("x")], start=3),
    {"t": "list", "k": "check", "items": [{"b": [p("Milk")], "on": 1}, {"b": [p("Bread")]}]},
    {"t": "quote", "b": [p("Said"), p("twice")]},
    {"t": "pre", "x": "def a():\n    return '```'\n\n# end"},
    {"t": "table", "rows": [[{"b": [p("Day")], "h": 1}, {"b": [p("Meal | drink")], "h": 1}], [{"b": [p("Monday")]}, {"b": []}]]},
    {"t": "hr"},
    p("The end"),
]  # fmt: skip


def test_a_text_survives_markdown() -> None:
    written = MarkdownWriter().write(TEXT)
    assert MarkdownReader(web_link).read(written) == TEXT, written
    assert MarkdownWriter().write(MarkdownReader(web_link).read(written)) == written


def test_the_closest_colour_is_found() -> None:
    assert [ink_name(value) for value in ("#FF0000", "rgb(10, 20, 200)", "0f0", "darkred", "#000", "auto", "#808080", "rgba(255,0,0,0)")] == [
        "red", "blue", "green", "red", "", "", "gray", ""]  # fmt: skip
    assert [ink_name(value) for value in INKS.values()] == list(INKS)
    assert [paint_name(value) for value in PAINTS.values()] == list(PAINTS)
    assert [paint_name(value) for value in ("yellow", "cyan", "white", "none", "#ff0000")] == ["yellow", "blue", "", "", "pink"]  # fmt: skip


def test_only_known_pieces_get_through() -> None:
    checker = Checker(lambda key: key == "own", 100, 1000)
    sent = [
        {"t": "p", "r": ["a\x00b", {"x": "c", "b": True, "style": "x", "c": "red", "m": "nope", "href": "javascript:alert(1)"}, {"img": "own"}, 7], "onclick": "x", "al": "center"},
        {"t": "script", "x": "alert(1)"}, {"t": "img", "src": "../../etc/passwd"}, {"t": "img", "src": "own", "p": 50, "w": "9", "al": "right"},
        {"t": "h", "n": 99, "r": "text"}, "x", None, {"t": "list", "k": "evil", "items": [{"b": [{"t": "p", "r": ["d"]}], "on": "yes"}, 3]}, {"t": "table", "rows": [[]]},
    ]  # fmt: skip
    assert checker.check(sent) == [
        {"t": "p", "r": ["ab", {"x": "c", "b": 1, "c": "red"}], "al": "center"},
        {"t": "img", "src": "own", "p": 50, "al": "right"},
        {"t": "h", "r": [], "n": 1},
        {"t": "list", "k": "ul", "items": [{"b": [{"t": "p", "r": ["d"]}], "on": 1}]},
    ]
    assert Checker(lambda _key: True, 9, 9).check({"t": "p"}) == []
    assert Checker(lambda _key: True, 9, 9).check([{"t": []}, {"t": {"t": "p"}}, {}]) == []


def test_a_text_has_a_limit() -> None:
    with pytest.raises(Problem, match="too long"):
        Checker(lambda _key: True, 100, 10).check([{"t": "p", "r": ["x" * 11]}])
    with pytest.raises(Problem, match="too long"):
        Checker(lambda _key: True, 5, 100).check([{"t": "hr"}] * 6)
    deep: Any = {"t": "p", "r": ["x"]}
    for _ in range(500):
        deep = {"t": "quote", "b": [deep]}
    assert len(str(Checker(lambda _key: True, 1000, 100).check([deep]))) < 1000


@pytest.mark.parametrize("address", ["javascript:alert(1)", " JaVaScRiPt:x", "data:text/html,x", "//evil", "/etc/passwd", "file:///x", "https://a b", 'https://a"onload=', "vbscript:x", "https://x" + "y" * 3000])  # fmt: skip
def test_links_only_lead_outside(address: str) -> None:
    assert web_link(address) == ""
