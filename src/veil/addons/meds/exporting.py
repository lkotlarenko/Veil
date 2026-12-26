# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Everything in Meds as a table or as JSON, for a doctor, another program or the own records."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from veil.addons.meds.cabinet import Medicine, number, wall
from veil.addons.meds.log import Dose
from veil.core.i18n import N, t
from veil.core.sheets.cells import Cell, as_csv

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


def as_table(doses: Iterable[Dose]) -> str:
    """Comma separated values. No text in it can become a formula."""
    rows: list[Sequence[Cell]] = [[t(head) for head in HEADS]]
    for dose in doses:
        at = wall(datetime.fromtimestamp(dose.at)) if dose.id else ""
        day, _, planned = dose.slot.partition("T")
        happened = at.replace("T", " ") if dose.state in {"taken", "late"} else ""
        rows.append(
            [date.fromisoformat(day or at[:10]), planned, dose.medicine.name, dose.medicine.dose, Decimal(number(dose.amount)), t(WORDS[dose.state]),
             happened, dose.note]
        )  # fmt: skip
    return as_csv(rows)


def as_json(
    medicines: Sequence[Medicine],
    doses: Iterable[Dose],
    made: datetime,
    refills: Mapping[int, list[dict[str, Any]]],
) -> str:
    """Complete, apart from photos. All times are those of the clock on the wall."""
    listed: list[dict[str, Any]] = [
        {
            "id": medicine.id, "name": medicine.name, "strength": medicine.strength, "unit": medicine.unit, "form": medicine.form,
            "colour": medicine.colour, "instructions": medicine.note, "supply": medicine.stock, "remind_at_supply": medicine.low,
            "archived": medicine.archived,
            "refills": [{"at": one["at"], "count": one["count"]} for one in refills.get(medicine.id, [])],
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
