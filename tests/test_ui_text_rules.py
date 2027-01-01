# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The rules of the tools of Text, compared with Python's own modules, and attacks on them."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import random
import time
import tomllib
import uuid
import zlib
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

import tests.browser  # noqa: F401 - where there is no browser, this skips the whole file.
import veil.addons.text
import veil.web

PLACE = Path(veil.addons.text.__file__).parent / "ui"
KIT = Path(veil.web.__file__).parent / "static" / "kit"
FILES = {
    **{file.name: file for file in PLACE.rglob("*.js")},
    **{name: KIT / name for name in ("i18n.js", "memory.js")},
}
VALUES: list[Any] = [
    {"name": "Ann", "age": 31, "tags": ["a", "b: c", "- d"], "more": {"yes": True, "none": None, "x": 1.5}},
    [], {}, [[]], [{}], [[1, [2, [3]]], []], {"": ""}, {"a": [{"b": 1, "c": [1, 2]}, {"b": 2}]},
    ["yes", "no", "null", "~", "1", "1.5", "0x1f", "1e5", "2026-12-23", "true", "-", "?", "#x", "a #b", "a: b", ""],
    ["it's", 'say "hi"', "back\\slash", "\ttab", "two\nlines", "end\n\n", "  lead", "trail ", "日本 😀", "\u2028", "\x07"],
    {"a: b": 1, "- c": 2, "#d": 3, "e\nf": 4, "true": 5, "1": 6, "[x]": 7, "&y": 8, "<<": 9, "__proto__": 10},
    12345678901234567890, "plain", True, None, -0.25,
]  # fmt: skip


@pytest.fixture(scope="module")
def rules(chromium: Any) -> Iterator[Any]:
    """An empty page that can load the modules of Text. They only need the languages of Veil."""
    page = chromium.new_page()

    def serve(route: Any) -> None:
        name = route.request.url.rpartition("/")[2]
        if name in FILES:
            route.fulfill(body=FILES[name].read_text("utf-8"), content_type="text/javascript")
        else:
            route.fulfill(body="<!DOCTYPE html><title>Rules</title>", content_type="text/html")

    page.route("**/*", serve)
    page.goto("http://localhost/")
    yield page
    page.close()


@pytest.fixture
def call(rules: Any) -> Any:
    def run(module: str, body: str, *values: Any) -> Any:
        """Run some code with everything from a module. A calm refusal comes back as a text that begins with “no: ”."""
        return rules.evaluate(
            f"""async values => {{ const m = await import('/text/{module}.js');
              try {{ return await (async (...a) => ({body}))(...values); }} catch (error) {{
                if (error.constructor.name !== 'TextProblem') throw error; return `no: ${{error.message}}`; }} }}""",
            list(values),
        )

    return run


# --- Data ---


@pytest.mark.parametrize("way", ["yaml", "toml", "json"])
def test_data_comes_back_as_it_was(call: Any, way: str) -> None:
    wish = {"names": True, "numbers": True}
    for value in VALUES:
        if way == "toml" and (not value or not isinstance(value, dict) or "None" in repr(value)):
            continue
        text = call(
            "data", "m.convertData(a[0], a[1]).text", json.dumps(value), wish | {"from": "json", "to": way}
        )
        if way == "toml":
            assert tomllib.loads(text) == value
        back = call("data", "m.convertData(a[0], a[1]).text", text, wish | {"from": way, "to": "json"})
        assert json.loads(back) == value and list(json.loads(back) or []) == list(value or []) if isinstance(value, dict | list) else json.loads(back) == value  # fmt: skip


def test_toml_is_read_like_python_reads_it(call: Any) -> None:
    text = """title = "x\\u00e9" # remark
[a.b]
n = 1_000
hex = 0xff
f = -1.5e3
s = '''
keep \\ this
'''
m = \"\"\"one \\
   two\"\"\"
list = [ 1, 2, # here
  3, ]
in = { x = 1, "y z" = [true] }
[[a.many]]
k = "1"
[[a.many]]
k = "2"
[a.many.sub]
z = 0
"""
    read = json.loads(call("data", "m.convertData(a[0], a[1]).text", text, {"from": "toml", "to": "json"}))
    assert read == tomllib.loads(text)


@pytest.mark.parametrize(
    "text",
    ["a = 1\na = 2", "[a]\n[a]", "a = 01", "a = 'x", "a.b = 1\na = 2", "a = [1", "= 1", "a = 1 2", "a = {b = 1", "[a", "a = 1979-13-01"],
)  # fmt: skip
def test_wrong_toml_is_refused_with_the_line(call: Any, text: str) -> None:
    with pytest.raises(tomllib.TOMLDecodeError):
        tomllib.loads(text)
    assert call("toml", "m.readToml(a[0])", text).startswith("no: ")


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("a: 1\nb:\n  - x\n  - y: z\n    q: r\nc: {d: [1, 'e'], f: null}\n", {"a": 1, "b": ["x", {"y": "z", "q": "r"}], "c": {"d": [1, "e"], "f": None}}),
        ("a: |\n  one\n   two\n\nb: >-\n  one\n  two\n\n  three\n", {"a": "one\n two\n", "b": "one two\nthree"}),
        ("--- # start\n- 1 # one\n- 'it''s'\n- \"a\\tb\"\n- plain # not this\n- a#b\n", [1, "it's", "a\tb", "plain", "a#b"]),
        ("a:\n- 1\n- 2\nb: c\n", {"a": [1, 2], "b": "c"}),
        ("a: one\n  two\n\n  three\n", {"a": "one two\nthree"}),
        ("- - 1\n  - 2\n- - 3\n", [[1, 2], [3]]),
        ("when: 2026-12-23\nyes: no\n", {"when": "2026-12-23", "yes": "no"}),
        ("__proto__: 1\nconstructor: 2\n", {"__proto__": 1, "constructor": 2}),
    ],
)  # fmt: skip
def test_yaml_is_read(call: Any, text: str, value: Any) -> None:
    assert (
        json.loads(call("data", "m.convertData(a[0], a[1]).text", text, {"from": "yaml", "to": "json"}))
        == value
    )


@pytest.mark.parametrize(
    "text",
    ["a: &x 1\nb: *x", "a: !!python/object/apply:os.system ['x']", "a: 1\na: 2", "a: b: c", "a:\n\t- b", "[1, 2", "{a: 1",
     "a: 'x", "a: 1\n b: 2", "<<: {a: 1}", "a\n---\nb", "b\n\n':", "- a\nb: 1", "%TAG ! x\n---\na"],
)  # fmt: skip
def test_yaml_that_veil_does_not_read_is_refused_and_never_guessed(call: Any, text: str) -> None:
    answer = call("yaml", "String(m.readYaml(a[0]))", text)
    assert answer.startswith("no: ") and "undefined" not in answer


def test_tables_are_read_like_python_reads_them(call: Any) -> None:
    chance = random.Random(5)  # noqa: S311 - the same texts every time
    signs = ["a", "b,c", 'q"q', "two\nlines", "", " x ", "1", "é😀", "'"]
    for _ in range(30):
        width = chance.randint(2, 4)
        rows = [[chance.choice(signs) for _ in range(width)] for _ in range(chance.randint(2, 5))]
        file = io.StringIO()
        csv.writer(file, lineterminator="\n").writerows(rows)
        assert call("tables", "m.readRows(a[0], ',')", file.getvalue()) == rows


def test_a_table_never_runs_a_formula_and_keeps_long_numbers(call: Any) -> None:
    wish = {"from": "csv", "to": "json", "names": True, "numbers": True}
    text = "id,code,sum\n12345678901234567890,007,1.50\n"
    (row,) = json.loads(call("data", "m.convertData(a[0], a[1]).text", text, wish), parse_float=str)
    assert row == {"id": "12345678901234567890", "code": "007", "sum": "1.50"}
    rows = [{"a": 1, "b": "x,y"}, {"a": None, "c": [1]}]
    made = call("data", "m.convertData(a[0], a[1]).text", json.dumps(rows), {"from": "auto", "to": "csv"})
    assert list(csv.reader(io.StringIO(made))) == [["a", "b", "c"], ["1", "x,y", ""], ["", "", "[1]"]]


@pytest.mark.parametrize(
    ("text", "kind"),
    [('{"a": 1}', "json"), ("[1, 2]", "json"), ("a: 1\nb: 2", "yaml"), ("- a\n- b", "yaml"), ("[a]\nb = 1", "toml"),
     ('# x\ntitle = "a"', "toml"), ("a,b\n1,2", "csv"), ("a;b\n1;2", "csv"), ("a\tb\n1\t2", "tsv")],
)  # fmt: skip
def test_the_kind_of_data_is_found_out(call: Any, text: str, kind: str) -> None:
    assert call("data", "m.guess(a[0])", text) == kind


def test_data_that_never_ends_is_refused_quickly(call: Any) -> None:
    many = 200_000
    for text in ("[" * many, "{a: " * many, "- " * many, "a = " + "[" * many, '"' * many, "a:\n" * many, "'" * many + "\n:", "|" * many, "a = '''" + "'" * many):  # fmt: skip
        for way in ("json", "yaml", "toml", "csv"):
            start = time.monotonic()
            call("data", "m.convertData(a[0], a[1]).text.length", text, {"from": way, "to": "json"})
            assert time.monotonic() - start < 4, (way, text[:8])


def test_results_and_tables_have_limits(call: Any) -> None:
    for text in ("a." * 150 + "b = 1", "[" + "a." * 150 + "b]"):
        assert "too many dots" in call(
            "data", "m.convertData(a[0], a[1]).text.length", text, {"from": "toml", "to": "json"}
        )
    for text in ("a," * 2000, '"a",' * 2000):
        assert "columns" in call("tables", "m.readRows(a[0], ',').length", text)
    for deep in (150, 300):
        assert "inside each other" in call("values", "m.readJson(a[0]).length", "[" * deep + "]" * deep)
    assert "2,000,000" in call("values", "(() => { const out = m.writer(); for (let i = 0; i < 5; i += 1) out.put('x'.repeat(500_000)); return out.text().length; })()")  # fmt: skip


def test_no_step_and_no_task_makes_an_endless_text(call: Any) -> None:
    assert "2,000,000" in call("ops", "m.apply('x'.repeat(1_900_000), [{ do: 'base64' }])")
    ask = """new Promise(done => { const worker = new Worker('/text/worker.js', { type: 'module' });
      worker.onmessage = ({ data }) => {
        if (!data.id) { worker.postMessage({ id: 1, task: a[0], args: ['x'.repeat(a[1]), a[2]] }); return; } // It hears now.
        worker.terminate(); done(data.problem || data.result.text.length); }; })"""
    assert "2,000,000" in call("random", ask, "convert", 1_900_000, "base64")
    assert call("random", ask, "convert", 900, "base64") == 1200


# --- Patterns ---


def test_searching_has_limits_and_never_stands_still(call: Any) -> None:
    search = {"pattern": True, "exact": True, "words": False}
    many = call(
        "find", "m.replaceAll('a'.repeat(3000), { ...a[0], find: 'a', replace: 'b'.repeat(1000) })", search
    )
    assert "2,000,000" in many
    assert "1,000" in call(
        "find", "m.replaceAll('a', { ...a[0], find: 'a'.repeat(1001), replace: '' })", search
    )
    # A sign that takes two places is stepped over at once.
    code = "(() => { let count = 0; m.matches('😀b', { ...a[0], find: 'x*', replace: '' }, () => { count += 1; if (count > 9) throw new Error('endless'); }); return count; })()"
    assert call("find", code, search) == 3


def test_quick_patterns_find_what_people_look_for(call: Any) -> None:
    text = (
        "Mail ann.b+c@example.co.uk or <bob@example.org>, see https://example.org/a?b=c#d. And (http://x.example/y).\n"
        "On 2026-12-23, 23.12.2026 and 1/2/26 at 9:05 and 23:59:59. Paid 1,234.50 or 7, not v2 or 3.4.5.\n"
        "From 192.168.0.1 and 999.1.1.1 and 2001:db8::1."
    )
    found = {
        name: call("patterns", "m.extractQuick(a[0], a[1], true)", text, name).split("\n")
        for name in ("links", "emails", "ips", "dates", "times")
    }
    assert found == {
        "links": ["https://example.org/a?b=c#d", "http://x.example/y"],
        "emails": ["ann.b+c@example.co.uk", "bob@example.org"],
        "ips": ["192.168.0.1", "2001:db8::1"],
        "dates": ["2026-12-23", "23.12.2026", "1/2/26"],
        "times": ["9:05", "23:59:59"],
    }
    assert {"1,234.50", "7"} <= set(
        call("patterns", "m.extractQuick(a[0], 'numbers', true)", text).split("\n")
    )


def test_groups_names_and_places_of_matches(call: Any) -> None:
    search = {"find": r"(?<who>\w+)@(\w+)(x)?|(?:z)[(]", "replace": "$2", "pattern": True, "exact": False, "words": False}  # fmt: skip
    found = call("patterns", "m.test(a[0], a[1])", "one\nann@home, bob@work", search)
    assert (found["count"], found["groups"], found["marks"]) == (2, 3, [[4, 7, 1, 0], [7, 8, 0, 0], [8, 12, 2, 0], [14, 17, 1, 1], [17, 18, 0, 1], [18, 22, 2, 1]])  # fmt: skip
    first = found["shown"][0]
    assert (first["line"], first["at"], first["match"]) == (2, 4, "ann@home")
    assert first["groups"] == [{"name": "who", "text": "ann"}, {"name": "2", "text": "home"}, {"name": "3", "text": None}]  # fmt: skip
    assert found["after"] == "one\nhome, work"
    once = call("patterns", "m.extract(a[0], a[1], { group: 2, once: true })", "a@x b@x c@y", search)
    assert once == {"text": "x\ny", "count": 2}


# --- Lines and lists ---


@pytest.mark.parametrize(
    ("step", "options", "before", "after"),
    [
        ("surround", {"before": "- ", "after": ";"}, "a\n\nb", "- a;\n\n- b;"),
        ("surround", {"before": ">", "empty": True}, "a\n\nb", ">a\n>\n>b"),
        ("number", {"start": 9}, "a\nb", " 9. a\n10. b"),
        ("unnumber", {}, "1. a\n2) b\n- c\n• d", "a\nb\nc\nd"),
        ("wrap", {"columns": 10}, "one two three four", "one two\nthree four"),
        ("unwrap", {}, "one\ntwo\n\nthree", "one two\n\nthree"),
        ("filter", {"find": "a", "how": "keep"}, "ab\nc\nA", "ab\nA"),
        ("filter", {"find": "^a", "how": "remove", "pattern": True, "exact": True}, "ab\nc\nA", "c\nA"),
        ("split", {"at": ","}, "a, b,c", "a\nb\nc"),
        ("join", {"between": "\\t"}, "a\n\nb", "a\tb"),
        ("repeated", {}, "a\nb\na", "2× a"),
        ("list-emails", {}, "x a@b.example, a@b.example", "a@b.example"),
        ("replace", {"find": "a", "replace": "b"}, "aAc", "bbc"),
        ("hidden", {}, "a\u200bb", "ab"),
    ],
)  # fmt: skip
def test_steps_do_what_they_say(
    call: Any, step: str, options: dict[str, Any], before: str, after: str
) -> None:
    made = call("ops", "m.apply(a[0], [{ do: a[1], with: a[2] }]).text", before, step, options)
    assert made.rstrip("\n") == after if step == "number" else made == after


def test_mixing_keeps_every_line(call: Any) -> None:
    lines = [str(number) for number in range(200)]
    mixed = call("ops", "m.apply(a[0], [{ do: 'shuffle' }]).text", "\n".join(lines)).split("\n")
    assert mixed != lines and sorted(mixed) == sorted(lines)


def test_recipes_do_one_step_after_the_other_within_limits(call: Any) -> None:
    steps = [{"do": "split", "with": {"at": ","}}, {"do": "a-z"}, {"do": "join", "with": {"between": "+"}}]
    assert call("ops", "m.apply(a[0], a[1]).text", "c,a,b", steps) == "a+b+c"
    for wrong in ("toString", "__proto__", "constructor", "nothing"):
        assert call("ops", "m.apply('x', [{ do: a[0] }])", wrong).startswith("no: Veil does not know")
    assert call("ops", "m.apply('x', Array(21).fill({ do: 'trim' }))").startswith("no: ")
    grow = {"do": "surround", "with": {"before": "x" * 1000, "after": "y" * 1000}}
    answer = call("ops", "m.apply('a\\n'.repeat(900), [a[0], a[0], a[0]])", grow)
    assert answer.startswith("no: Step 2") and "2,000,000" in answer
    # What does not fit counts as the usual choice.
    odd = [{"do": "wrap", "with": {"columns": "many"}}, {"do": "wrap", "with": {"columns": -5, "x": 1}}]
    assert call("ops", "m.apply(a[0], a[1]).text", "one two three", odd) == "one two\nthree"


def test_every_step_has_a_name_and_works_with_any_text(call: Any) -> None:
    names = call("ops", "Object.entries(m.OPS).map(([id, op]) => [id, op.name, op.group])")
    assert len(names) > 35 and all(name and group for _, name, group in names)
    for text in ("", "\n\n", "a\u0000\ud7ff😀 <b>&amp;</b>\t1,5\n" * 50):
        for step, _, _ in names:
            made = call("ops", "m.apply(a[0], [{ do: a[1] }])", text, step)
            assert isinstance(made, dict) or made.startswith("no: "), step


# --- Checksums, IDs, passwords ---


@pytest.mark.parametrize("text", ["", "hello", "é😀\n", "x" * 55, "x" * 56, "x" * 64, "ab" * 50_000])
def test_checksums_are_those_of_python(call: Any, text: str) -> None:
    data = text.encode()
    assert dict(call("hash", "(await m.checksums(a[0])).all", text)) == {
        "SHA-256": hashlib.sha256(data).hexdigest(),
        "SHA-512": hashlib.sha512(data).hexdigest(),
        "SHA-1": hashlib.sha1(data).hexdigest(),  # noqa: S324 - people compare with old lists
        "MD5": hashlib.md5(data).hexdigest(),  # noqa: S324 - the same
        "CRC32": f"{zlib.crc32(data):08x}",
    }


def test_ids_are_real_and_in_order(call: Any) -> None:
    four = [uuid.UUID(text) for text in call("ids", "m.uuid4(1000)")]
    seven = [uuid.UUID(text) for text in call("ids", "m.uuid7(1000, a[0])", 1_700_000_000_000)]
    assert len(set(four)) == len(set(seven)) == 1000
    assert {(item.version, item.variant) for item in four} == {(4, uuid.RFC_4122)}
    assert {(item.version, item.variant) for item in seven} == {(7, uuid.RFC_4122)}
    assert seven == sorted(seven) and seven[0].int >> 80 == 1_700_000_000_000


def test_passwords_have_every_kind_and_count_their_chances(call: Any) -> None:
    wish = {"length": 12, "small": True, "large": True, "digits": True, "signs": True, "clear": False}
    made = call("password", "Array.from({ length: 300 }, () => m.password(a[0]))", wish)
    texts = [item["text"] for item in made]
    assert len(set(texts)) == 300 and all(len(text) == 12 for text in texts)
    for text in texts:
        assert any(c.islower() for c in text) and any(c.isupper() for c in text)
        assert any(c.isdigit() for c in text) and any(not c.isalnum() for c in text)
    # Counted by hand for a small case: 2 signs of digits and small letters, of each at least one.
    small = call("password", "m.password(a[0]).bits", wish | {"length": 2, "large": False, "signs": False})
    assert round(2**small) == 2 * 26 * 10
    clear = call("password", "Array.from({ length: 200 }, () => m.password(a[0]).text).join('')", wish | {"clear": True})  # fmt: skip
    assert not set(clear) & set("Il1|O0o")
    words = call("password", "m.passphrase({ words: 6, between: ' ', capitals: false, digit: false })")
    assert len(words["text"].split(" ")) == 6 and words["bits"] == 60
    assert call("words", "[m.WORDS.length, new Set(m.WORDS).size, m.WORDS.every(word => /^[a-z]{3,8}$/.test(word))]") == [1024, 1024, True]  # fmt: skip


def test_chance_is_fair_and_never_the_simple_one(call: Any) -> None:
    code = "(() => { const simple = Math.random; Math.random = () => { throw new Error('not for this'); }; const n = Array(6).fill(0); for (let i = 0; i < 60000; i += 1) n[m.below(6)] += 1; Math.random = simple; return n; })()"
    counts = call("random", code)
    assert sum(counts) == 60000 and all(9500 < count < 10500 for count in counts)


def test_chance_leaves_out_what_would_be_unfair_and_keeps_nothing(call: Any) -> None:
    """The last numbers of the range would make some results a little more likely."""
    code = """(() => {
      const real = crypto.getRandomValues.bind(crypto);
      let pool;
      crypto.getRandomValues = list => { pool = list; list.fill(7); list[0] = 2 ** 32 - 1; list[1] = 2 ** 32 - 4; return list; };
      try { while (!pool) m.below(2); for (let i = 0; i < 100; i += 1) m.below(2); const first = m.below(6); return [first, [...pool].slice(0, 40), pool.at(-1)]; } finally { crypto.getRandomValues = real; }
    })()"""
    first, start, last = call("random", code)
    assert first == 1 and start == [0] * 40 and last == 7
    fair = "(() => { const real = crypto.getRandomValues.bind(crypto); const seen = []; crypto.getRandomValues = list => { list.fill(8); list[0] = 2 ** 32 - 1; list[1] = 2 ** 32 - 4; return list; }; try { for (let i = 0; i < 600; i += 1) seen.push(m.below(6)); return seen; } finally { crypto.getRandomValues = real; } })()"
    seen = call("random", fair)
    # 2³² leaves a rest of 4 when it is divided by 6, so 2³² - 1 and 2³² - 4 are left out. Both would give 0 to 3.
    assert set(seen[-300:]) == {2}


# --- Schedules, addresses, statistics ---


@pytest.mark.parametrize(
    ("line", "says"),
    [
        ("*/15 * * * *", "Every 15 minutes, every day."),
        ("*/7 * * * *", "Every 7 minutes, beginning again every hour, every day."),
        ("30 8 * * 1-5", "At 08:30, on Monday to Friday."),
        ("0 0 1 1 *", "At 00:00, on the 1st of the month, in January."),
        ("@hourly", "Every hour, on the hour, every day."),
        ("0 12 * * MON,wed", "At 12:00, on Monday and Wednesday."),
    ],
)
def test_schedules_are_explained(call: Any, line: str, says: str) -> None:
    assert call("cron", "m.explainCron(m.readCron(a[0]))", line) == says


@pytest.mark.parametrize("line", ["", "* * * *", "60 * * * *", "* 24 * * *", "* * 0 * *", "*/0 * * * *", "5-1 * * * *", "a b c d e", "* * * 13 *", "1,,2 * * * *", "@reboot"])  # fmt: skip
def test_wrong_schedules_are_refused(call: Any, line: str) -> None:
    assert call("cron", "m.readCron(a[0])", line).startswith("no: ")


def test_the_next_times_of_a_schedule(call: Any) -> None:
    ask = "m.nextTimes(m.readCron(a[0]), 3, new Date(2026, 11, 23, 12, 0)).map(d => [d.getFullYear(), d.getMonth() + 1, d.getDate(), d.getHours(), d.getMinutes()])"
    assert call("cron", ask, "30 8 * * 1-5") == [[2026, 12, 24, 8, 30], [2026, 12, 25, 8, 30], [2026, 12, 28, 8, 30]]  # fmt: skip
    assert call("cron", ask, "0 0 29 2 *") == [[2028, 2, 29, 0, 0], [2032, 2, 29, 0, 0], [2036, 2, 29, 0, 0]]
    assert call("cron", ask, "0 0 31 2 *") == []
    # A day of the month or a day of the week, as servers do it.
    days = [datetime(*item).strftime("%d %a") for item in call("cron", ask, "0 0 25 * 0")]
    assert days == ["25 Fri", "27 Sun", "03 Sun"]


def test_an_address_comes_apart_and_together_again(call: Any) -> None:
    text = "look: https://example.org/a%20b?q=red%20shoes&utm_source=x&empty=&fbclid=1#part/2 and more"
    address = call("address", "m.readAddress(a[0])", text)
    assert address["start"] == "https://example.org/a%20b" and address["end"] == "part/2"
    assert [part["name"] for part in address["parts"]] == ["q", "utm_source", "empty", "fbclid"]
    clean = "m.writeAddress({ ...a[0], parts: a[0].parts.filter(part => !m.isTracker(part)) })"
    assert call("address", clean, address) == "https://example.org/a%20b?q=red%20shoes&empty#part/2"
    assert call("address", "m.writeAddress(m.readAddress(a[0]))", "a=1&b=ü") == "a=1&b=%C3%BC"
    assert call("address", "m.readAddress('no address')").startswith("no: ")


def test_statistics_count_words_and_sentences(call: Any) -> None:
    text = "The dog sleeps. The dog's bone, e.g. this one, is old!\n\nIs it? 1,5 or 日本語。"
    found = call("writing", "m.statistics(a[0], { most: 2, shortest: 3 })", text)
    assert found["paragraphs"] == 2 and found["top"][0] == {"word": "the", "count": 2}
    assert found["words"] > 10 and found["sentences"] >= 4 and len(found["top"]) == 2
    empty = call("writing", "m.statistics('', { most: 5, shortest: 1 })")
    assert (empty["words"], empty["sentences"], empty["top"]) == (0, 0, [])


# --- Markdown and HTML ---

EVIL = """<h1 onclick="alert(1)">T</h1><script>alert(1)</script><style>p{}</style><p style="x">a <b>bold</b>
<a href="javascript:alert(1)">bad</a> <a href=" JaVaScRiPt:alert(1)">bad2</a> <a href="https://example.org/?a=1&b=(2)" onmouseover=x>good</a></p>
<img src=x onerror=alert(1) alt="a [cat]"><svg><script>alert(1)</script><p>in a drawing</p></svg><math><mtext><table><mglyph><style><img src=x onerror=alert(1)>
</style></mglyph></table></mtext></math><iframe srcdoc="<script>alert(1)</script>"></iframe><template><p>t</p></template>
<form action="https://evil.example"><input name=x><button>go</button></form><a href="data:text/html,x">data</a><a href="https://user:pw@evil.example">login</a>
<noscript><p title="</noscript><img src=x onerror=alert(1)>"></noscript>"""


def test_html_of_strangers_becomes_harmless(call: Any) -> None:
    clean = call("markup", "m.toHtml(m.readHtml(a[0]))", EVIL)
    for wrong in ("script", "onclick", "onerror", "style", "javascript", "<img", "iframe", "form", "svg", "data:", "user:pw", "template"):  # fmt: skip
        assert wrong not in clean.lower(), clean
    assert (
        '<a href="https://example.org/?a=1&amp;b=(2)">good</a>' in clean and "<strong>bold</strong>" in clean
    )
    # Reading it again gives the same, so nothing hides in how a browser repairs it.
    assert call("markup", "m.toHtml(m.readHtml(a[0]))", clean) == clean
    page = "(() => { const box = document.createElement('div'); box.append(...new DOMParser().parseFromString(a[0], 'text/html').body.childNodes); return [...box.querySelectorAll('*')].flatMap(item => [item.localName, ...item.getAttributeNames()]); })()"
    assert set(call("markup", page, clean)) <= {"h1", "p", "strong", "a", "href"}
    assert "login" in clean and "alert" not in clean
    for plain in (False, True):
        assert "alert" not in call("markup", "m.toMarkdown(m.readHtml(a[0]), a[1])", EVIL, plain)
    marked = call("markup", "m.toMarkdown(m.readHtml(a[0]))", EVIL)
    assert "javascript" not in marked.lower() and "<" not in marked.replace("\\<", "")
    assert "a \\[cat\\]" in marked


@pytest.mark.parametrize(
    ("html", "marked", "plain"),
    [
        ("<h2>Hi <em>you</em></h2><p>one<br>two</p>", "## Hi *you*\n\none  \ntwo\n", "Hi you\n\none\ntwo\n"),
        ("<ul><li>a<ul><li>b</li></ul></li><li>c</li></ul>", "- a\n  - b\n- c\n", "• a\n  • b\n• c\n"),
        ('<ol start="3"><li>x</li><li>y</li></ol>', "3. x\n4. y\n", "3. x\n4. y\n"),
        ("<pre><code class='language-py'>a = 1\n  b</code></pre>", "```py\na = 1\n  b\n```\n", "a = 1\n  b\n"),
        ("<blockquote><p>q</p><p>r</p></blockquote>", "> q\n>\n> r\n", "q\n\nr\n"),
        ("<table><tr><th>a</th><th>b|c</th></tr><tr><td>1</td></tr></table>", "| a | b\\|c |\n| --- | --- |\n| 1 |  |\n", "a\tb|c\n1\n"),
        ("<p>1. no list</p><p># no title</p><p>a*b*c_d_ `x`</p>", "1\\. no list\n\n\\# no title\n\na\\*b\\*c\\_d\\_ \\`x\\`\n", "1. no list\n\n# no title\n\na*b*c_d_ `x`\n"),
        ("<p>see <a href='https://example.org/a_b'>this</a></p>", "see [this](https://example.org/a_b)\n", "see this (https://example.org/a_b)\n"),
        ("<div>loose <b> text </b><div>deep</div></div>", "loose **text**\n\ndeep\n", "loose text\n\ndeep\n"),
    ],
)  # fmt: skip
def test_html_becomes_markdown_and_plain_text(call: Any, html: str, marked: str, plain: str) -> None:
    assert call("markup", "m.toMarkdown(m.readHtml(a[0]))", html) == marked
    assert call("markup", "m.toMarkdown(m.readHtml(a[0]), true)", html) == plain


@pytest.mark.parametrize(
    ("html", "clean"),
    [
        ("<p>&lt;img src=x onerror=alert(1)&gt; &amp;lt; \"</p>", "<p>&lt;img src=x onerror=alert(1)&gt; &amp;lt; &quot;</p>\n"),
        ("<img alt='<svg onload=x>'>", "&lt;svg onload=x&gt;\n"),
        ("<marquee>a</marquee><font color=red>b</font><x-y>c</x-y><dialog open>d</dialog>", "abcd\n"),
        ("<div class=x>a</div><section id=y>b</section>", "<p>a</p>\n<p>b</p>\n"),
        ("<a href='https://user@a.example/'>a</a><a href='https://:pw@a.example/'>b</a>", "ab\n"),
        ("<a href='mailto:me@a.example'>a</a>", '<a href="mailto:me@a.example">a</a>\n'),
        ("<a href='mailto:a\">b'>a</a><a href='mailto:a b'>c</a><a href='mailto:'>d</a>", "acd\n"),
        ("<a href='//a.example'>a</a><a href='/x'>b</a><a href='blob:https://a.example/x'>c</a>", "abc\n"),
        ("<ol start='3 onclick=x'><li>a</li></ol>", "<ol>\n<li>a</li>\n</ol>\n"),
    ],
)  # fmt: skip
def test_clean_html_only_has_known_elements(call: Any, html: str, clean: str) -> None:
    assert call("markup", "m.toHtml(m.readHtml(a[0]))", html) == clean


def test_html_has_limits(call: Any) -> None:
    assert "400,000" in call("markup", "m.readHtml(a[0]).localName", "a" * 400_001)
    for deep in ("<b>" * 300 + "x", "<ul><li>" * 250 + "x", "<blockquote>" * 250 + "x"):
        for way in ("m.toHtml(m.readHtml(a[0]))", "m.toMarkdown(m.readHtml(a[0]))"):
            assert "inside each other" in call("markup", way, deep)


def test_huge_and_deep_html_is_refused_or_quick(call: Any) -> None:
    for text in (
        "<div>" * 60_000,
        "<b>" * 60_000,
        "<ul><li>" * 40_000,
        "<ul><li>" * 1990,
        "<table><tr><td>" * 20_000,
        "a" * 400_001,
        "<" * 400_000,
    ):
        start = time.monotonic()
        answer = call("markup", "[m.toHtml(m.readHtml(a[0])), m.toMarkdown(m.readHtml(a[0]))].length", text)
        assert (answer == 2 or answer.startswith("no: ")) and time.monotonic() - start < 6, text[:8]
