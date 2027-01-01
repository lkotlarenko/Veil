# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a voice says of a text with Markdown, and when it can begin while the text is still being written."""

from __future__ import annotations

from typing import Any

import pytest

from tests.browser import OpenPage

WHOLE = "async text => (await import('/kit/sentences.js')).sentencesOf(text)"
GROWING = """async ([text, step]) => {
  const { createSentences } = await import('/kit/sentences.js');
  const parts = createSentences();
  const found = [];
  for (let at = 0; at < text.length; at += step) found.push(...parts.push(text.slice(at, at + step)));
  return [found, [...found, ...parts.end()]];
}"""
CODE, TABLE = "There is a piece of code here.", "There is a table here."


@pytest.fixture
def page(open_page: OpenPage) -> Any:
    return open_page("")


CASES: list[tuple[str, str]] = [
    ("This is **very** important, and *this* too.", "This is very important, and this too."),
    ("See [the manual](https://example.com/a_(b)?c=d) now.", "See the manual now."),
    ("It is at https://www.example.com/a/b?c=d#e.", "It is at example.com."),
    ("# A heading\n\nA text.", "A heading. A text."),
    ("- one\n- two\n3. three", "one. two. 3: three."),
    ("Before.\n\n```python\nprint('**no**')\n```\n\nAfter it.", f"Before. {CODE} After it."),
    ("| a | b |\n|---|---|\n| 1 | 2 |\n\nDone.", f"{TABLE} Done."),
    ("Use `pip install x` for that 😀 👨‍👩‍👧 🇧🇷.", "Use pip install x for that ."),
    ("> A quote.\n\n---\n\nThe end.", "A quote. The end."),
    ("As Dr. Smith said, e.g. this. Then he left.", "As Dr. Smith said, e.g. this. Then he left."),
    ("*She smiles.* \"Hello!\" she says.", 'She smiles. "Hello!" she says.'),
    ("It costs 3 * 4 and some_name_here stays.", "It costs 3 4 and some_name_here stays."),
    ("A line that\ngoes on here.", "A line that goes on here."),
    ("It is known.[1][2] <b>Yes</b>.", "It is known. Yes."),
    ("これは本です。とてもいい。", "これは本です。 とてもいい。"),
    ("***", ""),
    ("", ""),
]  # fmt: skip


@pytest.mark.parametrize(("text", "said"), CASES)
def test_signs_are_not_read_aloud(page: Any, text: str, said: str) -> None:
    assert " ".join(page.evaluate(WHOLE, text)).replace(" .", ".") == said.replace(" .", ".")


@pytest.mark.parametrize("step", [1, 3, 17])
def test_a_growing_text_says_the_same(page: Any, step: int) -> None:
    for text, said in CASES:
        _, whole = page.evaluate(GROWING, [text, step])
        assert " ".join(whole).replace(" .", ".") == said.replace(" .", "."), text


def test_the_first_sentence_does_not_wait_for_the_others(page: Any) -> None:
    early, _ = page.evaluate(GROWING, ["Yes. That is a good idea, and here is why. Because", 1])
    assert early == ["Yes.", "That is a good idea, and here is why."]


def test_long_sentences_are_cut_where_somebody_breathes(page: Any) -> None:
    text = "It goes on and on, " * 40 + "until the end."
    parts = page.evaluate(WHOLE, text)
    assert len(parts) > 2 and max(map(len, parts)) <= 280
    assert " ".join(parts) == text and all(part.endswith(",") for part in parts[:-1])
    assert max(map(len, page.evaluate(WHOLE, "x" * 1000))) <= 280


def test_a_hostile_text_takes_no_time(page: Any) -> None:
    for text in (
        "[" * 20_000,
        "*a" * 10_000,
        "`" * 20_000,
        "(" * 20_000 + "." * 5000,
        "<a" * 10_000,
        "_a " * 8000,
        "![a](" * 5000,
    ):
        took = page.evaluate("async text => { const { sentencesOf } = await import('/kit/sentences.js'); const began = performance.now(); sentencesOf(text); return performance.now() - began; }", text)  # fmt: skip
        assert took < 1500, text[:10]


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("The house is very old, and it has a garden for the children.", "en"),
        ("La casa es muy vieja y no está cerca, pero tiene un jardín para los niños.", "es"),
        ("A casa não é muito nova, mas você pode ver que está perto do rio.", "pt"),
        ("La maison est très vieille, mais elle est dans une rue avec des arbres.", "fr"),
        ("これはとても古い家です。", "ja"), ("यह घर बहुत पुराना है।", "hi"), ("OK", "pt"),
    ],
)  # fmt: skip
def test_the_language_of_a_text_is_guessed(page: Any, text: str, language: str) -> None:
    assert (
        page.evaluate(
            "async ([text]) => (await import('/kit/sentences.js')).languageOf(text, 'pt-BR')", [text]
        )
        == language
    )
