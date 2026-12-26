# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The shared format for formatted texts: what the readers understand, and what never gets through."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

import pytest

from veil.core.text.blocks import MAX_DEPTH, find, length, plain_text, split, units, walk
from veil.core.text.css import Sheet, declared
from veil.core.text.html_reader import HtmlReader, as_html
from veil.core.text.markdown_reader import MarkdownReader
from veil.core.text.plain_reader import decode, read_plain


def html(text: str, sheet: str = "", **more: Any) -> list[dict[str, Any]]:
    looks = Sheet()
    looks.read(sheet)
    return HtmlReader(lambda key: key, lambda address: address if address.startswith("#") else "", looks, **more).read(as_html(text)).blocks  # fmt: skip


def markdown(text: str) -> list[dict[str, Any]]:
    return MarkdownReader(lambda address: address if address.startswith("https://") else "").read(text)


def test_html_becomes_blocks_with_looks() -> None:
    assert html("<h2>A  <b>title</b></h2><p align=center>one<br>two <i>three</i></p><hr>") == [
        {"t": "h", "n": 2, "r": ["A title"]},
        {"t": "p", "al": "center", "r": ["one", {"br": 1}, "two ", {"x": "three", "i": 1}]},
        {"t": "hr"},
    ]


def test_open_ends_and_wrong_order_lose_nothing() -> None:
    blocks = html(
        "<ul><li>one<li>two<ol start=4><li>deep</ol></ul><table><tr><td>a<td colspan=2>b<tr><th>c</table><p>x<p>y"
    )
    assert [block["t"] for block in blocks] == ["list", "table", "p", "p"]
    assert blocks[0]["items"][1]["b"][1] == {"t": "list", "k": "ol", "start": 4, "items": [{"b": [{"t": "p", "r": ["deep"]}]}]}  # fmt: skip
    assert blocks[1]["rows"] == [[{"b": [{"t": "p", "r": ["a"]}]}, {"b": [{"t": "p", "r": ["b"]}], "cs": 2}], [{"b": [{"t": "p", "r": ["c"]}], "h": 1}]]  # fmt: skip


def test_what_stands_above_a_word_stays_with_it() -> None:
    (block,) = html("<p><ruby>漢<rt>かん</rt>字<rp>(</rp><rt>じ</rt><rp>)</rp></ruby>です</p>")
    assert block["r"][:2] == [{"x": "漢", "ruby": "かん"}, {"x": "字", "ruby": "じ"}]
    assert plain_text([block]) == "漢字です"


def test_only_known_words_of_a_style_sheet_count() -> None:
    sheet = "/* x */ @media print { p { display:none } } .q, em.r{font-style:italic!important} p.hide{display:none} .z{background:url(https://evil.example)} h1 b{color:red}"
    blocks = html("<p class='q'>a</p><p class=hide>secret</p><p class=z>c</p><p style='text-align:right;font-weight:700'>d</p>", sheet)  # fmt: skip
    assert blocks == [{"t": "p", "r": [{"x": "a", "i": 1}]}, {"t": "p", "r": ["c"]}, {"t": "p", "al": "right", "r": [{"x": "d", "b": 1}]}]  # fmt: skip
    assert declared("position:fixed;content:'x';behavior:url(x)") == {}


def test_colours_only_pass_as_names_that_veil_knows() -> None:
    known = {"red": "red"}
    text = "<p style='color:red'>a</p><p style='color:expression(alert(1))'>b</p><p><mark>c</mark></p>"
    blocks = html(text, colour=lambda value: known.get(value, ""))
    assert blocks[0]["r"] == [{"x": "a", "c": "red"}] and blocks[1]["r"] == ["b"]


@pytest.mark.parametrize("bad", [
    "<script>alert(1)</script>", "<img src=x onerror=alert(1)>", "<svg/onload=alert(1)>", "<style>@import 'x'</style>", "<iframe srcdoc='<script>alert(1)</script>'>",
    "<a href='javascript:alert(1)'>x</a>", "<math><mi xlink:href='javascript:alert(1)'>", "<noscript><p title='</noscript><img src=x onerror=alert(1)>'>", "<template><img src=x onerror=alert(1)></template>",
    "<table><td background='javascript:alert(1)'>x", "<!--><img src=x onerror=alert(1)>-->", "<scr<script>ipt>alert(1)</script>",
])  # fmt: skip
def test_every_result_only_has_known_parts(bad: str) -> None:
    allowed = {"t", "n", "r", "al", "b", "k", "items", "rows", "x", "src", "alt", "ids", "start", "on", "h", "cs", "rs"}  # fmt: skip
    looks = {
        "x",
        "b",
        "i",
        "u",
        "s",
        "sup",
        "sub",
        "code",
        "sc",
        "m",
        "c",
        "href",
        "ruby",
        "img",
        "br",
        "alt",
    }
    for block in walk(html(f"<p>good</p>{bad}<p>end</p>")):
        assert set(block) <= allowed
        assert block["t"] in {"p", "h", "quote", "note", "list", "table", "pre", "img", "hr", "page"}
        for run in block.get("r", ()):
            assert isinstance(run, str) or (set(run) <= looks and not run.get("href", "#").startswith("java"))


def test_depth_and_length_have_a_limit() -> None:
    deep = html("<blockquote>" * 500 + "<p>in</p>")

    def depth(blocks: list[dict[str, Any]]) -> int:
        return 1 + max((depth(block["b"]) for block in blocks if "b" in block), default=0)

    assert depth(deep) <= MAX_DEPTH + 1 and "in" in plain_text(deep)
    json.dumps(deep)


@pytest.mark.parametrize("piece", ["`", "[", "*", "_a", "> ", "- ", "\n- a", "![a](", "\\", "| a ", "<", "<i>", "<table>", "&", "a{", "/*", "x  \n", "# ", "~"])  # fmt: skip
def test_hostile_repetition_takes_no_long_time(piece: str) -> None:
    readers: list[Callable[[str], object]] = [markdown, html, read_plain, lambda text: Sheet().read(text)]
    begin = time.process_time()
    for read in readers:
        read(piece * 40_000)
    assert time.process_time() - begin < 12


def test_markdown_in_all_its_parts() -> None:
    text = "Title\n=====\nA *b* **c** ~~d~~ ==e== `f*g*` \\*h snake_case_x\n\n1. one\n2. two\n   - deep\n\n- [ ] open\n- [x] done\n\n> quote\n\n| a | b |\n|:--|--:|\n| 1 | x \\| y |\n\n```js\n<b>\n```\n---\n[l](https://a.example) [m](javascript:x) <u>raw</u>"
    blocks = markdown(text)
    assert [block["t"] for block in blocks] == ["h", "p", "list", "list", "quote", "table", "pre", "hr", "p"]
    assert blocks[1]["r"] == ["A ", {"x": "b", "i": 1}, " ", {"x": "c", "b": 1}, " ", {"x": "d", "s": 1}, " ", {"x": "e", "m": "yellow"}, " ", {"x": "f*g*", "code": 1}, " *h snake_case_x"]  # fmt: skip
    assert blocks[2]["items"][1]["b"][1]["k"] == "ul"
    assert blocks[3]["k"] == "check" and [item.get("on") for item in blocks[3]["items"]] == [None, 1]
    assert blocks[5]["rows"][1][1]["b"][0]["r"] == ["x | y"]
    assert blocks[6]["x"] == "<b>"
    assert blocks[8]["r"] == [{"x": "l", "href": "https://a.example"}, " m <u>raw</u>"]


def test_plain_text_in_different_encodings() -> None:
    assert (
        decode("ação".encode("cp1252"))
        == decode("ação".encode())
        == decode("ação".encode("utf-16"))
        == "ação"
    )
    assert [block["t"] for block in read_plain("Capítulo 1\n\nEra uma vez.\n\n***\n\nFim.")] == ["h", "p", "hr", "p"]  # fmt: skip


def test_places_are_counted_like_a_browser_does() -> None:
    assert units("a🌊b") == 4 and units("漢字") == 2
    blocks = markdown("one 🌊\n\n- two waves\n\n`three`")
    assert length(blocks) == 6 + 9 + 5
    assert [(start, finish) for start, finish, *_ in find(blocks, "WAVES", 5)] == [(10, 15)]
    assert find(blocks, "", 5) == [] and len(find(markdown("aa " * 50), "a", 7)) == 7


def test_long_texts_are_cut_between_blocks() -> None:
    blocks = markdown("\n\n".join(["x" * 100] * 50))
    parts = list(split(blocks, 1000, lambda _block: False))
    assert [len(part) for part in parts] == [10] * 5 and [block for part in parts for block in part] == blocks
