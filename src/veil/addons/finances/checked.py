# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Checks what a page or a file says, before it gets into the tables."""

from __future__ import annotations

from collections.abc import Collection
from datetime import date
from decimal import Decimal
from typing import Any

from veil.addons.finances.schema import MAX_AMOUNT, MAX_NAME
from veil.core.errors import Problem
from veil.core.finding import plain
from veil.core.i18n import N, language, number_text

IN, OUT, MOVE = "in", "out", "move"
UNREADABLE = N("Veil could not read this request.")
COLOURS = ("blue", "teal", "green", "yellow", "orange", "red", "pink", "purple", "gray")
# How many digits follow the point. All others have two.
_WHOLE = {
    "BIF",
    "CLP",
    "DJF",
    "GNF",
    "ISK",
    "JPY",
    "KMF",
    "KRW",
    "PYG",
    "RWF",
    "UGX",
    "UYI",
    "VND",
    "VUV",
    "XAF",
    "XOF",
    "XPF",
}
_THREE = {"BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND"}
CURRENCIES = (
    "USD", "EUR", "BRL", "GBP", "JPY", "CNY", "INR", "CAD", "AUD", "CHF", "MXN", "ARS", "CLP", "COP", "PEN", "UYU", "PYG", "BOB", "VES", "CRC",
    "GTQ", "HNL", "NIO", "PAB", "DOP", "CUP", "SEK", "NOK", "DKK", "ISK", "PLN", "CZK", "HUF", "RON", "BGN", "RSD", "MKD", "ALL", "BAM", "MDL",
    "UAH", "RUB", "BYN", "GEL", "AMD", "AZN", "KZT", "UZS", "KGS", "TJS", "TMT", "TRY", "ILS", "SAR", "AED", "QAR", "KWD", "BHD", "OMR", "JOD",
    "LBP", "SYP", "IQD", "IRR", "YER", "EGP", "MAD", "DZD", "TND", "LYD", "SDG", "ETB", "KES", "TZS", "UGX", "RWF", "BIF", "DJF", "SOS", "NGN",
    "GHS", "XOF", "XAF", "GMD", "GNF", "SLE", "LRD", "CVE", "MRU", "STN", "AOA", "ZAR", "NAD", "BWP", "SZL", "LSL", "MZN", "ZMW", "ZWG", "MWK",
    "MGA", "MUR", "SCR", "KMF", "ERN", "PKR", "BDT", "LKR", "NPR", "BTN", "MVR", "AFN", "KRW", "KPW", "TWD", "HKD", "MOP", "SGD", "MYR", "IDR",
    "THB", "VND", "PHP", "KHR", "LAK", "MMK", "BND", "MNT", "NZD", "FJD", "PGK", "SBD", "TOP", "WST", "VUV", "XPF", "JMD", "TTD", "BBD", "BSD",
    "BZD", "BMD", "KYD", "XCD", "AWG", "GYD", "SRD", "HTG", "FKP", "GIP", "SHP",
)  # fmt: skip


def digits(currency: str) -> int:
    return 0 if currency in _WHOLE else 3 if currency in _THREE else 2


_SIGNS = {
    "USD": "$",
    "EUR": "€",
    "BRL": "R$",
    "GBP": "£",
    "JPY": "¥",
    "INR": "₹",
    "KRW": "₩",
    "ILS": "₪",
    "UAH": "₴",
    "TRY": "₺",
    "VND": "₫",
}


def as_decimal(cents: int, currency: str) -> Decimal:
    return Decimal(cents).scaleb(-digits(currency))


def from_decimal(number: Decimal, currency: str) -> int:
    """The amount in the smallest unit. More digits than the currency has are a mistake, and not rounded away."""
    cents = number.scaleb(digits(currency)) if abs(number) < MAX_AMOUNT else Decimal(MAX_AMOUNT + 1)
    if cents != cents.to_integral_value() or abs(cents) > MAX_AMOUNT:
        raise Problem("Enter an amount.")
    return int(cents)


def money_text(cents: int, currency: str) -> str:
    """Write an amount as people do in the current language, such as "R$ 1.234,50" or "$1,234.50"."""
    whole_part, _, rest = f"{abs(as_decimal(cents, currency)):f}".partition(".")
    point = number_text(1.5)[1]
    number = number_text(int(whole_part)) + (f"{point}{rest}" if rest else "")
    sign, less = _SIGNS.get(currency, currency), "-" if cents < 0 else ""
    if language().split("-")[0] in {"en", "ja", "zh", "ko"}:
        return f"{less}{sign}{'' if currency in _SIGNS else chr(0xA0)}{number}"
    return f"{less}{sign}\xa0{number}" if language().startswith("pt") else f"{less}{number}\xa0{sign}"


def key(value: object) -> int:
    """A number of the database. Anything else is 0, which nothing has."""
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) < 16:
        return int(value)
    return value if type(value) is int and 0 < value < 10**15 else 0


def line(value: object, most: int = MAX_NAME, wanted: str = "") -> str:
    """One line of text. ``wanted`` is the problem if there is none."""
    text = " ".join("".join(sign for sign in value if sign.isprintable() or sign.isspace()).split())[:most].strip() if isinstance(value, str) else ""  # fmt: skip
    if wanted and not text:
        raise Problem(wanted)
    return text


def words(value: object, most: int) -> str:
    return "".join(sign for sign in value if sign.isprintable() or sign == "\n").strip()[:most] if isinstance(value, str) else ""  # fmt: skip


def amount(value: object, least: int = 1) -> int:
    """An amount in the smallest unit. ``least`` is 1 for whatever has to be more than nothing."""
    if type(value) is not int or abs(value) > MAX_AMOUNT:
        raise Problem("Enter an amount.")
    if value < least:
        raise Problem("Enter an amount above zero.")
    return value


def whole(value: object, least: int, most: int) -> int:
    if type(value) is not int or not least <= value <= most:
        raise Problem(UNREADABLE)
    return value


def one_of(value: Any, known: Collection[str]) -> str:
    if not isinstance(value, str) or value not in known:
        raise Problem(UNREADABLE)
    return value


def day_of(value: object) -> date:
    try:
        day = date.fromisoformat(value if isinstance(value, str) and len(value) == 10 else "")
    except ValueError:
        raise Problem("Choose a day.") from None
    if not 1900 <= day.year <= 2200:
        raise Problem("Choose a day.")
    return day


def searchable(*texts: str) -> str:
    """For finding: without capitals and accents."""
    return plain(" ".join(" ".join(texts).split()))
