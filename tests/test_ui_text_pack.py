# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Compressed texts: they always come back exactly as they were, and old ones can always be opened."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import random
import re
import string
import unicodedata
import zlib
from pathlib import Path
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad
from tests.test_ui_text_rules import rules
from tests.test_ui_text_tools import CLIPBOARD, DESKTOP, SMALL, area, expect, open_tool

__all__ = ["rules"]
PACK = "async text => { const { pack } = await import('/pack.js'); return pack(text); }"
UNPACK = "async text => { const { unpack } = await import('/pack.js'); return unpack(text); }"
DENSITIES = ["wide", "safe", "emoji", "letters", "ascii"]
CHAT = "Hey! Are we still on for lunch tomorrow? I found a nice place near the park."
KEPT = {
    "wide": "\ua490\u45e5\ub00a\ud852\udf86\u6048\u3e62\u8e49\u6793\uc926\u937a\u606e\ud6c0\ud84e\udfa6\u9a90\u4db5\u8882\u6e4a",
    "safe": "\ua494\u3cf2\u9146\ub8f9\u6709\uac6a\u3d67\uba7d\u7dd7\u3baf\u8055\u3893\u5ee7\u6de5\u4d18\u67b4\u8882\u514a",
    "emoji": "\ud83d\udce6\ud83c\udf52\ud83d\ude2f\ud83d\udc31\ud83e\ude9d\ud83c\udf57\ud83d\uded0\ud83e\uddb5\ud83d\ude3a\ud83d\udc9e\ud83e\udeb0\ud83d\udc07\ud83d\udcc4\ud83c\udf48\ud83d\udd2d\ud83c\udf09\ud83c\udf2e\ud83d\ude42\ud83d\udea5\ud83d\udd06\ud83e\udd99\ud83d\udc4f\ud83d\udcd2\ud83d\udc8c\ud83c\udf43\ud83d\udc1d",
    "letters": "\u00a7\u010f\u01eb\u10e2\u0da4\u0227\u10f3\u01db\u03bb\u10f4\u0a6e\u0492\u017a\u1078\u0130\u09e6\u0419\u0e20\u0a87\u09b7\u022d\u041a\u0165\u0f62",
    "ascii": "~)=aCm!SEgN*>Ww{j<r[yNs*i<v@Il%4_,%_{s+",
}
PRIMER = "b3f08e66194b4c1dce2eeadb2eb04ec2da896802299eff73b113f29bf51bf1fa"


def both(rules: Any, text: str) -> dict[str, Any]:
    """Compress, open every result again, and give back what came out."""
    found: dict[str, Any] = rules.evaluate(
        """async text => {
          const { pack, unpack } = await import('/pack.js');
          const done = await pack(text); const back = {};
          for (const [name, { text: packed }] of Object.entries(done.results)) { const open = await unpack(packed); back[name] = open.text === text && open.density === name; }
          return { ...done, back }; }""",
        text,
    )
    assert found["back"] == dict.fromkeys(DENSITIES, True), text[:80]
    return found


@pytest.mark.parametrize(
    "text",
    ["a", " ", "\n", "\0", "\0\0\0", "ok", CHAT, "\ufeffbom\ufeff", "e\u0301 \u00e9", "日本語のテキスト。", "مرحبا بالعالم",
     "\U0001f469\u200d\U0001f467 \U0001f1e7\U0001f1f7 1\ufe0f\u20e3", "tab\tline\u2028\u2029\x07\x7f", "a" * 5000, "\U0010ffff\uffff\ufffd", "~ § 📦 ꒐", "line\r\nline\r",
     json.dumps({"id": 1, "items": [{"name": "Ann", "ok": True}] * 30}), "   spaces   ", "\u200b\u200d\ufe0f"],
)  # fmt: skip
def test_every_text_comes_back_exactly(rules: Any, text: str) -> None:
    both(rules, text)


def test_half_an_emoji_comes_back_too(rules: Any) -> None:
    assert (
        rules.evaluate(
            """async () => { const { pack, unpack } = await import('/pack.js');
          return Promise.all(['\\ud83d', 'a\\ude00b', '\\ude00\\ud83d', 'x'.repeat(50) + '\\ud800'].map(async text => (await unpack((await pack(text)).results.wide.text)).text === text)); }"""
        )
        == [True] * 4
    )


def test_random_texts_come_back(rules: Any) -> None:
    chance = random.Random(27)  # noqa: S311
    for round_ in range(25):
        signs = [string.printable, "ab", "".join(map(chr, range(0x20, 0x3000))), "the and of to "][round_ % 4]
        both(rules, "".join(chance.choices(signs, k=chance.randrange(1, 400))))


def test_long_texts_use_what_the_browser_has(rules: Any) -> None:
    words = random.Random(1).choices(["river", "stone", "window", "cloud", "paper", "seven"], k=110_000)  # noqa: S311
    found = both(rules, " ".join(words))
    assert found["way"] == "deflate" and found["before"]["bytes"] > 500_000


def test_it_is_smaller_than_the_usual_ways(rules: Any) -> None:
    for text in [
        CHAT,
        "Mañana no puedo ir al médico porque tengo que recoger a los niños del colegio.",
        "Amanhã não posso ir ao médico porque preciso buscar as crianças na escola.",
        Path("README.md").read_text("utf-8")[:3000],
    ]:
        found = both(rules, text)
        usual = zlib.compressobj(9, zlib.DEFLATED, -15)
        deflated = len(usual.compress(text.encode()) + usual.flush())
        assert found["way"] == "own"
        assert found["results"]["wide"]["characters"] * 2 < deflated * 0.85
        counts = [
            found["results"][name]["characters"] for name in ("wide", "safe", "letters", "emoji", "ascii")
        ]
        assert counts == sorted(counts) and counts[-1] < len(text)
    assert both(rules, CHAT)["results"]["wide"]["characters"] <= 18  # Of 76.


def test_noise_hardly_grows(rules: Any) -> None:
    noise = base64.b64encode(random.Random(3).randbytes(300)).decode()  # noqa: S311
    assert both(rules, noise)["results"]["ascii"]["bytes"] < len(noise) * 1.3


def test_the_characters_survive_other_programs(rules: Any) -> None:
    """Nothing joins, turns around, disappears, or changes when a program tidies a text up."""
    lists = rules.evaluate(
        """async () => { const { alphabet, DENSITIES } = await import('/dense.js');
          return Object.fromEntries(DENSITIES.map(name => [name, String.fromCodePoint(...[].concat(...[alphabet(name).list].map(list => [...list].slice(0, 9)))) + [...alphabet(name).list].slice(9).map(code => String.fromCodePoint(code)).join('')])); }"""
    )
    assert {name: len(signs) for name, signs in lists.items()} == {"wide": 65536, "safe": 32768, "emoji": 1024, "letters": 2048, "ascii": 91}  # fmt: skip
    for name, signs in lists.items():
        assert len(set(signs)) == len(signs)
        for form in ("NFC", "NFKC"):
            assert unicodedata.normalize(form, signs) == signs, (name, form)
        for sign in signs:
            kind = unicodedata.category(sign)
            assert kind[0] in "LNPS", (name, hex(ord(sign)), kind)
            assert unicodedata.bidirectional(sign) not in ("R", "AL", "AN"), (name, hex(ord(sign)))
    assert max(map(ord, lists["safe"])) < 0x10000 and max(map(ord, lists["letters"])) < 0x1100
    assert lists["ascii"].isascii()


def test_spaces_and_lines_between_do_no_harm(rules: Any) -> None:
    for name, result in both(rules, CHAT)["results"].items():
        broken = " \n".join(result["text"][at : at + 7] for at in range(0, len(result["text"]), 7))
        assert rules.evaluate(UNPACK, f"\n {broken}\ufe0f\n")["text"] == CHAT, name


def test_damaged_texts_are_refused_in_plain_words(rules: Any) -> None:
    ask = """async text => { const { unpack } = await import('/pack.js'); try { return [true, (await unpack(text)).text]; } catch (error) { return [false, error.constructor.name, error.message]; } }"""
    long = CHAT * 3 + "Nobody else in the family was brave enough to go with her."
    refused = 0
    for name, result in both(rules, long)["results"].items():
        signs = result["text"]
        for broken in (
            signs[:-4],
            signs[:5] + signs[6:],
            signs[0],
            signs[:3] + signs[4] + signs[3] + signs[5:],
        ):
            done, *rest = rules.evaluate(ask, broken)
            assert done or rest[0] == "TextProblem", (name, rest)
            assert not done or rest[0] != long
            refused += not done
    assert refused >= 18  # Of 20. Eight bits notice nearly everything.
    for other in (
        "",
        "hello",
        "~hello \\ there",
        "¿Qué tal?",
        "📦 is a box",
        "=1+2",
        "^",
        "~",
        "§" + "x" * 200,
    ):
        assert not rules.evaluate(ask, other)[0], other


def test_a_tiny_text_cannot_become_endless(rules: Any) -> None:
    """A few characters that stand for a huge text are stopped at the limit."""
    packer = zlib.compressobj(9, zlib.DEFLATED, -15)
    bomb = b"\x00" + b"".join(packer.compress(b"a" * 1_000_000) for _ in range(12)) + packer.flush() + b"\x80"
    answer = rules.evaluate(
        """async data => { const { dense } = await import('/dense.js'); const { unpack } = await import('/pack.js');
          try { await unpack('\\ua491' + dense(Uint8Array.from(atob(data), sign => sign.charCodeAt(0)), 'wide')); return ''; } catch (error) { return error.message; } }""",
        base64.b64encode(bomb).decode(),
    )
    assert "2,000,000" in answer


def test_results_of_this_version_can_always_be_opened(rules: Any) -> None:
    """Nobody may change the format: these were made when it was new. A better way needs a new first character."""
    for name, packed in KEPT.items():
        assert rules.evaluate(UNPACK, packed)["text"] == CHAT, name
    primer = (Path("src/veil/addons/text/ui/words") / "primer.js").read_bytes()
    assert hashlib.sha256(primer).hexdigest() == PRIMER, "Old texts could not be opened any more."


# --- On the page ---


def begin(page: Any, name: str) -> None:
    """The button of the tool, for the tool itself has the same name in the list."""
    page.locator(".tx-pairs").get_by_role("button", name=name, exact=True).click()


@pytest.mark.parametrize("size", [DESKTOP, SMALL], ids=["desktop", "small"])
def test_compress_and_open_again(open_page: OpenPage, size: Any, request: pytest.FixtureRequest) -> None:
    page = open_page("#/text", **size, **CLIPBOARD)
    area(page).fill(CHAT)
    open_tool(page, "compress")
    expect(page.get_by_role("button", name="Fewest characters")).to_contain_text(
        re.compile(r"\d+ characters")
    )
    expect(page.get_by_role("button", name="Fewest characters")).to_have_attribute("aria-pressed", "true")
    if folder := os.environ.get("VEIL_SCREENS"):
        page.screenshot(path=f"{folder}/pack-{request.node.callspec.id}.png", full_page=True)
    assert page.evaluate(CHECK_DESIGN) == []
    for name in ("Fewest characters", "Plain keyboard", "Emoji"):
        page.get_by_role("button", name=name).click()
        begin(page, "Compress")
        expect(
            page.get_by_text("Compressed. Opening it again was tested, and nothing is lost.")
        ).to_be_visible()
        packed = area(page).input_value()
        assert packed != CHAT and len(packed) < len(CHAT)
        expect(page.get_by_text("This is a compressed text. Press Decompress to read it.")).to_be_visible()
        begin(page, "Decompress")
        expect(area(page)).to_have_value(CHAT)
    if folder:
        page.screenshot(path=f"{folder}/pack-done-{request.node.callspec.id}.png", full_page=True)
    assert page.evaluate(CHECK_DESIGN) == []


def test_what_gets_no_shorter_stays(open_page: OpenPage) -> None:
    page = open_page("#/text", **DESKTOP)
    area(page).fill("xq")
    open_tool(page, "compress")
    page.get_by_role("button", name="Plain keyboard").click()
    begin(page, "Compress")
    expect(page.get_by_text("This text would not get shorter this way")).to_be_visible()
    expect(area(page)).to_have_value("xq")
    begin(page, "Decompress")
    expect(page.get_by_text("This is not a compressed text.")).to_be_visible()
    expect(area(page)).to_have_value("xq")


def test_compress_with_a_gamepad(open_page: OpenPage) -> None:
    page = open_page("#/text", **DESKTOP)
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    area(page).fill(CHAT)
    open_tool(page, "compress")
    pad = Pad(page)
    page.get_by_role("button", name="Fewest characters").focus()
    pad.press("DOWN")
    expect(page.get_by_role("button", name="Fewest, for older programs")).to_be_focused()
    pad.press("A")
    page.locator(".tx-pairs").get_by_role("button", name="Compress", exact=True).focus()
    pad.press("A")
    expect(page.get_by_text("Compressed. Opening it again was tested, and nothing is lost.")).to_be_visible()
