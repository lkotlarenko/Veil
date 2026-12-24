# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The safe view of Markdown: what it shows, and what no text can make it do."""

from __future__ import annotations

from typing import Any

import pytest

from tests.browser import OpenPage

DRAW = """async text => { const { markdown } = await import('/kit/markdown.js'); return markdown(text).innerHTML; }"""
ATTACK = """async texts => {
  const { markdown, linked, plainText } = await import('/kit/markdown.js');
  const allowed = new Set('DIV P H3 H4 H5 H6 HR BR UL OL LI BLOCKQUOTE PRE CODE STRONG EM S A INPUT SPAN TABLE THEAD TBODY TR TH TD'.split(' '));
  const names = new Set(['class', 'href', 'target', 'rel', 'type', 'disabled', 'data-line', 'aria-label', 'tabindex', 'role', 'scope', 'start', 'checked']);
  window.hit = 0;
  const wrong = [];
  for (const text of texts) {
    const box = document.createElement('div');
    box.append(markdown(text, { check: () => {} }), ...linked(text).map(item => (item instanceof Node ? item : String(item))));
    document.body.append(box);
    for (const element of box.querySelectorAll('*')) {
      if (!allowed.has(element.tagName)) wrong.push(`${text}: ${element.tagName}`);
      for (const { name, value } of element.attributes) {
        if (!names.has(name)) wrong.push(`${text}: ${name}`);
        if (name === 'href' && !/^https?:\\/\\//.test(value)) wrong.push(`${text}: ${value}`);
        if (name === 'class' && !/^(markdown|md-(task|check|code|table)|check|)$/.test(value)) wrong.push(`${text}: class ${value}`);
      }
      if (element.tagName === 'A' && (element.rel !== 'noopener noreferrer' || element.target !== '_blank')) wrong.push(`${text}: rel`);
      element.dispatchEvent(new Event('error')); element.dispatchEvent(new Event('load')); element.dispatchEvent(new MouseEvent('mouseover'));
    }
    plainText(text);
    box.remove();
  }
  await new Promise(done => setTimeout(done, 100));
  return [wrong, window.hit];
}"""


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("# A\n\ntext **bold** *it* _it_ ~~no~~ `a*b*`", "<h3>A</h3><p>text <strong>bold</strong> <em>it</em> <em>it</em> <s>no</s> <code>a*b*</code></p>"),
        ("one\ntwo", "<p>one<br>two</p>"),
        ("snake_case_name 2 * 3 * 4 a*b", "<p>snake_case_name 2 * 3 * 4 a*b</p>"),
        ("- a\n- b\n  - c\n1. x\n2. y", '<ul><li class="">a</li><li class="">b<ul><li class="">c</li></ul></li></ul><ol start="1"><li class="">x</li><li class="">y</li></ol>'),
        ("7) x", '<ol start="7"><li class="">x</li></ol>'),
        ("> a\n> - b", '<blockquote><p>a</p><ul><li class="">b</li></ul></blockquote>'),
        ("---", "<hr>"), ("***bold***", "<p><strong><em>bold</em></strong></p>"), (r"\*a\*", "<p>*a*</p>"),
        ("|a|b|\n|-|:-:|\n|1|2|3|", '<div class="md-table" tabindex="0" role="group" aria-label="Table"><table><thead><tr><th scope="col">a</th><th scope="col">b</th></tr></thead><tbody><tr><td>1</td><td>2</td></tr></tbody></table></div>'),
        ("[a](https://b.example/c)", '<p><a href="https://b.example/c" target="_blank" rel="noopener noreferrer">a</a></p>'),
        ("(see https://b.example/c_(d)).", '<p>(see <a href="https://b.example/c_(d)" target="_blank" rel="noopener noreferrer">https://b.example/c_(d)</a>).</p>'),
        ("[a](javascript:alert(1))", "<p>[a](javascript:alert(1))</p>"),
        ("![a](https://b.example/x.png)", '<p><a href="https://b.example/x.png" target="_blank" rel="noopener noreferrer">a</a></p>'),
        ("<b>a</b> &lt;", "<p>&lt;b&gt;a&lt;/b&gt; &amp;lt;</p>"),
    ],
)  # fmt: skip
def test_markdown_becomes_elements(open_page: OpenPage, text: str, shown: str) -> None:
    assert open_page().evaluate(DRAW, text) == shown


def test_code_and_boxes(open_page: OpenPage) -> None:
    page = open_page()
    shown = page.evaluate(DRAW, "```js\nif (a < b) {\n\n  # no\n```\n- [ ] one\n- [x] **two**")
    assert "<code>if (a &lt; b) {\n\n  # no</code>" in shown
    assert 'data-line="5"' in shown and 'data-line="6"' in shown and 'aria-label="two"' in shown
    assert page.evaluate(
        """async () => { const { setCheck } = await import('/kit/markdown.js');
        return [setCheck('a\\n- [ ] b\\n  1. [X] c', 1, true), setCheck('- [ ] a [ ]', 0, true), setCheck('- [x] b', 0, false), setCheck('text [ ]', 0, true), setCheck('a', 9, true)]; }"""
    ) == ["a\n- [x] b\n  1. [X] c", "- [x] a [ ]", "- [ ] b", "text [ ]", "a"]


def test_pictures_are_only_shown_where_somebody_shows_them(open_page: OpenPage) -> None:
    text = "a ![cat](image:0123456789abcdef0123456789abcdef) b"
    page = open_page()
    assert page.evaluate(DRAW, text) == f"<p>{text}</p>"
    shown = "async text => (await import('/kit/markdown.js')).markdown(text, { picture: (id, name) => `${name} ${id.length}` }).innerHTML"
    assert page.evaluate(shown, text) == "<p>a cat 32 b</p>"


def test_plain_text_has_no_signs(open_page: OpenPage) -> None:
    text = "# Title\n\n- [x] done\n- [ ] open\n* dot\n> said\n```\ncode\n```\n**a** [b](https://c.example)"
    shown = open_page().evaluate("async text => (await import('/kit/markdown.js')).plainText(text)", text)
    assert shown == "Title\n\n☑ done\n☐ open\n• dot\nsaid\ncode\na b (https://c.example)"


ATTACKS = [
    "<script>hit = 1</script>", "<svg onload=hit=1>", "<img src=x onerror=hit=1>", "<style>*{display:none}</style>", "<iframe src=javascript:hit=1>",
    "[a](javascript:hit=1)", "[a](JaVaScRiPt:hit=1)", "[a](java\nscript:hit=1)", "[a](\x01javascript:hit=1)", "[a](data:text/html,<script>hit=1</script>)", "[a](vbscript:hit)",
    "[a](//evil.example)", "[a](/api/logout)", "[a](#/settings)", "[a](blob:x)", "[a](file:///etc/passwd)", "[a](https://user:pw@evil.example)", "https://a@evil.example",
    '[a](https://b.example/"onmouseover="hit=1)', "https://b.example/\"onmouseover=\"hit=1", "[a](https://b.example 'x\" onclick=\"hit=1')", "[<img src=x onerror=hit=1>](https://b.example)",
    "![x](x) ![x](https://b.example/a.png)", "`<img src=x onerror=hit=1>`", "```\"><script>hit=1</script>\n<svg onload=hit=1>\n```", "# <img src=x onerror=hit=1>", "|<img src=x onerror=hit=1>|b|\n|-|-|\n|<svg onload=hit=1>|c|",
    "- [ ] <img src=x onerror=hit=1>", "- [x] [a](javascript:hit=1)", "> <script>hit=1</script>", "<a href='javascript:hit=1'>a</a>", "&#106;avascript:hit=1", "[a](&#106;avascript:hit=1)",
    "[[a](https://b.example)](https://c.example)", "[a https://b.example](https://c.example)", "<math><mtext><img src=x onerror=hit=1>", "a{color:red;background:url(https://b.example)}", "style=\"position:fixed\"",
]  # fmt: skip


def test_no_text_runs_loads_or_changes_anything(open_page: OpenPage) -> None:
    page = open_page()
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    wrong, hit = page.evaluate(
        ATTACK, [*ATTACKS, "\n\n".join(ATTACKS), "\n".join(f"> - {text}" for text in ATTACKS)]
    )
    assert wrong == [] and hit == 0
    # The page itself may still be starting.
    assert [url for url in asked if "example" in url or "logout" in url or url.endswith("/x")] == []


@pytest.mark.parametrize(
    "piece",
    ["*", "_", "**a ", "*a", "_a_b", "~~", "`", "`a``", "[", "[a](", "![", "](", "[a](http://", "https://", "http://a.example/(", "> ", "- ", "  - ", "1. ", "|", "|-", "a|b\n-|-\n", "#", "```\n", "~~~a\n", "\\", "- [ ] ", "\t", " ", "a_", "*_~", "-", "=", "\n", "- a\n\n", "**[`"],
)  # fmt: skip
def test_no_text_keeps_the_browser_busy(open_page: OpenPage, piece: str) -> None:
    """The longest note takes a moment, but never freezes a page."""
    took: Any = open_page().evaluate(
        """async piece => {
          const { markdown, linked, plainText } = await import('/kit/markdown.js');
          const times = [];
          for (const text of [piece.repeat(Math.floor(200000 / piece.length)), Array.from({ length: 2000 }, () => piece.repeat(Math.floor(100 / piece.length))).join('\\n')]) {
            for (const run of [() => markdown(text), () => linked(text.slice(0, 100000)), () => plainText(text)]) { const start = performance.now(); run(); times.push(performance.now() - start); }
          }
          return Math.max(...times);
        }""",
        piece,
    )
    assert took < 1500
