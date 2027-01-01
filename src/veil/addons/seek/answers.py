# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Answers that need no website: sums, units and colours. All of it is worked out on this computer."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any

from veil.core.agent.calc import calculate

# How much of the first unit of its group one of them is.
_UNITS: dict[str, dict[str, Decimal]] = {
    group: {name: Decimal(size) for names, size in units.items() for name in names.split()}
    for group, units in {
        "length": {"m meter meters metre metres metro metros": "1", "mm": "0.001", "cm": "0.01", "km quilómetros quilômetros kilómetros kilometers kilometres": "1000",
                   "in inch inches pulgadas polegadas": "0.0254", "ft foot feet pies pés": "0.3048", "yd yard yards": "0.9144", "mi mile miles millas milhas": "1609.344", "nmi": "1852"},
        "mass": {"kg kilo kilos": "1", "g gram grams gramos gramas": "0.001", "mg": "0.000001", "t": "1000", "oz ounce ounces onzas onças": "0.028349523125",
                 "lb lbs pound pounds libras": "0.45359237", "st stone": "6.35029318"},
        "volume": {"l liter liters litre litres litros": "1", "ml": "0.001", "cl": "0.01", "gal gallon gallons": "3.785411784", "qt": "0.946352946", "pt": "0.473176473", "cup cups": "0.2365882365", "floz": "0.0295735295625"},
        "data": {"b byte bytes": "1", "kb": "1000", "mb": "1000000", "gb": "1000000000", "tb": "1000000000000", "kib": "1024", "mib": "1048576", "gib": "1073741824", "tib": "1099511627776"},
        "speed": {"km/h kmh kph": "1", "m/s": "3.6", "mph": "1.609344", "kn knots": "1.852"},
        "time": {"s sec second seconds segundos": "1", "min minute minutes minutos": "60", "h hour hours horas": "3600", "day days días dias": "86400", "week weeks semanas": "604800"},
        "area": {"m2 m²": "1", "km2 km²": "1000000", "ha": "10000", "acre acres": "4046.8564224", "ft2 ft²": "0.09290304"},
    }.items()
}  # fmt: skip
_HEAT = {"c": "c", "°c": "c", "celsius": "c", "f": "f", "°f": "f", "fahrenheit": "f", "k": "k", "kelvin": "k"}
_CHANGE = re.compile(r"(-?\d{1,15}(?:[.,]\d{1,10})?)\s*([^\d\s]{1,14}[23²]?)\s+(?:in|to|en|a|em|para|=)\s+([^\d\s]{1,14}[23²]?)", re.IGNORECASE)  # fmt: skip
_SUM = re.compile(r"[\d\s.,+\-*/×÷−^()%]*[+\-*/×÷−^%][\d\s.,+\-*/×÷−^()%]*")
_FUNCTION = re.compile(r"(?:sqrt|sin|cos|tan|ln|log|round)\s*\([^a-z]{1,60}\)", re.IGNORECASE)
_COLOUR = re.compile(r"#[0-9a-f]{6}|#[0-9a-f]{3}|rgb\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}\s*\)", re.IGNORECASE)  # fmt: skip
_A_DATE = re.compile(
    r"\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}|[\d\s().+-]*\d[\s-]\d{3,}[\d\s-]*"
)  # Or a phone number.


def _plain(value: Decimal) -> str:
    """At most eight digits that count, without an exponent."""
    if not value:
        return "0"
    rounded = value.quantize(Decimal(1).scaleb(max(-10, value.adjusted() - 7))) if value.adjusted() < 15 else value  # fmt: skip
    text = f"{rounded:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _changed(text: str) -> dict[str, Any] | None:
    found = _CHANGE.fullmatch(text)
    if not found:
        return None
    amount, first, second = Decimal(found[1].replace(",", ".")), found[2].lower(), found[3].lower()
    if first in _HEAT and second in _HEAT:
        one, two = _HEAT[first], _HEAT[second]
        kelvin = {"c": amount + Decimal("273.15"), "f": (amount + Decimal("459.67")) * 5 / 9, "k": amount}[
            one
        ]
        value = {"c": kelvin - Decimal("273.15"), "f": kelvin * 9 / 5 - Decimal("459.67"), "k": kelvin}[two]
        value = value.quantize(Decimal("0.01"))
    else:
        group = next((units for units in _UNITS.values() if first in units and second in units), None)
        if group is None:
            return None
        value = amount * group[first] / group[second]
    return {"kind": "units", "asked": f"{found[1]} {found[2]}", "value": f"{_plain(value)} {found[3]}"}


def _colour(text: str) -> dict[str, Any] | None:
    if not _COLOUR.fullmatch(text):
        return None
    if text.startswith("#"):
        digits = text[1:] if len(text) == 7 else "".join(sign * 2 for sign in text[1:])
        parts = [int(digits[at : at + 2], 16) for at in (0, 2, 4)]
    else:
        parts = [int(part) for part in re.findall(r"\d+", text)]
        if max(parts) > 255:
            return None
    hexed = "#" + "".join(f"{part:02x}" for part in parts)
    return {"kind": "colour", "asked": text, "value": hexed, "also": f"rgb({parts[0]}, {parts[1]}, {parts[2]})"}  # fmt: skip


def instant(words: str) -> dict[str, Any] | None:
    """Return what Veil can say by itself, if the words are a sum, a change of units or a colour."""
    text = words.strip().rstrip("=?").strip()
    try:
        if found := _colour(text) or _changed(text):
            return found
        if len(text) > 120 or _A_DATE.fullmatch(text) or not (_SUM.fullmatch(text) or _FUNCTION.fullmatch(text)):  # fmt: skip
            return None
        # A comma is only clear if it stands for the decimals.
        value = calculate(re.sub(r"(?<=\d),(?=\d{1,2}(?!\d))", ".", text))
    except (ValueError, InvalidOperation):
        return None
    return {"kind": "sum", "asked": text, "value": value}
