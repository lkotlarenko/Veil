# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What was taken, late or not, and what was left out. Whatever is planned and has no entry is still open, or was missed."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from veil.addons.meds.cabinet import Cabinet, Medicine, wall
from veil.addons.meds.plans import Slot, amount_of
from veil.addons.meds.schema import MAX_DOSES, MAX_NEEDED, MAX_REASON
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.glances import one_line
from veil.core.i18n import N, t
from veil.core.times import read_time

TAKEN, LATE, SKIPPED = "taken", "late", "skipped"
DUE, OPEN, MISSED = "due", "open", "missed"
STATES = (TAKEN, LATE, SKIPPED)
DAY = timedelta(days=1)
_GONE = N("This dose is no longer planned.")


@dataclass(frozen=True)
class Dose:
    """Something planned, or something that happened, or both. ``slot`` is empty for a medicine that is taken when needed."""

    medicine: Medicine
    slot: str
    state: str
    amount: float
    id: int = 0
    at: float = 0.0
    note: str = ""

    @property
    def done(self) -> bool:
        return self.state in STATES

    def public(self) -> dict[str, Any]:
        moment = wall(datetime.fromtimestamp(self.at)) if self.id else ""
        return {
            "id": self.id, "medicine": self.medicine.id, "name": self.medicine.name, "dose": self.medicine.dose, "form": self.medicine.form,
            "colour": self.medicine.colour, "photo": self.medicine.photo, "slot": self.slot, "state": self.state, "amount": self.amount, "at": moment, "note": self.note,
        }  # fmt: skip


def midnight(day: date) -> datetime:
    return datetime.combine(day, time())


class Log:
    """All methods may be called by any thread. ``low`` hears that the supply of a medicine is running out."""

    def __init__(self, database: Database, cabinet: Cabinet, low: Callable[[Medicine], None] = lambda medicine: None) -> None:  # fmt: skip
        self._database = database
        self._cabinet = cabinet
        self._low = low

    # --- Reading ---

    def _rows(self, first: date, last: date, medicine: int = 0) -> list[sqlite3.Row]:
        only = "AND medicine = ?" if medicine else ""
        return self._database.read(
            f"SELECT * FROM meds_doses WHERE day BETWEEN ? AND ? {only} ORDER BY day, slot = '', slot, at, id",  # noqa: S608 - fixed text
            first.isoformat(), last.isoformat(), *([medicine] if medicine else []),
        )  # fmt: skip

    def between(self, first: date, last: date, medicines: Iterable[Medicine]) -> list[Dose]:
        """Everything that was planned or happened between two days, both included, in order."""
        now = self._cabinet.now()
        today, chosen = now.date(), list(medicines)
        rows: dict[int, list[sqlite3.Row]] = {medicine.id: [] for medicine in chosen}
        for row in self._rows(first, last, chosen[0].id if len(chosen) == 1 else 0):
            if row["medicine"] in rows:
                rows[row["medicine"]].append(row)
        found: list[tuple[str, Dose]] = []
        for medicine in chosen:
            known = set()
            for row in rows[medicine.id]:
                known.add(row["slot"])
                dose = Dose(
                    medicine, row["slot"], row["state"], row["amount"], row["id"], row["at"], row["note"]
                )
                found.append((dose.slot or wall(datetime.fromtimestamp(dose.at)), dose))
            for slot in medicine.expected(midnight(first), midnight(last) + DAY):
                if (at := wall(slot.at)) not in known:
                    state = MISSED if slot.at.date() < today else DUE if slot.at <= now else OPEN
                    found.append((at, Dose(medicine, at, state, slot.amount)))
        found.sort(key=lambda entry: (entry[0], entry[1].medicine.name.casefold(), entry[1].medicine.id, entry[1].id))  # fmt: skip
        return [dose for _, dose in found]

    def day(self, day: date) -> dict[str, Any]:
        """The checklist of one day, and what can be taken at any time."""
        medicines = self._cabinet.all()
        doses = self.between(day, day, medicines)
        shown = [medicine for medicine in medicines if not medicine.archived and medicine.plan["kind"] == "needed"]  # fmt: skip
        return {
            "doses": [dose.public() for dose in doses],
            "needed": [{**medicine.public(), **self._last(medicine, doses)} for medicine in shown],
        }

    def _last(self, medicine: Medicine, doses: list[Dose]) -> dict[str, Any]:
        """When a medicine was taken last, and when the pause that somebody noted is over."""
        rows = self._database.read("SELECT at FROM meds_doses WHERE medicine = ? AND state != ? ORDER BY at DESC LIMIT 1", medicine.id, SKIPPED)  # fmt: skip
        last, gap = rows[0]["at"] if rows else 0.0, medicine.plan.get("gap", 0)
        return {
            "last": wall(datetime.fromtimestamp(last)) if last else "",
            "again": wall(datetime.fromtimestamp(last + gap * 3600)) if last and gap else "",
            "count": sum(dose.medicine.id == medicine.id and dose.state != SKIPPED for dose in doses),
        }

    def open_at(self, slot: datetime) -> list[Dose]:
        """What is planned for a moment and has no entry yet. Only medicines whose owner wants to be reminded."""
        doses = self.between(slot.date(), slot.date(), self._cabinet.active())
        return [dose for dose in doses if dose.slot == wall(slot) and not dose.done and dose.medicine.remind]

    def next_reminder(self, after: datetime) -> datetime | None:
        found = [slot.at for medicine in self._cabinet.active() if medicine.remind and (slot := medicine.next(after))]  # fmt: skip
        return min(found, default=None)

    # --- Writing ---

    def write(self, data: dict[str, Any]) -> Dose:
        """Note what happened to a planned dose, or to one that was needed. A second entry for a planned one replaces the first.

        ``day`` and ``time`` tell when it was taken. Without them, a planned dose was taken at its time, or now if that is still to come.
        """
        state, slot = data.get("state"), data.get("slot") or ""
        if state not in STATES or type(data.get("medicine")) is not int or not isinstance(slot, str):
            raise Problem("Veil could not read this request.")
        note = one_line(str(data.get("note") or ""))
        if len(note) > MAX_REASON:
            raise Problem(t("The note can have up to {most} characters.", most=MAX_REASON))
        with self._database.transaction():
            medicine, now = self._cabinet.get(data["medicine"]), self._cabinet.now()
            moment = _moment(data, now)
            if slot:
                planned = self._planned(medicine, slot)
                at = moment or min(now, planned.at)
                amount = planned.amount
                day = planned.at.date()
                if day > now.date():
                    raise Problem("This dose is still to come.")
                self._forget(medicine, slot)
                medicine = self._cabinet.get(medicine.id)
            else:
                at = moment or now
                amount, day = amount_of(data.get("amount", medicine.plan.get("amount", 1))), at.date()
                rows = self._database.read("SELECT COUNT(*) AS n FROM meds_doses WHERE medicine = ? AND day = ? AND slot = ''", medicine.id, day.isoformat())  # fmt: skip
                if rows[0]["n"] >= MAX_NEEDED:
                    raise Problem("There are too many entries on this day.")
            if self._database.read("SELECT COUNT(*) AS n FROM meds_doses")[0]["n"] >= MAX_DOSES:
                raise Problem("There is no more room for entries. Delete medicines that you no longer need.", status=507)  # fmt: skip
            used = self._cabinet.use(medicine, amount) if state != SKIPPED else 0.0
            row = self._database.read(
                "INSERT INTO meds_doses (medicine, day, slot, state, at, amount, used, note) VALUES (?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
                medicine.id, day.isoformat(), slot, state, at.timestamp(), amount, used, note,
            )[0]  # fmt: skip
        if used and medicine.stock is not None and medicine.stock - used <= medicine.low < medicine.stock:
            self._low(self._cabinet.get(medicine.id))
        return Dose(medicine, slot, state, amount, row["id"], at.timestamp(), note)

    def _planned(self, medicine: Medicine, slot: str) -> Slot:
        """A planned time that a browser named. It has to be one, or it was one when somebody made an entry for it."""
        try:
            at = datetime.fromisoformat(slot)
        except ValueError:
            raise Problem(_GONE, status=404) from None
        if at.tzinfo is None and wall(at) == slot:
            for found in medicine.expected(at, at + timedelta(minutes=1)):
                return found
            rows = self._database.read("SELECT amount FROM meds_doses WHERE medicine = ? AND slot = ?", medicine.id, slot)  # fmt: skip
            if rows:
                return Slot(at, rows[0]["amount"])
        raise Problem(_GONE, status=404)

    def _forget(self, medicine: Medicine, slot: str) -> None:
        for row in self._database.read("SELECT id FROM meds_doses WHERE medicine = ? AND slot = ?", medicine.id, slot):  # fmt: skip
            self.undo(row["id"])

    def undo(self, dose_id: int) -> int:
        """Remove an entry, and put what was used back into the supply. Return the medicine."""
        with self._database.transaction():
            rows = self._database.read(
                "DELETE FROM meds_doses WHERE id = ? RETURNING medicine, used", dose_id
            )
            if not rows:
                raise Problem("This entry is no longer available.", status=404, code="gone")
            medicine = self._cabinet.get(rows[0]["medicine"])
            self._cabinet.use(medicine, -rows[0]["used"])
        return medicine.id


def _moment(data: dict[str, Any], now: datetime) -> datetime | None:
    """When something was taken, if somebody told."""
    day, clock = data.get("day"), data.get("time")
    if not day and not clock:
        return None
    at = read_time(clock) if isinstance(clock, str) else None
    try:
        when = datetime.combine(date.fromisoformat(str(day or now.date().isoformat())), time(*at)) if at else None  # fmt: skip
    except ValueError:
        when = None
    if when is None:
        raise Problem("Choose a time such as 8:00.")
    if when > now:
        raise Problem("Choose a time that is not in the future.")
    if when < now - timedelta(days=366 * 5):
        raise Problem("Choose a later day.")
    return when
