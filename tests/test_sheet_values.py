# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Numbers and days in the ways that people and banks write them."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from veil.core.sheets.values import day_order, decimal_sign, read_day, read_number


@pytest.mark.parametrize(("texts", "sign"), [
    (["1.234,56", "12"], ","), (["1,234.56"], "."), (["12,5", "7"], ","), (["12.50"], "."), (["1.234", "5.678"], ","), (["1,234"], "."),
    (["1.234.567"], ","), (["R$ 10,00", "1.000"], ","), (["$1,000", "10.00"], "."), (["0.125"], "."), ([], "."), (["12", "x"], "."),
])  # fmt: skip
def test_the_column_says_how_cents_are_written(texts: list[str], sign: str) -> None:
    assert decimal_sign(texts) == sign


@pytest.mark.parametrize(("text", "sign", "number"), [
    ("R$ 1.234,56", ",", "1234.56"), ("-R$ 5,00", ",", "-5.00"), ("R$ -5,00", ",", "-5.00"), ("(12.50)", ".", "-12.50"), ("12,50-", ",", "-12.50"),
    ("1 234,5", ",", "1234.5"), ("1\u202f234,5 €", ",", "1234.5"), ("1'234.50", ".", "1234.50"), ("\u22127", ".", "-7"), ("+3.10", ".", "3.10"),
    (".5", ".", "0.5"), ("1,234", ".", "1234"), ("US$ 3", ".", "3"), ("", ".", None), ("free", ".", None), ("1.2.3,4,5", ",", None),
    ("3 x 4", ".", None), ("1e5", ".", None), ("٣", ".", "3"),
])  # fmt: skip
def test_numbers(text: str, sign: str, number: str | None) -> None:
    assert read_number(text, sign) == (None if number is None else Decimal(number))


@pytest.mark.parametrize(("texts", "order"), [
    (["03/04/2026", "25/12/2025"], "dmy"), (["03/04/2026", "12/25/2025"], "mdy"), (["2026-03-04"], "ymd"), (["03/04/2026"], "mdy"),
])  # fmt: skip
def test_the_column_says_what_comes_first(texts: list[str], order: str) -> None:
    assert day_order(texts, "mdy") == order


@pytest.mark.parametrize(("text", "order", "day"), [
    ("2026-03-09", "dmy", (2026, 3, 9)), ("2026-03-09T10:11:12Z", "mdy", (2026, 3, 9)), ("20260309", "dmy", (2026, 3, 9)), ("9.3.26", "dmy", (2026, 3, 9)),
    ("3/9/2026 10:00 PM", "mdy", (2026, 3, 9)), ("09/03/99", "dmy", (1999, 3, 9)), ("9 Mar 2026", "dmy", (2026, 3, 9)), ("Mon, March 9, 2026", "dmy", (2026, 3, 9)),
    ("9 de março de 2026", "dmy", (2026, 3, 9)), ("9 dic 2026", "dmy", (2026, 12, 9)), ("31/02/2026", "dmy", None), ("9999-01-01", "dmy", None),
    ("soon", "dmy", None), ("", "dmy", None), ("12", "dmy", None),
])  # fmt: skip
def test_days(text: str, order: str, day: tuple[int, int, int] | None) -> None:
    assert read_day(text, order) == (date(*day) if day else None)
