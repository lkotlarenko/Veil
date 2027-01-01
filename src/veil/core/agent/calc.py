# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Exact sums and dates for models, which often get them wrong. Nothing here runs code: a sum is read piece by piece."""

from __future__ import annotations

import ast
import calendar
import math
import re
from collections.abc import Callable
from datetime import date, timedelta
from decimal import ROUND_HALF_EVEN, Context, Decimal, DecimalException, localcontext

MAX_SUM = 500
MAX_PARTS = 200
MAX_POWER = 10_000
DIGITS = 34
_SIGNS: dict[type[ast.operator], Callable[[Decimal, Decimal], Decimal]] = {
    ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b,
    ast.FloorDiv: lambda a, b: (a / b).to_integral_value("ROUND_FLOOR"), ast.Mod: lambda a, b: a - b * (a / b).to_integral_value("ROUND_FLOOR"),
}  # fmt: skip
_NAMES = {"pi": Decimal("3.141592653589793238462643383279503"), "e": Decimal("2.718281828459045235360287471352662")}  # fmt: skip


def _round(*values: Decimal) -> Decimal:
    places = int(values[1]) if len(values) > 1 else 0
    if not -20 <= places <= 20:
        raise ValueError("round to at most 20 places")
    return values[0].quantize(Decimal(1).scaleb(-places))


def _by_float(function: Callable[[float], float]) -> Callable[..., Decimal]:
    return lambda value: Decimal(repr(function(float(value))))


_FUNCTIONS: dict[str, Callable[..., Decimal]] = {
    "sqrt": lambda a: a.sqrt(), "abs": abs, "round": _round, "ln": lambda a: a.ln(), "log": lambda a: a.log10(), "log10": lambda a: a.log10(), "exp": lambda a: a.exp(),
    "min": lambda *a: min(a), "max": lambda *a: max(a), "sum": lambda *a: sum(a, Decimal(0)), "floor": lambda a: a.to_integral_value("ROUND_FLOOR"),
    "ceil": lambda a: a.to_integral_value("ROUND_CEILING"), "sin": _by_float(math.sin), "cos": _by_float(math.cos), "tan": _by_float(math.tan),
}  # fmt: skip


def _value(node: ast.AST, left: list[int]) -> Decimal:
    left[0] -= 1
    if left[0] < 0:
        raise ValueError("the sum is too long")
    if isinstance(node, ast.Constant) and type(node.value) in {int, float}:
        return Decimal(repr(node.value))
    if isinstance(node, ast.Name) and node.id in _NAMES:
        return _NAMES[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
        value = _value(node.operand, left)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp):
        one, two = _value(node.left, left), _value(node.right, left)
        if isinstance(node.op, ast.Pow):
            if abs(two) > MAX_POWER:
                raise ValueError("the power is too large")
            return Decimal(one**two)
        if type(node.op) in _SIGNS:
            return _SIGNS[type(node.op)](one, two)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCTIONS and not node.keywords and node.args:  # fmt: skip
        return _FUNCTIONS[node.func.id](*(_value(one, left) for one in node.args))
    raise ValueError(f"only numbers, + - * / // % ** ( ) and {', '.join(_FUNCTIONS)} are known")


def calculate(text: str) -> str:
    """Return the value of a sum such as ``(1200 * 1.19) / 3``. Raise a ValueError with the reason if that is not possible."""
    if len(text) > MAX_SUM:
        raise ValueError("the sum is too long")
    clean = re.sub(r"(\d+(?:\.\d+)?)\s*%(?!\s*[\w(])", r"(\1/100)", text.strip())
    clean = clean.replace("×", "*").replace("÷", "/").replace("−", "-").replace("^", "**")
    try:
        with localcontext(Context(prec=DIGITS, rounding=ROUND_HALF_EVEN, Emax=100_000, Emin=-100_000)):
            value = _value(ast.parse(clean, mode="eval").body, [MAX_PARTS])
            if not value.is_finite():
                raise ValueError("there is no result")
            value = value.normalize()
            if value and not -7 <= value.adjusted() < 31:
                return f"{value:E}"
            return f"{value:f}" if value else "0"
    except ZeroDivisionError:
        raise ValueError("a division by zero") from None
    except (DecimalException, OverflowError):
        raise ValueError("there is no result") from None
    except (SyntaxError, RecursionError, MemoryError, TypeError):
        raise ValueError("this is not a sum that can be read") from None


def moved(day: date, days: int = 0, weeks: int = 0, months: int = 0, years: int = 0) -> date:
    """Go on from a day. The end of a shorter month is its last day."""
    month = day.month - 1 + months + 12 * years
    year = day.year + month // 12
    if not 1 <= year <= 9999:
        raise ValueError("this is too far away")
    month = month % 12 + 1
    there = date(year, month, min(day.day, calendar.monthrange(year, month)[1]))
    try:
        return there + timedelta(days=days + 7 * weeks)
    except OverflowError:
        raise ValueError("this is too far away") from None


def between(first: date, second: date) -> str:
    days = (second - first).days
    early, late = sorted((first, second))
    months = (late.year - early.year) * 12 + late.month - early.month
    if moved(early, months=months) > late:
        months -= 1
    rest = (late - moved(early, months=months)).days
    workdays = sum(1 for one in range(min(abs(days), 40_000)) if (early + timedelta(days=one)).weekday() < 5)
    return (f"{days} days from {first} ({first:%A}) to {second} ({second:%A}). That is {months // 12} years, {months % 12} months and {rest} days,"
            f" or {abs(days) // 7} weeks and {abs(days) % 7} days. {workdays} of the days are Monday to Friday, without the last day.")  # fmt: skip
