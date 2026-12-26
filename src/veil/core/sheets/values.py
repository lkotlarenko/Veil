# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Numbers and days the way people and banks write them. How a whole column is written says how each of its cells is meant."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from datetime import date
from decimal import Decimal, InvalidOperation

ORDERS = ("dmy", "mdy", "ymd")
_NUMBER = re.compile(r"\d[\d.,'\u2019 ]*|[.,]\d+")
_DAY = re.compile(r"(\d{1,4})\s*[-/.\s]\s*(\d{1,2})\s*[-/.\s]\s*(\d{1,4})(?:\D.*)?")
_NAMED = re.compile(
    r"(?:[a-z]+,? )?(\d{1,2})(?:st|nd|rd|th)?(?: de|\.)?[ -]?([a-z]{3})[a-z]*\.?(?: de|,)?[ -]?(\d{2,4})\b"
)
_AMERICAN = re.compile(r"(?:[a-z]+, )?([a-z]{3})[a-z]*\.? (\d{1,2})(?:st|nd|rd|th)?,? (\d{4})\b")
_MONTHS = {
    name: number
    for number, names in enumerate(
        ("jan ene", "feb fev", "mar", "apr abr", "may mai", "jun", "jul", "aug ago", "sep set", "oct out", "nov", "dec dez dic"), 1
    )
    for name in names.split()
}  # fmt: skip


def decimal_sign(texts: Sequence[str]) -> str:
    """Return the sign in front of the cents: a point or a comma."""
    votes = {".": 0, ",": 0}
    for text in texts:
        found = _NUMBER.search(text)
        number = found[0].strip(" .,'\u2019") if found else ""
        point, comma = number.rfind("."), number.rfind(",")
        if point >= 0 and comma >= 0:
            votes["." if point > comma else ","] += 3
        elif point >= 0 or comma >= 0:
            sign = "." if point >= 0 else ","
            # "1.234" is a thousand, and "1.5" or "12.50" is not. Two of the same sign can only be thousands.
            thousands = number.count(sign) > 1 or (
                len(number) - number.rfind(sign) == 4 and not number.startswith("0")
            )
            votes["," if (sign == ".") == thousands else "."] += 1 if thousands else 2
    return "," if votes[","] > votes["."] else "."


def read_number(text: str, sign: str = ".") -> Decimal | None:
    """Read "R$ 1.234,56", "(12.50)", "12,50-" or "1 234". Without a number, return nothing."""
    text = unicodedata.normalize("NFKC", text).replace("\u2212", "-").replace("\u2013", "-").strip()
    found = _NUMBER.findall(text)
    if len(found) != 1:
        return None
    whole, _, rest = found[0].partition(sign)
    digits = re.sub(r"[.,'\u2019 ]", "", whole)
    rest = rest.strip()
    if rest and not rest.isdigit():
        return None
    try:
        number = Decimal(f"{digits or 0}.{rest or 0}")
    except InvalidOperation:
        return None
    around = text.replace(found[0], "\0", 1)
    less = "-" in around or ("(" in around and ")" in around)
    return -number if less else number


def day_order(texts: Sequence[str], usual: str = "dmy") -> str:
    """Whether the day, the month or the year comes first. If every day fits both ways, ``usual`` decides."""
    parts = [match for text in texts if (match := _DAY.fullmatch(text.strip()))]
    if any(len(match[1]) == 4 for match in parts):
        return "ymd"
    if any(int(match[1]) > 12 for match in parts):
        return "dmy"
    return "mdy" if any(int(match[2]) > 12 for match in parts) else usual


def read_day(text: str, order: str = "dmy") -> date | None:
    text = text.strip()
    if re.fullmatch(r"[12]\d{7}", text):
        parts = (text[:4], text[4:6], text[6:])
    elif match := _DAY.fullmatch(text):
        first, second, third = match.groups()
        if len(first) == 4:
            order = "ymd"
        parts = {"dmy": (third, second, first), "mdy": (third, first, second), "ymd": (first, second, third)}[
            order
        ]
    else:
        plain = "".join(
            sign for sign in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(sign)
        )
        if (named := _NAMED.match(plain)) and named[2] in _MONTHS:
            parts = (named[3], str(_MONTHS[named[2]]), named[1])
        elif (named := _AMERICAN.match(plain)) and named[1] in _MONTHS:
            parts = (named[3], str(_MONTHS[named[1]]), named[2])
        else:
            return None
    year, month, day = map(int, parts)
    if len(parts[0]) <= 2:
        year += 2000 if year < 70 else 1900
    try:
        found = date(year, month, day)
    except ValueError:
        return None
    return found if 1900 <= found.year <= 2200 else None
