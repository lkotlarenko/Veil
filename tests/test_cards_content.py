# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a card may contain, whoever wrote it. The browser never gets HTML, only a tree of allowed elements."""

from __future__ import annotations

import json
import re
import time
from typing import Any

import pytest

from veil.addons.cards import markdown
from veil.addons.cards.content import MAX_DEPTH, MAX_NODES, Media, build, media_names, plain, to_html
from veil.addons.cards.template import Template, gap_numbers, without_gaps
from veil.addons.cards.typed import compare

# Everything the page knows how to build, see ui/content.js.
ELEMENTS = {
    "b",
    "i",
    "u",
    "s",
    "sub",
    "sup",
    "small",
    "mark",
    "br",
    "hr",
    "p",
    "div",
    "span",
    "h3",
    "h4",
    "h5",
    "h6",
    "ul",
    "ol",
    "li",
    "dl",
    "dt",
    "dd",
    "blockquote",
    "pre",
    "code",
    "kbd",
    "table",
    "thead",
    "tbody",
    "tfoot",
    "tr",
    "td",
    "th",
    "caption",
    "ruby",
    "rt",
    "rp",
    "details",
    "summary",
    "a",
    "img",
    "sound",
    "missing",
}
VALUES = {
    "look": r"gap|solved|typed|bold|italic|under", "tone": r"red|green|amber|blue", "center": r"True",
    "cols": r"\d\d?", "rows": r"\d\d?", "dir": r"rtl|ltr|auto", "lang": r"[A-Za-z0-9-]{2,35}",
    "href": r"https?://[^\s\"<>]+", "media": r"known", "name": r"(?s).*", "alt": r"(?s).*",
}  # fmt: skip


def find(name: str, kind: str) -> Media | None:
    return Media("known", kind) if name in {"sun.png", "a b.png", "hi.mp3"} else None


def walk(nodes: list[Any]) -> list[Any]:
    found = []
    for node in nodes:
        if not isinstance(node, str):
            found += [node, *walk(node[2])]
    return found


def check(tree: list[Any]) -> None:
    """Whatever comes in: only known elements with known, checked values come out."""
    for name, values, children in walk(tree):
        assert name in ELEMENTS and isinstance(children, list)
        for key, value in values.items():
            assert re.fullmatch(VALUES[key], str(value)), (key, value)


HOSTILE = [
    "<script>alert(1)</script>", "<ScRiPt src=//evil.example/x.js></sCrIpT >", "<svg onload=alert(1)>x</svg>",
    "<svg><script>alert(1)</script></svg>", "<img src=x onerror=alert(1)>", "<img src=sun.png onerror=alert(1)>",
    "<img src='https://evil.example/track.gif'>", "<img src=//evil.example/a.png>", "<img src='data:image/svg+xml,x'>",
    "<img srcset='https://evil.example/a 1x'>", "<a href='javascript:alert(1)'>x</a>",
    "<a href=' java\tscript:alert(1)'>x</a>", "<a href='&#106;avascript:alert(1)'>x</a>",
    "<a href='data:text/html,<script>alert(1)</script>'>x</a>", "<a href='vbscript:x'>x</a>",
    "<a href='https://user:pass@evil.example/'>x</a>", "<a href='/api/logout'>x</a>", "<a href='//evil.example'>x</a>",
    "<iframe src=//evil.example></iframe>", "<iframe srcdoc='<script>alert(1)</script>'></iframe>",
    "<object data=x></object>", "<embed src=x>", "<style>@import url(//evil.example/a.css)</style>",
    "<div style='background:url(https://evil.example/?a)'>x</div>", "<div style='position:fixed;inset:0'>x</div>",
    "<link rel=stylesheet href=//evil.example/a.css>", "<meta http-equiv=refresh content='0;url=//evil.example'>",
    "<base href=//evil.example/>", "<form action=//evil.example><input name=q><button>x</button></form>",
    "<body onload=alert(1)>", "<div id=app class=veil-dialog data-x=1 onclick=alert(1)>x</div>",
    "<math><mtext><table><mglyph><style><img src=x onerror=alert(1)>", "<noscript><p title='</noscript><img src=x onerror=alert(1)>'>",
    "<template><script>alert(1)</script></template>", "<!--><img src=x onerror=alert(1)>-->", "<![CDATA[<script>alert(1)</script>]]>",
    "<?php echo 1 ?>", "<textarea><img src=x onerror=alert(1)></textarea>", "<xmp><script>alert(1)</script></xmp>",
    "<video src=//evil.example/a.mp4 autoplay></video>", "<audio src=//evil.example/a.mp3 autoplay></audio>",
    "<b <script>alert(1)</script>", "<<script>alert(1)//<</script>", "<img src=\"x\0\" onerror=alert(1)>",
    "<p lang='\"><script>' dir='x'>a</p>", "<td colspan=99999999 rowspan=-1>x</td>", "[sound:../../etc/passwd]",
    "[sound:https://evil.example/a.mp3]", "<font color='red;background:url(//evil.example)'>x</font>",
    "<a href='https://ok.example/\" onclick=\"alert(1)'>x</a>",
]  # fmt: skip


@pytest.mark.parametrize("html", HOSTILE)
def test_hostile_html_never_becomes_more_than_allowed_elements(html: str) -> None:
    for text in (html, f"before {html} after", html * 3, html.replace(">", ""), f"<b>{html}</b>"):
        tree = build(text, find)
        check(tree)
        # The way out for other programs is as clean, and so is the way through the editor.
        again = build(to_html(tree), find)
        check(again)
        assert (
            "alert(1)" not in to_html(tree)
            or "&lt;" in to_html(tree)
            or "script" not in to_html(tree).lower()
        )
        check(build(markdown.to_html(markdown.from_html(text)), find))
        # As own text, everything stays visible, and nothing of it works.
        own = build(markdown.to_html(text), find)
        check(own)
        assert not [
            node for node in walk(own) if node[0] == "a" and "evil" in node[1]["href"] and "](" not in text
        ]


def test_code_inside_of_dropped_elements_does_not_become_text() -> None:
    for name in ("script", "style", "svg", "iframe", "object", "template", "textarea", "math"):
        assert plain(build(f"a<{name}>secret()</{name}>b")) == "ab"
        assert plain(build(f"a<{name}>secret()")) == "a"


@pytest.mark.parametrize(
    ("html", "tree"),
    [
        ("a <b>c</b><br>", ["a ", ["b", {}, ["c"]], ["br", {}, []]]),
        ("<img src=sun.png alt=Sun>", [["img", {"media": "known", "name": "sun.png", "alt": "Sun"}, []]]),
        ("<img src='a%20b.png'>", [["img", {"media": "known", "name": "a b.png", "alt": ""}, []]]),
        ("<img src=gone.png>", [["missing", {"name": "gone.png"}, []]]),
        ("<img src='https://evil.example/a.png'>", [["missing", {"name": ""}, []]]),
        ("x[sound:hi.mp3]", ["x", ["sound", {"media": "known", "name": "hi.mp3"}, []]]),
        ("<a href=https://ok.example/a>b</a>", [["a", {"href": "https://ok.example/a"}, ["b"]]]),
        ("<span style='color: #c00; font-weight: bold'>x</span>", [["span", {"tone": "red", "look": "bold"}, ["x"]]]),
        ("<p dir=rtl lang=ar>x</p>", [["p", {"dir": "rtl", "lang": "ar"}, ["x"]]]),
        ("&lt;b&gt; &amp;", ["<b> &"]),
    ],
)  # fmt: skip
def test_what_cards_need_stays(html: str, tree: list[Any]) -> None:
    assert build(html, find) == tree


def test_size_and_depth_are_limited() -> None:
    start = time.monotonic()
    deep = build("<div>" * 50_000 + "x")
    node: Any = deep
    depth = 0
    while node and not isinstance(node[0], str):
        node, depth = node[0][2], depth + 1
    assert depth <= MAX_DEPTH + 1
    assert len(walk(build("<b>x</b>" * 60_000))) <= MAX_NODES
    json.dumps(deep)
    for text in ("[sound:" * 30_000, "<a " * 60_000, "<!--" * 50_000, "&" * 200_000, "{{c1::" * 30_000, "`*_~=" * 40_000,
                 "![](" * 40_000, "> - " * 40_000):  # fmt: skip
        build(text)
        build(markdown.to_html(text))
        without_gaps(text)
        Template("{{cloze:Text}}", "{{cloze:Text}}", 1).sides({"Text": text}, {})
    assert time.monotonic() - start < 20


BROKEN = (
    "<a ", "<a b=", "<a b='", '<a b="', "<a b='<c d=\"", "<!--", "<!", "<?", "</", "</a", "</a ", "<", "<a/", "<a =", "<a b ",
    "<script>", "<script></", "<style><", "<svg>", "<title>", "&", "&#", "&#9", "&#x", "<a b=&", "<!-->", "<a>",
)  # fmt: skip


def test_reading_takes_no_longer_than_the_text_is_long() -> None:
    """Python's own reader is not used, because some versions need hours for this."""

    def seconds(text: str) -> float:
        start = time.perf_counter()
        build(text)
        return time.perf_counter() - start

    for text in BROKEN:
        for end in ("", ">", "'>", '">', "-->"):
            length = 400_000 // len(text)
            assert seconds(text * length + end) < 3, text
    assert plain(build("a&#" + "9" * 10_000 + ";b")) == "a\ufffdb"
    assert plain(build("a<b title='&#x" + "f" * 10_000 + ";'>b")) == "ab"


@pytest.mark.parametrize(
    ("html", "tree"),
    [
        ("a < b, c<3 & d", ["a < b, c<3 & d"]),
        ("a<!-- <b>x</b> -->b<!doctype html><?php x ?></ x>c", ["abc"]),
        ("a<!-- never ends <b>x</b>", ["a"]),
        ("a<b title='never ends>x</b>", ["a"]),
        ("<B\nTITLE = '>' Dir=rtl dir=ltr/>x</B >y", [["b", {"dir": "rtl"}, ["x"]], "y"]),
        ("<script>if (a<b) '</b>' </SCRIPT>x", ["x"]),
        ("<b/>x", [["b", {}, ["x"]]]),
        ("x<", ["x<"]),
        ("x</", ["x</"]),
    ],
)
def test_strange_html_is_read_like_in_a_browser(html: str, tree: list[Any]) -> None:
    assert build(html) == tree


def test_names_of_media_are_found() -> None:
    assert media_names("<img src=a.png>[sound:b.mp3]<img src='https://x.example/a.png'>") >= {
        "a.png",
        "b.mp3",
    }


# --- Markdown ---


@pytest.mark.parametrize(
    ("text", "html"),
    [
        ("**a** *b* ~~c~~ ==d== `e`", "<div><b>a</b> <i>b</i> <s>c</s> <mark>d</mark> <code>e</code></div>"),
        ("a\nb", "<div>a<br>b</div>"),
        ("# A", "<h3>A</h3>"),
        ("- a\n- b", "<ul><li>a</li><li>b</li></ul>"),
        ("1. a\n2. b", "<ol><li>a</li><li>b</li></ol>"),
        ("> a", "<blockquote><div>a</div></blockquote>"),
        ("a < b && c > d", "<div>a &lt; b &amp;&amp; c &gt; d</div>"),
        ("2 * 3 * 4, snake_case_name", "<div>2 * 3 * 4, snake_case_name</div>"),
        (r"\*a\*", "<div>*a*</div>"),
        ("H<sub>2</sub>O <red>x</red>", "<div>H<sub>2</sub>O <red>x</red></div>"),
        ("[a](https://ok.example/)", '<div><a href="https://ok.example/">a</a></div>'),
        ("[a](javascript:x)", "<div>[a](javascript:x)</div>"),
        ("```\n<b>\n```", "<pre>&lt;b&gt;</pre>"),
    ],
)
def test_markdown(text: str, html: str) -> None:
    assert markdown.to_html(text) == html


@pytest.mark.parametrize(
    "html",
    ["<b>casa</b> [sound:hi.mp3]", "house<br><img src=\"a%20b.png\">", "<ul><li>a</li><li>b</li></ul>",
     "2 * 3 * 4 &lt;b&gt; snake_case", "<div>a</div><div>b</div>", "<i>a</i><b>b</b>", "{{c1::Sun::star}} x",
     "# no heading", "- no list", "1. no list", "&gt; no quote", "+ 1", "un<b>believ</b>able", "<b><i>x</i></b>",
     "<b>a</b><b>b</b>", "a<br>- b<br>2) c", "<b>a</b>_", "<i>a </i>b", "=<mark>a</mark>=", "-5 <b>°C</b>", "<span style='color:red'>x</span> y"],
)  # fmt: skip
def test_imported_cards_can_be_edited_without_code(html: str) -> None:
    text = markdown.from_html(html)
    assert "<div" not in text and "style=" not in text and "&lt;" not in text
    tree, before = build(markdown.to_html(text), find), build(html, find)
    assert plain(tree) == plain(before)
    for name in ("b", "i", "ul", "ol", "h3", "blockquote"):  # Nothing became something else.
        assert ([node[0] for node in walk(tree)].count(name) > 0) == (
            [node[0] for node in walk(before)].count(name) > 0
        )
    assert markdown.from_html(markdown.to_html(text)) == text  # Stays the same from now on.


# --- Templates and gaps ---


def test_gaps() -> None:
    text = "The {{c1::Sun::star}} is {{c2::hot}} and {{c1::big}}."
    assert gap_numbers(text) == {1, 2}
    assert without_gaps(text) == "The Sun is hot and big."
    sides = Template("{{cloze:Text}}", "{{cloze:Text}}<br>{{More}}", 1).sides({"Text": text, "More": "m"}, {})
    assert sides.front == "The <veil-gap>star</veil-gap> is hot and <veil-gap>…</veil-gap>."
    assert sides.back == "The <veil-solved>Sun</veil-solved> is hot and <veil-solved>big</veil-solved>.<br>m"
    assert Template("{{cloze:Text}}", "", 3).sides({"Text": text}, {}).empty


def test_gaps_inside_of_each_other() -> None:
    text = "{{c1::a {{c2::b}} c}}"
    assert gap_numbers(text) == {1, 2} and without_gaps(text) == "a b c"
    assert Template("{{cloze:Text}}", "", 2).sides({"Text": text}, {}).front == "a <veil-gap>…</veil-gap> c"


@pytest.mark.parametrize("text", ["{{c1::never ends", "}}", "{{c0::x}}", "{{c999::x}}", "{{c1:x}}", "{{}}"])
def test_what_is_no_gap_stays_text(text: str) -> None:
    assert gap_numbers(text) == set() and without_gaps(text) == text


def test_fields_are_never_read_as_templates() -> None:
    """A field that looks like a template must not reach other fields."""
    sides = Template("{{Front}}", "{{FrontSide}}|{{Back}}", 1).sides(
        {"Front": "{{Back}}{{Deck}}{{#Back}}x{{/Back}}", "Back": "{{Front}}"}, {"Deck": "secret"}
    )
    assert sides.front == "{{Back}}{{Deck}}{{#Back}}x{{/Back}}"
    assert sides.back == f"{sides.front}|{{{{Front}}}}" and "secret" not in sides.front


def test_template_conditions_and_special_fields() -> None:
    template = Template("{{#A}}a{{A}}{{/A}}{{^A}}none{{/A}} {{Deck}}", "{{text:A}}{{hint:B}}", 1)
    assert template.sides({"A": "<br>", "B": ""}, {"Deck": "<x>"}).front == "none &lt;x&gt;"
    sides = template.sides({"A": "<b>1</b>", "B": "h"}, {"Deck": "d"})
    assert sides.front == "a<b>1</b> d"
    assert sides.back == "1<details><summary>B</summary>h</details>"


def test_a_card_that_repeats_itself_does_not_grow_without_end() -> None:
    field = "x" * 60_000
    assert len(Template("{{A}}" * 1000, "{{FrontSide}}" * 1000, 1).sides({"A": field}, {}).back) <= 400_000


# --- Typed answers ---


@pytest.mark.parametrize(
    ("typed", "wanted", "right", "mine", "correct"),
    [
        ("casa", "casa", True, [("same", "casa")], [("same", "casa")]),
        ("  casa ", "casa", True, [("same", "casa")], [("same", "casa")]),
        ("cosa", "casa", False, [("same", "c"), ("wrong", "o"), ("same", "sa")],
         [("same", "c"), ("missing", "a"), ("same", "sa")]),
        ("cas", "casa", False, [("same", "cas")], [("same", "cas"), ("missing", "a")]),
        ("", "a", False, [], [("missing", "a")]),
        ("Casa", "casa", False, [("wrong", "C"), ("same", "asa")], [("missing", "c"), ("same", "asa")]),
        ("cafe\u0301", "café", True, [("same", "café")], [("same", "café")]),
        ("<b>", "<b>", True, [("same", "<b>")], [("same", "<b>")]),
    ],
)  # fmt: skip
def test_a_typed_answer_is_compared_letter_by_letter(
    typed: str, wanted: str, right: bool, mine: list[Any], correct: list[Any]
) -> None:
    assert compare(typed, wanted) == {"right": right, "typed": mine, "wanted": correct}


def test_long_answers_are_compared_quickly() -> None:
    start = time.monotonic()
    compare("ab" * 5000, "ba" * 5000)
    assert time.monotonic() - start < 5
