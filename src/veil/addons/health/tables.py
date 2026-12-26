# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finds out what a table of another program says about health.

Two kinds of tables are common. In one, each row names what it is about: "Weight, 70, kg". In the other, a column has the weight, the next
one the sleep. Whatever has no known name is left out.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from veil.addons.health.checked import MARKS, METRICS, PRESSURE, SLEEP, WATER, WEIGHT
from veil.core.sheets.reading import Table
from veil.core.sheets.values import day_order, decimal_sign, read_day, read_number

NOTE = "note"
# In the languages of Veil. The first group that fits counts.
_NAMES: tuple[tuple[str, str], ...] = (
    ("fat", "fat|gordura|grasa"), (PRESSURE, "blood pressure|pressao|presion|systolic|sistolica"), ("second", "diastolic|diastolica|lower number|numero menor|numero de baixo|numero inferior"),
    ("pulse", "pulse|heart rate|pulso|frequencia cardiaca|frecuencia cardiaca"), ("waist", "waist|cintura"), ("hip", "hip|hips|quadril|cadera|caderas"),
    ("chest", "chest|peito|torax|pecho"), ("height", "height|altura|estatura"), (WATER, "water|agua|hydration|hidratacao|hidratacion"),
    (WEIGHT, "weight|peso|body mass"), (SLEEP, "sleep|sono|sueno|asleep"), ("mood", "mood|humor|animo"), ("energy", "energy|energia"),
)  # fmt: skip
_HEADS = {
    "day": "day|date|dia|data|fecha", "time": "time|hour|hora|horario", "what": "what|type|metric|measure|tipo|o que|que|medida",
    "value": "value|amount|valor|quantidade|cantidad", "unit": "unit|unidade|unidad", NOTE: "note|notes|comment|comments|nota|notas|observacao|comentario",
}  # fmt: skip
_FACTORS = {
    "kg": {"kg": 1.0, "g": 0.001, "lb": 0.45359237, "lbs": 0.45359237, "st": 6.35029318},
    "cm": {"cm": 1.0, "m": 100.0, "mm": 0.1, "in": 2.54, "ft": 30.48},
    "ml": {"ml": 1.0, "cl": 10.0, "dl": 100.0, "l": 1000.0, "floz": 29.5735295625, "oz": 29.5735295625},
    "h": {"h": 1.0, "hr": 1.0, "hrs": 1.0, "hours": 1.0, "horas": 1.0, "min": 1 / 60, "minutes": 1 / 60, "minutos": 1 / 60},
    "%": {"%": 1.0},
}  # fmt: skip
_CLOCK = re.compile(r"(\d{1,2}):([0-5]\d)(?::[0-5]\d)?\s*([ap]\.?m\.?)?", re.IGNORECASE)
_LONG = re.compile(r"(\d{1,2})\s*:\s*([0-5]\d)")


@dataclass
class Bundle:
    """What a file has. Everything still has to be checked before it is written."""

    source: str = "table"
    values: list[tuple[str, str, str, float, float | None, str]] = field(default_factory=list)
    marks: list[tuple[str, str, float]] = field(default_factory=list)
    notes: dict[str, str] = field(default_factory=dict)
    trackers: list[object] = field(default_factory=list)
    habits: list[object] = field(default_factory=list)
    goals: list[object] = field(default_factory=list)
    whole: bool = True
    more: bool = False
    skipped: int = 0


def _plain(text: str) -> str:
    text = "".join(sign for sign in unicodedata.normalize("NFD", text.casefold()) if not unicodedata.combining(sign))  # fmt: skip
    return f" {' '.join(re.findall(r'[a-z0-9]+', text))} "


def _says(text: str, words: str) -> bool:
    plain = _plain(text)
    return any(f" {word} " in plain for word in words.split("|"))


def _named(text: str, own: Mapping[str, str]) -> str:
    """What a name stands for: a measure, a mark, an own tracker, or nothing."""
    if (tracker := own.get(text.strip().casefold())) is not None:
        return tracker
    return next((what for what, words in _NAMES if _says(text, words)), "")


def _unit_in(title: str) -> str:
    found = re.search(r"[(\[]([^)\]]+)[)\]]", title)
    return found[1] if found else ""


def _converted(what: str, value: float, unit: str) -> float | None:
    """The value in the unit in which it is kept. An unknown unit is better left out than guessed."""
    unit = unit.casefold().replace(" ", "").replace(".", "")
    metric = METRICS.get(what) or MARKS.get(what)
    if metric is None or not unit or metric.unit not in _FACTORS:
        return value
    factor = _FACTORS[metric.unit].get(unit)
    return None if factor is None else value * factor


def _clock(text: str) -> str:
    found = _CLOCK.search(text)
    if not found or int(found[1]) > 23:
        return ""
    hour, half = int(found[1]), (found[3] or "").lower()[:1]
    if half:
        hour = hour % 12 + (12 if half == "p" else 0)
    return f"{hour:02}:{found[2]}"


def read_tables(tables: Sequence[Table], own: Mapping[str, str]) -> Bundle:
    """``own`` names the own trackers. Tables without days or without anything known are left out."""
    bundle = Bundle()
    for table in tables:
        head_at = next((at for at, row in enumerate(table.rows[:30]) if _columns(row)), None)
        if head_at is None:
            continue
        head, rows = table.rows[head_at], table.rows[head_at + 1 :]
        columns = _columns(head)
        days = [row[columns["day"]] for row in rows if columns["day"] < len(row)]
        order = day_order(days)
        if "what" in columns and "value" in columns:
            _by_rows(bundle, rows, columns, order, own)
        else:
            _by_columns(bundle, head, rows, columns, order, own)
    return bundle


def _columns(row: Sequence[str]) -> dict[str, int]:
    """Where the usual columns are. Without a day, this is no table that says something about days."""
    found: dict[str, int] = {}
    for name, words in _HEADS.items():
        at = next(
            (at for at, cell in enumerate(row) if at not in found.values() and _says(cell, words)), None
        )
        if at is not None:
            found[name] = at
    return found if "day" in found and len(row) > 1 else {}


def _cell(row: Sequence[str], at: int | None) -> str:
    return row[at] if at is not None and at < len(row) else ""


def _by_rows(bundle: Bundle, rows: Sequence[Sequence[str]], columns: Mapping[str, int], order: str, own: Mapping[str, str]) -> None:  # fmt: skip
    sign = decimal_sign([_cell(row, columns["value"]) for row in rows[:5000]])
    for row in rows:
        day = read_day(_cell(row, columns["day"]), order)
        name, note = _cell(row, columns["what"]), _cell(row, columns.get(NOTE))
        if day is None:
            bundle.skipped += 1
        elif _says(name, _HEADS[NOTE]) and note:
            bundle.notes[day.isoformat()] = note
        else:
            clock = _clock(_cell(row, columns.get("time")) or _cell(row, columns["day"]))
            _take(bundle, _named(name, own), day.isoformat(), clock, _cell(row, columns["value"]), _cell(row, columns.get("unit")), sign, note)  # fmt: skip


def _by_columns(bundle: Bundle, head: Sequence[str], rows: Sequence[Sequence[str]], columns: Mapping[str, int], order: str, own: Mapping[str, str]) -> None:  # fmt: skip
    known = {
        at: name
        for at, title in enumerate(head)
        if at not in columns.values() and (name := _named(title, own))
    }
    lower = next((at for at, name in known.items() if name == "second"), None)
    signs = {at: decimal_sign([_cell(row, at) for row in rows[:5000]]) for at in known}
    for row in rows:
        day = read_day(_cell(row, columns["day"]), order)
        if day is None:
            bundle.skipped += 1
            continue
        clock, note = _clock(_cell(row, columns.get("time")) or _cell(row, columns["day"])), _cell(row, columns.get(NOTE))  # fmt: skip
        measured = False
        for at, what in known.items():
            text = _cell(row, at)
            if not text.strip() or what == "second":
                continue
            if what == PRESSURE and lower is not None:
                text = f"{text}/{_cell(row, lower)}"
            measured = _take(bundle, what, day.isoformat(), clock, text, _unit_in(head[at]), signs[at], note) or measured  # fmt: skip
        if note and not measured:
            bundle.notes[day.isoformat()] = note


def _take(bundle: Bundle, what: str, day: str, clock: str, text: str, unit: str, sign: str, note: str) -> bool:  # fmt: skip
    """Add one value. Return whether the note belongs to it."""
    second = None
    if what == PRESSURE:
        text, _, low = text.partition("/")
        lower = read_number(low, sign)
        second = float(lower) if lower is not None else None
    if what == SLEEP and (long := _LONG.fullmatch(text.strip())):
        value: float | None = int(long[1]) + int(long[2]) / 60
    else:
        found = read_number(text, sign)
        value = _converted(what, float(found), unit) if found is not None else None
    if not what or value is None or (what == PRESSURE and second is None):
        bundle.skipped += 1
        return False
    if what in METRICS:
        bundle.values.append((what, day, clock or "12:00", value, second, note))
        return True
    bundle.marks.append((what, day, value))
    return False
