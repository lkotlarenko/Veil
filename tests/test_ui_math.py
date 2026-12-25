# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Math in a real browser: every calculation against Python, hostile input, and every tool with every kind of input."""

from __future__ import annotations

import datetime
import math
import random
import re
import statistics
from fractions import Fraction
from typing import Any

import pytest

from tests.browser import (  # type: ignore[attr-defined]
    CHECK_DESIGN,
    FAKE_PAD,
    OpenPage,
    Pad,
    playwright,
)
from tests.helpers import Browser, wait_for

expect = playwright.expect
API = "/api/addons/math"
DESKTOP = {"viewport": {"width": 1280, "height": 800}}
PHONE = {"viewport": {"width": 360, "height": 740}, "has_touch": True, "is_mobile": True}
TOOLS = (
    "Calculator", "Rule of three", "Compound rule of three", "Percentages", "Unit converter", "Equations", "Systems of equations",
    "Whole numbers", "Fractions", "Statistics", "Combinations and chances", "Binary and hexadecimal", "Pictures and videos",
    "Compound interest", "Loan", "Tip and bill", "Dates and times",
)  # fmt: skip
# Works out many texts at once. A fraction comes back as "n/d", a number as such, and a problem as its text.
CALCULATE = """async ([texts, options]) => {
  const { calculate } = await import('/addons/math/evaluate.js'); const { MathProblem } = await import('/addons/math/exact.js');
  return texts.map(text => {
    const started = performance.now();
    let out;
    try { const value = calculate(text, options); out = typeof value === 'number' ? value : `${value.n}/${value.d}`; }
    catch (error) { out = error instanceof MathProblem ? `! ${error.message}` : `CRASH ${error}`; }
    return [out, performance.now() - started];
  });
}"""


@pytest.fixture
def page(open_page: OpenPage) -> Any:
    return open_page("#/math")


def calculate(page: Any, *texts: str, **options: Any) -> list[Any]:
    found = page.evaluate(CALCULATE, [list(texts), options])
    assert all(milliseconds < 3000 for _value, milliseconds in found), found
    return [value for value, _milliseconds in found]


def answer(page: Any) -> Any:
    return page.locator(".mt-answer:visible .mt-result").first


def line(page: Any, name: str) -> Any:
    """The value beside a name in the result."""
    return (
        page.locator(".mt-lines:visible > div")
        .filter(has=page.locator("dt", has_text=re.compile(f"^{re.escape(name)}$")))
        .locator("dd")
    )


def write(page: Any, label: str, text: str) -> None:
    page.get_by_role("textbox", name=label, exact=True).fill(text)


def press(page: Any, name: str) -> None:
    page.get_by_role("button", name=name, exact=True).click()


def pick(page: Any, group: str, name: str) -> None:
    page.get_by_role("group", name=group).get_by_role("button", name=name, exact=True).click()


def choose(page: Any, name: str) -> None:
    pick(page, "What do you want to know?", name)


def go(page: Any, tool: str) -> None:
    page.goto(re.sub("#.*", f"#/math/{tool}", page.url))


# --- The engine ---


def test_calculations_are_exact(page: Any) -> None:
    wanted = {
        "0.1+0.2": "3/10", "1/3+1/6": "1/2", "2^3^2": "512/1", "-2^2": "-4/1", "(-2)^2": "4/1", "2^-3": "1/8", "2(3+4)": "14/1", "(1+2)(3+4)": "21/1",
        "10-4-3": "3/1", "100/10/5": "2/1", "2+3*4^2": "50/1", "--3": "3/1", "5!": "120/1", "3!!": "720/1", "2*3!": "12/1", "200+10%": "220/1", "200-10%": "180/1", "50%*80": "40/1",
        "-7 mod 3": "2/1", "7.5 mod 2": "3/2", "√16": "4/1", "sqrt(1/4)": "1/2", "27^(1/3)": "3/1", "(-8)^(1/3)": "-2/1", "root(32;5)": "2/1", "2²+3³": "31/1", "10⁻²": "1/100",
        "sin 30": "1/2", "cos(60)": "1/2", "tan 45": "1/1", "sin(180)": "0/1", "log(1000)": "3/1", "log(8;2)": "3/1", "log2(1024)": "10/1", "ln(1)": "0/1", "ncr(49;6)": "13983816/1", "npr(5,2)": "20/1",
        "gcd(12;18;30)": "6/1", "lcm(4,6)": "12/1", "max(1;3;2)": "3/1", "min(1/2;1/3)": "1/3", "mean(1;2)": "3/2", "round(2.567;2)": "257/100", "round(-2.5)": "-3/1", "floor(-2.5)": "-3/1", "ceil(-2.5)": "-2/1",
        "1,234.5+1": "2471/2", "max(1,234)": "234/1", "3×4÷2−1": "5/1", "1e3": "1000/1", "abs(-3)": "3/1", "0^0": "1/1", "(1+2": "3/1", "SIN(30)": "1/2",
    }  # fmt: skip
    assert dict(zip(wanted, calculate(page, *wanted), strict=True)) == wanted
    assert calculate(page, "1,5+1,5", "1.234,5", "max(1,5;2)", decimal=",") == ["3/1", "2469/2", "2/1"]


def test_other_functions_are_as_exact_as_a_computer_can_be(page: Any) -> None:
    wanted = {
        "2^0.5": math.sqrt(2), "sin(37)": math.sin(math.radians(37)), "cos 100": math.cos(math.radians(100)), "tan(10)": math.tan(math.radians(10)), "asin(0.3)": math.degrees(math.asin(0.3)),
        "acos(0.3)": math.degrees(math.acos(0.3)), "atan(2)": math.degrees(math.atan(2)), "ln(10)": math.log(10), "log(5)": math.log10(5), "exp(2)": math.exp(2), "pi": math.pi, "2pi": 2 * math.pi, "e^2": math.e**2,
        "sinh(1)": math.sinh(1), "cosh(1)": math.cosh(1), "tanh(1)": math.tanh(1), "cbrt(2)": 2 ** (1 / 3), "1.5^2.5": 1.5**2.5, "ln(2^5000)": 5000 * math.log(2), "tau": math.tau, "phi": (1 + math.sqrt(5)) / 2,
    }  # fmt: skip
    for (text, value), found in zip(wanted.items(), calculate(page, *wanted), strict=True):
        assert found == pytest.approx(value, rel=1e-12), text
    assert calculate(page, "sin(pi)", "cos(pi)", "sin(1)", degrees=False) == [
        "0/1",
        -1,
        pytest.approx(math.sin(1)),
    ]


def test_random_calculations_agree_with_python(page: Any) -> None:
    dice = random.Random(22)  # noqa: S311 - the same numbers every time

    def make(depth: int) -> tuple[str, Fraction]:
        if depth == 0 or dice.random() < 0.2:
            digits = dice.choice([str(dice.randint(0, 99)), f"{dice.randint(0, 99)}.{dice.randint(0, 999)}"])
            return digits, Fraction(digits)
        kind = dice.choice("+-*/n^")
        left, a = make(depth - 1)
        if kind == "n":
            return f"(-{left})" if not left.startswith("-") else f"(-({left}))", -a
        if kind == "^":
            power = dice.randint(0, 3)
            return f"({left})^{power}", a**power
        right, b = make(depth - 1)
        if kind == "/" and b == 0:
            kind = "+"
        value = {"+": a + b, "-": a - b, "*": a * b}[kind] if kind != "/" else a / b
        return f"({left}{kind}{right})", value

    made = [make(5) for _ in range(400)]
    made = [(text, value) for text, value in made if len(text) <= 1000]
    found = calculate(page, *(text for text, _value in made))
    assert [Fraction(item) for item in found] == [value for _text, value in made]
    assert len(made) > 300


HOSTILE = [
    "constructor", "__proto__", "toString()", "constructor(1)", "hasownproperty(1)", "valueof", "alert(1)", "eval(1)", "window.location", "a.b", "a[0]", "`1`", "'1'", '"1"', "1;2", "1=1", "x=3", "1 2", "1..2",
    "1+", "*3", ")", "2)", "()", "sin", "sin()", "ncr(1)", "ncr(1;2;3)", "1/0", "1 mod 0", "0^-1", "sqrt(-1)", "ln(0)", "log(5;1)", "asin(2)", "tan(90)", "ncr(1.5;1)", "gcd(1.5;2)", "2.5!", "(-1)!", "3001!", "99999!",
    "9^9^9", "9^9^9^9", "10^100000", "2^99999999999999999999", "1e999999", "1e99999999", "exp(1000)", "exp(exp(10))", "(" * 200, "(" * 900 + "1", "-" * 900 + "1", "√" * 900 + "2", "sin " * 200 + "1", "2^" * 400 + "2", "1" * 1001,
    "root(2;0)", "root(2;1001)", "round(1;101)", "ncr(100000;50000)", "npr(1000000;5001)", "\x00", "\u202e1", "１", "💥", "",
]  # fmt: skip


def test_hostile_calculations_end_at_once_with_an_explanation(page: Any) -> None:
    found = calculate(page, *HOSTILE)
    for text, reply in zip(HOSTILE, found, strict=True):
        assert isinstance(reply, str) and reply.startswith("! "), (text[:40], reply)
        assert reply[2].isupper() or reply[2] == "“", reply
        assert not re.search(r"undefined|NaN|BigInt|RangeError|function|token", reply), reply


def test_heavy_calculations_stay_within_their_limits(page: Any) -> None:
    texts = [
        "+".join(["3000!"] * 100), "*".join(["2999!"] * 100), "ncr(49999;4999)" + "+ncr(49999;4999)" * 50, "gcd(3000!;2999!+1)", "root(9^9999;999)", "/".join(["1.0000001^9999"] * 60),
        "+".join(f"1/{number}" for number in range(100, 350)), "2" * 999, "sin(9^999)", "mean(" + ";".join(["3000!"] * 50) + ")", "round(" * 90 + "1/3" + ";50)" * 90,
    ]  # fmt: skip
    calculate(page, *(text[:1000].rstrip("+*/!") for text in texts))


def test_each_limit_holds_on_its_own(page: Any) -> None:
    long = "This number is too large."
    wanted = {
        "3000!*3000!": long, "1/3000!/3000!": long, "1e12001": long, "1e-12001": long, "ncr(20000;5001)": long, "npr(9000;5001)": long,
        "2^0.5/0": "Nothing can be divided by zero.", "1/(2^0.5-2^0.5)": "Nothing can be divided by zero.",
    }  # fmt: skip
    assert dict(zip(wanted, calculate(page, *wanted), strict=True)) == {
        text: f"! {problem}" for text, problem in wanted.items()
    }
    # A computer that is so slow that a second passes between two looks at the clock.
    page.evaluate("() => { let now = performance.now(); performance.now = () => now += 1000; }")
    assert page.evaluate(CALCULATE, [["1+2+3"], {}])[0][0] == "! This takes too long to work out."


def test_numbers_are_written_for_people(page: Any) -> None:
    reply = page.evaluate(
        """async list => { const { calculate, write } = await import('/addons/math/evaluate.js');
        return list.map(([text, options]) => { const { text: out, exact } = write(calculate(text), options); return out.replaceAll('\\u202f', ' ') + (exact ? '' : ' ~'); }); }""",
        [["1234567.5", {}], ["1234567.5", {"decimal": ","}], ["1/3", {}], ["2/3", {}], ["-1/8", {}], ["10^29", {}], ["10^40", {}], ["2^200", {}], ["10^-5000", {}], ["10^5000/3", {}], ["1/3^900", {}], ["pi*10^20", {}],
         ["1/10^8*pi", {}], ["2/3", {"places": 2}], ["-0.001", {"places": 2}], ["1234.5", {"places": 2}], ["1/3", {"places": 0}], ["999.9999", {"places": 1}], ["0", {}], ["9999", {}], ["99999999999999.99", {}]],
    )  # fmt: skip
    assert reply == [
        "1 234 567.5", "1 234 567,5", "0.333333333333 ~", "0.666666666667 ~", "−0.125", "100 000 000 000 000 000 000 000 000 000", "1 × 10⁴⁰", "1.60693804426 × 10⁶⁰ ~", "1 × 10⁻⁵⁰⁰⁰ ~", "3.33333333333 × 10⁴⁹⁹⁹ ~",
        "3.89825955719 × 10⁻⁴³⁰ ~", "3.14159265359 × 10²⁰ ~", "3.14159265359 × 10⁻⁸ ~", "0.67 ~", "0.00 ~", "1234.50", "0 ~", "1000.0 ~", "0", "9999", "99 999 999 999 999.99",
    ]  # fmt: skip


# --- What the tools work out ---


def test_statistics_agree_with_python(page: Any) -> None:
    dice = random.Random(5)  # noqa: S311 - the same numbers every time
    for size in (1, 2, 3, 10, 501):
        values = [Fraction(dice.randint(-9999, 9999), 100) for _ in range(size)]
        found = page.evaluate(
            """async text => { const { readList, statistics } = await import('/addons/math/figures.js'); const { toNumber } = await import('/addons/math/exact.js');
            const all = statistics(readList(text, '.')); const out = {}; for (const [name, value] of Object.entries(all)) if (value !== null && !Array.isArray(value)) out[name] = typeof value === 'object' ? toNumber(value) : value; return out; }""",
            "\n".join(str(float(value)) for value in values),
        )
        near = {"mean": statistics.mean(values), "median": statistics.median(values), "variance": statistics.pvariance(values), "deviation": statistics.pstdev(values), "sum": sum(values)}  # fmt: skip
        if size > 1:
            low, _middle, high = statistics.quantiles(values, n=4, method="inclusive")
            near |= {"low": low, "high": high, "sample": statistics.variance(values), "sampleDeviation": statistics.stdev(values)}  # fmt: skip
        assert {name: found[name] for name in near} == {
            name: pytest.approx(float(value)) for name, value in near.items()
        }
        assert (
            found["count"] == size
            and found["least"] == float(min(values))
            and found["most"] == float(max(values))
        )


def test_primes_divisors_and_fractions(page: Any) -> None:
    found = page.evaluate(
        """async () => { const { primesOf, commonOf, repeating } = await import('/addons/math/algebra.js'); const text = pairs => pairs.map(([p, n]) => `${p}^${n}`).join(' ');
        const started = performance.now(); const slow = text(primesOf(99999999999973n)); const time = performance.now() - started;
        const all = []; for (let n = 2n; n < 2000n; n += 1n) if (primesOf(n).reduce((a, [p, k]) => a * p ** BigInt(k), 1n) !== n) all.push(String(n));
        return [text(primesOf(360n)), text(primesOf(97n)), slow, time < 1500, all, String(commonOf([12n, 18n]).divisor), String(commonOf([4n, 6n, 10n]).multiple),
          repeating({ n: 1n, d: 7n }), repeating({ n: 1n, d: 6n }), repeating({ n: 1n, d: 8n }), repeating({ n: 1n, d: 997n })]; }"""
    )
    assert found == [
        "2^3 3^2 5^1", "97^1", "99999999999973^1", True, [], "6", "60", {"start": "", "repeating": "142857"}, {"start": "1", "repeating": "6"}, {"start": "125", "repeating": ""}, None,
    ]  # fmt: skip


def test_dates_agree_with_the_calendar(page: Any) -> None:
    dice = random.Random(9)  # noqa: S311 - the same numbers every time
    first = datetime.date(1900, 1, 1).toordinal()
    pairs = [
        (datetime.date.fromordinal(first + dice.randint(0, 90_000)), dice.randint(0, 2000))
        for _ in range(200)
    ]
    found = page.evaluate(
        """async pairs => { const { addDays, between, readDay, writeDay } = await import('/addons/math/figures.js');
        return pairs.map(([day, count]) => { const from = readDay(day); const to = addDays(from, count); const gap = between(from, to); return [writeDay(to), gap.days, gap.working]; }); }""",
        [[day.isoformat(), count] for day, count in pairs],
    )
    for (day, count), reply in zip(pairs, found, strict=True):
        working = sum((day + datetime.timedelta(days=step)).weekday() < 5 for step in range(count))
        assert reply == [(day + datetime.timedelta(days=count)).isoformat(), count, working], (day, count)
    assert page.evaluate(
        """async () => { const { addMonths, between, readDay, writeDay } = await import('/addons/math/figures.js'); const { years, months, rest } = between(readDay('2024-02-29'), readDay('2027-03-01'));
        return [writeDay(addMonths(readDay('2024-01-31'), 1)), writeDay(addMonths(readDay('2024-02-29'), 12)), writeDay(addMonths(readDay('2024-01-31'), -2)), years, months, rest]; }"""
    ) == ["2024-02-29", "2025-02-28", "2023-11-30", 3, 0, 1]


def test_units_are_exact_and_come_back(page: Any) -> None:
    found = page.evaluate(
        """async () => { const { convert, GROUPS } = await import('/addons/math/units.js'); const { whole } = await import('/addons/math/exact.js');
        const bad = []; const all = {};
        for (const group of GROUPS) for (const a of group.units) for (const b of group.units) { const back = convert(convert(whole(7), a, b), b, a); if (back.n !== 7n || back.d !== 1n) bad.push(`${a.id} ${b.id}`); const to = convert(whole(1), a, b); all[`${a.id} ${b.id}`] = `${to.n}/${to.d}`; }
        return [bad, all]; }"""
    )
    assert found[0] == []
    units = {pair: Fraction(value) for pair, value in found[1].items()}
    wanted = {
        "mi km": Fraction("1.609344"), "ft in": 12, "yd ft": 3, "lb oz": 16, "st lb": 14, "ton lb": 2000, "C F": Fraction("33.8"), "F C": Fraction(-155, 9), "C K": Fraction("274.15"), "uscup usfloz": 8, "usgal uspt": 8, "ukpt ukfloz": 20,
        "ukgal ukpt": 8, "cup tbsp": Fraction(50, 3), "tbsp tsp": 3, "ac ft2": 43560, "mi2 ac": 640, "ms kmh": Fraction("3.6"), "mph fts": Fraction(22, 15), "kn kmh": Fraction("1.852"), "w h": 168, "y d": Fraction("365.2425"),
        "GiB MiB": 1024, "GB MB": 1000, "B bit": 8, "Mbit kB": 125, "TiB GB": Fraction("1099.511627776"),
    }  # fmt: skip
    assert {pair: units[pair] for pair in wanted} == wanted


def test_the_rule_of_three(page: Any) -> None:
    go(page, "three")
    expect(answer(page)).to_have_text("20")
    page.get_by_text("Step by step").click()
    expect(page.locator(".mt-steps")).to_contain_text("Multiply crosswise: 3 × x = 12 × 5")
    pick(page, "How they belong together", "Inverse")
    expect(answer(page)).to_have_text("7.2")
    expect(page.locator(".mt-steps")).to_contain_text("Both pairs have the same product: 3 × 12 = 5 × x")
    # Any box can be the empty one.
    write(page, "If this", "")
    write(page, "belongs to this.", "9")
    expect(answer(page)).to_have_text("3.75")
    pick(page, "How they belong together", "Direct")
    expect(answer(page)).to_have_text("6.66666666667")
    write(page, "If this", "0")
    expect(page.locator(".mt-answer")).to_contain_text("Leave exactly one box empty")
    write(page, "belongs to this.", "")
    expect(page.locator(".mt-answer")).to_contain_text("With 0 in this place")
    press(page, "Clear")
    expect(page.locator(".mt-answer")).to_contain_text("Fill in three boxes")


def test_the_compound_rule_of_three(page: Any) -> None:
    go(page, "compound")
    expect(answer(page)).to_have_text("15")
    press(page, "Add a quantity")
    expect(page.locator(".mt-answer")).to_contain_text("Fill in all numbers")
    entry = page.locator(".mt-quantities > li").last
    entry.get_by_role("textbox", name="Quantity").fill("Machines")
    entry.get_by_role("textbox", name="Known case").fill("2")
    entry.get_by_role("textbox", name="Asked case").fill("5")
    expect(answer(page)).to_have_text("37.5")
    entry.get_by_role("button", name="Inverse").click()
    expect(answer(page)).to_have_text("6")
    page.get_by_text("Step by step").click()
    expect(page.locator(".mt-steps")).to_contain_text(
        "Machines: from 2 to 5. Inverse, so multiply by 2 / 5. “Days” gets smaller."
    )
    expect(page.locator(".mt-steps")).to_contain_text("x = 10 × 8 / 6 × 6 / 8 × 180 / 120 × 2 / 5")
    press(page, "Add a case")
    expect(page.locator(".mt-answer")).to_have_count(2)
    for item, text in zip(page.locator(".mt-quantities > li").all(), ("16", "6", "120", "2"), strict=True):
        item.get_by_role("textbox", name="Asked case 2").fill(text)
    expect(page.locator(".mt-answer .mt-result").last).to_have_text("5")
    expect(answer(page)).to_have_text("6")
    press(page, "Remove the last case")
    entry.get_by_role("button", name="Remove this quantity").click()
    expect(answer(page)).to_have_text("15")
    for _ in range(3):
        page.get_by_role("button", name="Remove this quantity").first.click()
    expect(page.locator(".mt-answer")).to_contain_text("Add at least one quantity")
    expect(page.get_by_role("button", name="Add a quantity")).to_be_focused()


def test_percentages(page: Any) -> None:
    go(page, "percent")
    expect(answer(page)).to_have_text("30")
    choose(page, "How many percent")
    expect(answer(page)).to_have_text("25%")
    choose(page, "More or less")
    expect(answer(page)).to_have_text("25% more")
    write(page, "After", "60")
    expect(answer(page)).to_have_text("25% less")
    write(page, "Before", "0")
    expect(page.locator(".mt-answer:visible")).to_contain_text("This does not work with 0")
    choose(page, "Add or take off")
    expect(answer(page)).to_have_text("40")
    expect(line(page, "You save")).to_have_text("10")
    pick(page, "What happens?", "Increase")
    expect(answer(page)).to_have_text("60")
    choose(page, "Number before")
    expect(answer(page)).to_have_text("50")
    choose(page, "Markup and margin")
    expect(answer(page)).to_have_text("65")
    expect(line(page, "Margin")).to_have_text("23.08%")
    choose(page, "More or less")  # What was typed is still there.
    expect(page.get_by_role("textbox", name="After")).to_have_value("60")


def test_equations(page: Any) -> None:
    go(page, "equations")
    expect(answer(page)).to_have_text("2")
    expect(line(page, "x₂")).to_have_text("3")
    page.get_by_text("Step by step").click()
    steps = page.locator(".mt-steps")
    expect(steps).to_contain_text("D = b² − 4ac = (−5)² − 4 × 1 × 6 = 1")
    for text, wanted, more in (
        ("2x + 3 = 11", "4", "Divide by 2: x = 4"), ("3(y-1)=2y+5", "8", "y = 8"), ("x^2 = 2", "−1.41421356237", "two solutions"), ("x²+2x+1=0", "−1", "exactly one solution"),
        ("x^2 + 2x + 5 = 0", "−1 + 2i", "D is below 0"), ("x^2+4=0", "2i", "i² = −1"), ("-x^2+4=0", "−2", "two solutions"), ("x=x", "Every number", "true for every number"), ("x=x+1", "No solution", "never true"), ("0.5x = 1/3", "0.666666666667", ""),
    ):  # fmt: skip
        write(page, "Equation", text)
        expect(answer(page)).to_have_text(wanted)
        expect(steps).to_contain_text(more)
    for text, problem in (("x^3=8", "up to x²"), ("x+y=1", "2 unknowns: x, y"), ("1=1", "no unknown"), ("2x+3", "has one “=”"), ("1/x=2", "added, multiplied"), ("x=1=2", "has one “=”"), ("alert(x)=1", "unknowns: alert, x")):  # fmt: skip
        write(page, "Equation", text)
        expect(page.locator(".mt-answer")).to_contain_text(problem)


def test_systems_of_equations(page: Any) -> None:
    go(page, "systems")
    expect(answer(page)).to_have_text("5")
    write(page, "Second equation", "2x + 2y = 20")
    expect(answer(page)).to_have_text("Endlessly many solutions")
    write(page, "Second equation", "2x + 2y = 21")
    expect(answer(page)).to_have_text("No solution")
    for text, problem in (("x*y = 5", "can only be added"), ("x^2 + y = 1", "can only be added"), ("1/x = y", "can only be added"), ("x + z = 1", "Here are 3: x, y, z"), ("2x = 4", "")):  # fmt: skip
        write(page, "Second equation", text)
        expect(page.locator(".mt-answer")).to_contain_text(problem)
    expect(answer(page)).to_have_text("2")
    choose(page, "Three unknowns")
    expect(answer(page)).to_have_text("5")
    expect(line(page, "y")).to_have_text("3")
    expect(line(page, "z")).to_have_text("−2")


def test_whole_numbers_fractions_and_chances(page: Any) -> None:
    go(page, "numbers")
    expect(answer(page)).to_have_text("2³ × 3² × 5")
    expect(line(page, "Numbers that divide it")).to_have_text("24")
    write(page, "Whole number", "97")
    expect(page.locator(".mt-answer")).to_contain_text("This is a prime number")
    write(page, "Whole number", "2^60")
    expect(page.locator(".mt-answer")).to_contain_text("Larger ones take too long")
    choose(page, "Common divisor and multiple")
    expect(answer(page)).to_have_text("6")
    expect(line(page, "Least common multiple (LCM)")).to_have_text("36")
    go(page, "fractions")
    expect(answer(page)).to_have_text("3/4")
    write(page, "Number", "1/2 + 5/3")
    expect(line(page, "Mixed number")).to_have_text("2 1/6")
    expect(line(page, "Decimal number")).to_have_text("2.1(6)")
    write(page, "Number", "sqrt(2)")
    expect(page.locator(".mt-answer")).to_contain_text("cannot be written as a fraction")
    go(page, "chances")
    expect(answer(page)).to_have_text(re.compile("13.983.816"))
    choose(page, "Put in order")
    expect(answer(page)).to_have_text("120")
    choose(page, "At least once")
    expect(answer(page)).to_have_text("65.1322%")
    write(page, "Chance of one try, in percent", "120")
    expect(page.locator(".mt-answer:visible")).to_contain_text("between 0 and 100")


def test_statistics_of_a_pasted_list(page: Any) -> None:
    go(page, "statistics")
    write(page, "Numbers", "2, 4 4\n4;5 5 7 9")
    expect(answer(page)).to_have_text("5")
    expect(line(page, "Standard deviation (all)")).to_have_text("2")
    expect(line(page, "Most frequent (mode)")).to_have_text("4 (3 times)")
    write(page, "Numbers", "1 two 3")
    expect(page.locator(".mt-answer")).to_contain_text("“two” is not a number")
    write(page, "Numbers", "1 " * 10_001)
    expect(page.locator(".mt-answer")).to_contain_text("too many numbers")


def test_binary_and_hexadecimal(page: Any) -> None:
    go(page, "bases")
    expect(answer(page)).to_have_text("FF")
    expect(line(page, "Binary")).to_have_text("1111 1111")
    pick(page, "Type of number", "Hexadecimal")
    write(page, "Number", "0xDEAD beef")
    expect(line(page, "Decimal")).to_have_text("3 735 928 559")
    write(page, "Number", "12G")
    expect(page.locator(".mt-answer")).to_contain_text("“g” is no digit of a hexadecimal number")
    choose(page, "Bit by bit")
    expect(answer(page)).to_have_text("8")
    for work, wanted in (("OR", 14), ("XOR", 6), ("Shift left", 12 << 10), ("Shift right", 0)):
        pick(page, "What to do", work)
        expect(answer(page)).to_have_text(f"{wanted:,}".replace(",", " "))
    pick(page, "What to do", "NOT")
    expect(page.get_by_role("textbox", name="Second number")).to_be_hidden()
    expect(line(page, "Decimal, with a sign")).to_have_text("−13")
    expect(line(page, "Hexadecimal")).to_have_text("FFFF FFF3")
    pick(page, "Size", "8 bits")
    write(page, "First number", "256")
    expect(page.locator(".mt-answer:visible")).to_contain_text("does not fit into 8 bits")


def test_pictures_and_videos(page: Any) -> None:
    go(page, "media")
    expect(answer(page)).to_have_text("16:9")
    write(page, "Width", "1366")
    write(page, "Height", "768")
    expect(answer(page)).to_have_text("683:384")
    expect(line(page, "Close to")).to_have_text("16:9")
    choose(page, "New size")
    expect(answer(page)).to_have_text("1280 × 720")
    pick(page, "Which side do you know?", "New height")
    expect(answer(page)).to_have_text("2276 × 1280")
    choose(page, "File size")
    size = (8_000_000 + 192_000) * 5400 / 8
    expect(answer(page)).to_have_text(f"{size / 1e9:.2f} GB")
    expect(line(page, "In GiB")).to_have_text(f"{size / 2**30:.2f}")
    choose(page, "Bitrate for a size")
    expect(line(page, "Video and sound")).to_have_text("1111 kbit/s")
    write(page, "Duration", "1:75:00")
    expect(page.locator(".mt-answer:visible")).to_contain_text("go up to 59")


def test_money(page: Any) -> None:
    go(page, "interest")
    pick(page, "How the interest is meant", "A twelfth every month")
    value = 1000.0
    for _ in range(120):
        value = value * (1 + 0.05 / 12) + 100
    digits = f"{value:.2f}"
    expect(answer(page)).to_have_text(f"{digits[:-6]} {digits[-6:]}")
    expect(line(page, "Paid in")).to_have_text("13 000.00")
    page.get_by_text("Table", exact=True).click()
    expect(page.locator(".mt-table tbody tr")).to_have_count(10)
    write(page, "For how long?", "101")
    expect(page.locator(".mt-answer")).to_contain_text("between 1 month and 100 years")
    go(page, "loan")
    pick(page, "How the interest is meant", "A twelfth every month")
    payment = 10_000 * 0.005 / (1 - 1.005**-48)
    expect(answer(page)).to_have_text(f"{payment:.2f}")
    page.get_by_text("Table", exact=True).click()
    rows = page.locator(".mt-table tbody tr")
    expect(rows).to_have_count(48)
    expect(rows.last.locator("td").last).to_have_text("0.00")
    pick(page, "Payments", "Getting smaller")
    expect(answer(page)).to_have_text(f"{10_000 / 48 + 50:.2f}")
    expect(line(page, "Interest in total")).to_have_text("1225.00")
    write(page, "Interest per year, in percent", "0")
    expect(line(page, "Interest in total")).to_have_text("0.00")
    go(page, "bill")
    expect(answer(page)).to_have_text("30.99")
    expect(page.locator(".mt-answer")).to_contain_text("0.02 are left over")
    write(page, "People", "2.5")
    expect(page.locator(".mt-answer")).to_contain_text("“People” needs a whole number")


def test_dates_and_times(page: Any) -> None:
    go(page, "dates")
    write(page, "From", "2024-02-28")
    write(page, "To", "2026-12-25")
    days = (datetime.date(2026, 12, 25) - datetime.date(2024, 2, 28)).days
    expect(answer(page)).to_have_text(
        f"{days} days" if days < 1000 else f"{days // 1000} {days % 1000:03} days"
    )
    expect(line(page, "That is")).to_have_text("2 years, 9 months, 27 days")
    write(page, "To", "2026-02-30")
    expect(page.locator(".mt-answer")).to_contain_text("Write the date like 2026-12-31")
    choose(page, "Later or earlier")
    write(page, "Date", "2026-12-23")
    expect(answer(page)).to_have_text("2027-01-22")
    expect(line(page, "Day of the week")).to_have_text("Friday")
    pick(page, "Direction", "Earlier")
    pick(page, "Counted in", "Years")
    write(page, "How many?", "5000")
    expect(page.locator(".mt-answer:visible")).to_contain_text("between the years 100 and 9999")
    choose(page, "Hours and minutes")
    expect(answer(page)).to_have_text("4:15:00")
    pick(page, "What to do", "Take away")
    expect(answer(page)).to_have_text("−1:15:00")
    pick(page, "What to do", "Multiply")
    write(page, "Second time, or how many times", "3")
    expect(answer(page)).to_have_text("4:30:00")


# --- The calculator and the pages ---


def test_the_calculator(page: Any, browser: Browser) -> None:
    go(page, "calculator")
    field = page.get_by_role("textbox", name="Calculation")
    expect(field).to_be_focused()
    page.keyboard.type("rent = 850")
    shown = page.locator(".mt-screen .mt-result")
    expect(shown).to_have_text("= 850")
    page.keyboard.press("Enter")
    expect(page.get_by_role("button", name="rent = 850").last).to_be_visible()
    page.keyboard.type("rent*12/7")
    expect(shown).to_have_text("≈ 1457.14285714")
    expect(page.locator(".mt-screen")).to_contain_text("= 10200/7")
    page.keyboard.press("Enter")
    expect(field).to_have_value("")
    page.keyboard.type("ans*7")  # Exactly, without any rounding.
    expect(shown).to_have_text("= 10 200")
    page.keyboard.press("Enter")
    page.keyboard.type("1/0")
    expect(shown).to_have_text("…")
    page.keyboard.press("Enter")
    expect(page.locator(".mt-screen")).to_contain_text("Nothing can be divided by zero.")
    expect(field).to_have_value("1/0")
    page.get_by_role("button", name="rent*12/7").click()
    expect(field).to_have_value("rent*12/7")
    page.reload()
    expect(page.locator(".mt-history > li")).to_have_count(3)
    page.get_by_role("button", name="rent = 850").last.click()
    page.get_by_role("dialog").get_by_role("button", name="Delete this name").click()
    wait_for(lambda: browser.get(f"{API}/state").json["names"] == {})
    press(page, "Clear history")
    page.get_by_role("dialog").get_by_role("button", name="Clear").click()
    expect(page.get_by_text("Your calculations appear here")).to_be_visible()


def test_the_keys_of_the_calculator(open_page: OpenPage) -> None:
    page = open_page("#/math/calculator", **PHONE)
    keys = page.get_by_role("group", name="Keys")

    def tap(*names: str) -> None:
        for name in names:
            keys.get_by_role("button", name=name, exact=True).tap()

    field = page.get_by_role("textbox", name="Calculation")
    expect(field).not_to_be_focused()  # Otherwise the keyboard of the phone would cover the keys.
    tap("7", "Times", "Open bracket", "8", "Plus", "1", "Decimal sign", "5", "Close bracket", "Equals")
    expect(page.locator(".mt-screen .mt-result")).to_have_text("66.5")
    tap("Divide", "2")
    expect(field).to_have_value("ans ÷2")
    tap("Equals", "Square root", "Delete the last sign")
    expect(field).to_have_value("√")
    tap("Delete the last sign")
    page.get_by_text("More keys").tap()
    page.get_by_role("button", name="Sine", exact=True).tap()
    tap("3", "0")
    expect(page.locator(".mt-screen .mt-result")).to_have_text("= 0.5")
    page.get_by_role("button", name="Radians").tap()
    expect(page.locator(".mt-screen .mt-result")).to_have_text("≈ −0.988031624093")
    tap("Delete the last sign", "Delete the last sign", "Delete the last sign")
    expect(field).to_have_value("")


def test_a_comma_as_the_decimal_sign(open_page: OpenPage, browser: Browser) -> None:
    page = open_page("#/math/calculator", locale="pt-BR")
    field = page.get_by_role("textbox", name="Cálculo")
    field.fill("max(1,5; 2,25)*2")
    page.keyboard.press("Enter")
    expect(page.locator(".mt-history")).to_contain_text("max(1,5; 2,25)*2")
    expect(page.locator(".mt-history")).to_contain_text("4,5")
    assert browser.get(f"{API}/state").json["history"][0]["text"] == "max(1.5; 2.25)*2"
    go(page, "customize")
    pick(page, "Separador decimal", "Ponto (1.5)")
    go(page, "calculator")
    page.get_by_role("button", name="max(1.5; 2.25)*2").click()
    expect(field).to_have_value("max(1.5; 2.25)*2")
    expect(page.locator(".mt-screen .mt-result")).to_have_text("= 4.5")
    go(page, "bill")
    expect(page.get_by_role("textbox", name="Conta")).to_have_value("84.50")


def test_units_with_one_click_to_go_on(page: Any) -> None:
    go(page, "units")
    write(page, "Value", "1.5")
    page.get_by_role("button", name=re.compile("^150 Centimetres")).click()
    expect(page.get_by_role("button", name="Unit: Centimetres")).to_be_focused()
    expect(page.get_by_role("button", name=re.compile("^1.5 Metres"))).to_be_visible()
    pick(page, "What do you want to convert?", "Temperature")
    write(page, "Value", "-40")
    expect(page.get_by_role("button", name=re.compile("^−40 °F"))).to_be_visible()
    press(page, "Unit: °C, Celsius")
    page.get_by_role("dialog").get_by_role("button", name="K, Kelvin").click()
    write(page, "Value", "0")
    expect(page.get_by_role("button", name=re.compile("^−273.15 °C"))).to_be_visible()
    write(page, "Value", "1/")
    expect(page.locator(".mt-tool > [role=status]")).to_contain_text("Something is missing at the end.")


def test_tools_are_pinned_hidden_and_moved(page: Any, browser: Browser) -> None:
    names = page.locator(".mt-tools strong")
    expect(names).to_have_text(list(TOOLS))
    press(page, "Customize tools")
    press(page, "Pin Loan")
    expect(page.get_by_role("button", name="Pin Loan")).to_be_focused()
    expect(page.get_by_role("button", name="Pin Loan")).to_have_attribute("aria-pressed", "true")
    press(page, "Show Calculator")
    press(page, "Move Rule of three down")
    expect(page.get_by_role("button", name="Move Rule of three down")).to_be_focused()
    wait_for(
        lambda: browser.get(f"{API}/state").json["prefs"]["order"][:3] == ["calculator", "compound", "three"]
    )
    press(page, "Back")
    expect(page.get_by_role("heading", name="Pinned")).to_be_visible()
    expect(names).to_have_text(
        ["Loan", "Compound rule of three", "Rule of three", *(name for name in TOOLS[3:] if name != "Loan")]
    )
    expect(page.get_by_text("1 hidden")).to_be_visible()
    page.reload()
    expect(names.first).to_have_text("Loan")
    # Another device shows everything again.
    browser.post(f"{API}/prefs", {"prefs": {"hidden": [], "pinned": [], "order": []}})
    expect(names).to_have_text(list(TOOLS))


@pytest.mark.parametrize(("theme", "size"), [("light", DESKTOP), ("dark", PHONE)])
def test_every_tool_follows_the_design(open_page: OpenPage, theme: str, size: dict[str, Any]) -> None:
    page = open_page("#/math", color_scheme=theme, **size)
    for name in TOOLS:
        page.get_by_role("link", name=re.compile(f"^{name}")).first.click()
        expect(page.get_by_role("heading", name=name, exact=True)).to_be_visible()
        for summary in page.locator("summary").all():
            summary.click()
        assert page.evaluate(CHECK_DESIGN) == [], name
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
        press(page, "Back")
        expect(page.get_by_role("link", name=re.compile(f"^{name}")).first).to_be_focused()
    press(page, "Customize tools")
    assert page.evaluate(CHECK_DESIGN) == []


def test_results_are_read_aloud(page: Any) -> None:
    go(page, "three")
    write(page, "then this", "10")
    expect(page.locator(".mt-answer-place [role=status]")).to_have_text("x, the fourth box: 40")
    write(page, "then this", "10+")
    page.keyboard.press("Tab")
    expect(page.get_by_role("textbox", name="then this")).to_have_attribute("aria-invalid", "true")
    expect(page.locator(".mt-boxes")).to_contain_text("Something is missing at the end.")


def test_everything_works_with_a_gamepad(page: Any) -> None:
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.get_by_role("heading", name="Math")).to_be_visible()
    pad = Pad(page)
    pad.press("DOWN")
    pad.go_to("Calculator", ("UP", "LEFT", "DOWN"))
    pad.press("A")
    expect(page.locator(".prompts")).to_contain_text("Select")
    pad.walk_to("7")
    expect(page.locator(".prompts")).to_contain_text("Equals")
    pad.press("A", "A")
    pad.walk_to("Times")
    pad.press("A")
    pad.walk_to("2")
    pad.press("A", "A", "X")  # X takes the last one away.
    expect(page.get_by_role("textbox", name="Calculation")).to_have_value("77×2")
    pad.press("Y")
    expect(page.locator(".mt-screen .mt-result")).to_have_text("154")
    pad.press("B")
    pad.go_to("Rule of three", ("RIGHT", "DOWN", "LEFT"))
    pad.press("A")
    expect(page.get_by_role("textbox", name="If this")).to_be_focused()
    pad.press("DOWN")
    expect(page.get_by_role("textbox", name="then this")).to_be_focused()
    pad.press("A")
    pad.type("0")
    pad.press("START")
    expect(answer(page)).to_have_text("200")
    pad.walk_to("Inverse")
    pad.press("A")
    expect(answer(page)).to_have_text("0.72")
    pad.press("B")
    pad.walk_to("Customize tools")
    pad.press("A")
    pad.walk_to("Pin Calculator")
    pad.press("A", "B")
    expect(page.get_by_role("heading", name="Pinned")).to_be_visible()


def test_the_sign_of_a_number_system_only_counts_at_the_start(open_page: OpenPage) -> None:
    read = open_page("#/math").evaluate("""async () => {
      const { readBase } = await import('/addons/math/figures.js');
      const read = (text, base) => { try { return String(readBase(text, base)); } catch (error) { return error.message; } };
      return [read('0x1F', 16), read('-0b101', 2), read('0b1', 16), read('12', 10), read('10x5', 16), read('10b1', 2), read('0x', 16), read('0x0x1', 16)];
    }""")
    assert read[:4] == ["31", "-5", "177", "12"]
    assert read[4:6] == ["“x” is no digit of a hexadecimal number.", "“b” is no digit of a binary number."]
    assert read[6:] == ["Type a number.", "“x” is no digit of a hexadecimal number."]
