# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Everything in Meds as a table or as JSON, for a doctor, another program or the own records."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Any

from veil.addons.meds.cabinet import Medicine, number, wall
from veil.addons.meds.log import Dose
from veil.core.i18n import N

HEADS = (
    N("Day"),
    N("Planned"),
    N("Medicine"),
    N("Dose"),
    N("Amount"),
    N("What happened"),
    N("Taken at"),
    N("Note"),
)
WORDS = {"taken": N("Taken"), "late": N("Taken late"), "skipped": N("Left out"), "missed": N("Missed"), "due": N("Still open"), "open": N("Still open")}  # fmt: skip
_FORMULA = ("=", "+", "-", "@", "\t", "\r")


def _cell(text: str) -> str:
    """Programs for tables would run a text that looks like a formula."""
    return f"'{text}" if text.startswith(_FORMULA) else text


def as_table(doses: Iterable[Dose]) -> str:
    """Comma separated values. The mark in front tells programs for tables that this is Unicode."""
    file = io.StringIO()
    writer = csv.writer(file, lineterminator="\r\n")
    writer.writerow(HEADS)
    for dose in doses:
        at = wall(datetime.fromtimestamp(dose.at)) if dose.id else ""
        day, _, planned = dose.slot.partition("T")
        happened = at.replace("T", " ") if dose.state in {"taken", "late"} else ""
        writer.writerow(
            [day or at[:10], planned, _cell(dose.medicine.name), _cell(dose.medicine.dose), number(dose.amount), WORDS[dose.state],
             happened, _cell(dose.note)]
        )  # fmt: skip
    return "\ufeff" + file.getvalue()


def as_json(medicines: Sequence[Medicine], doses: Iterable[Dose], made: datetime) -> str:
    """Complete, apart from photos. All times are those of the clock on the wall."""
    listed: list[dict[str, Any]] = [
        {
            "id": medicine.id, "name": medicine.name, "strength": medicine.strength, "unit": medicine.unit, "form": medicine.form,
            "colour": medicine.colour, "instructions": medicine.note, "supply": medicine.stock, "remind_at_supply": medicine.low,
            "archived": medicine.archived,
            "schedules": [
                {"since": wall(period.since), "until": wall(period.until) if period.until else None, "schedule": period.plan}
                for period in medicine.periods
            ],
        }
        for medicine in medicines
    ]  # fmt: skip
    entries = [
        {
            "medicine": dose.medicine.id, "planned": dose.slot or None, "state": dose.state, "amount": dose.amount,
            "at": wall(datetime.fromtimestamp(dose.at)) if dose.id else None, "note": dose.note,
        }
        for dose in doses
    ]  # fmt: skip
    return json.dumps({"format": "veil-meds", "version": 1, "made": wall(made), "medicines": listed, "doses": entries}, ensure_ascii=False, indent=2)  # fmt: skip
