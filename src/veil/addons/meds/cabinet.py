# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The medicines and their schedules, now and before."""

from __future__ import annotations

import json
import sqlite3
import time
from collections import defaultdict
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from veil.addons.meds.plans import Slot, check_plan, next_slot, slots
from veil.addons.meds.schema import (
    COLOURS,
    FORMS,
    MAX_MEDICINES,
    MAX_NAME,
    MAX_NOTE,
    MAX_PLANS,
    MAX_REFILLS,
    MAX_STOCK,
    MAX_UNIT,
    UNITS,
)
from veil.core.amounts import is_number
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.glances import one_line
from veil.core.i18n import N, t

_WRONG = N("Veil could not read this request.")
_OPEN = ""  # A schedule that has not ended.


@dataclass(frozen=True)
class Period:
    """A schedule, and the time for which it was right."""

    since: datetime
    until: datetime | None
    plan: dict[str, Any]


@dataclass(frozen=True)
class Medicine:
    id: int
    name: str
    strength: float | None
    unit: str
    form: str
    colour: str
    note: str
    photo: str
    stock: float | None
    low: float
    remind: bool
    archived: bool
    created: float
    version: int
    periods: tuple[Period, ...] = ()

    @property
    def dose(self) -> str:
        """What one piece holds, such as 400 mg."""
        return (
            ""
            if self.strength is None
            else f"{number(self.strength)} {t(UNITS.get(self.unit, self.unit))}".strip()
        )

    @property
    def title(self) -> str:
        return f"{self.name} {self.dose}".strip()

    @property
    def plan(self) -> dict[str, Any]:
        """The present schedule. That of an archived medicine is the last one."""
        return (
            self.periods[-1].plan if self.periods else {"kind": "needed", "amount": 1.0, "gap": 0, "most": 0}
        )

    def expected(self, start: datetime, end: datetime) -> Iterator[Slot]:
        """What was or is planned from ``start`` until before ``end``."""
        for period in self.periods:
            if period.until is None or period.until > start:
                yield from slots(
                    period.plan, max(start, period.since), min(end, period.until) if period.until else end
                )

    def next(self, after: datetime) -> Slot | None:
        if self.archived or not self.periods or self.periods[-1].until is not None:
            return None
        return next_slot(self.plan, max(after, self.periods[-1].since - timedelta(minutes=1)))

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id, "name": self.name, "strength": self.strength, "unit": self.unit, "form": self.form, "colour": self.colour,
            "note": self.note, "photo": self.photo, "stock": self.stock, "low": self.low, "remind": self.remind,
            "archived": self.archived, "version": self.version, "plan": self.plan, "dose": self.dose,
        }  # fmt: skip


def number(value: float) -> str:
    """Without zeros that say nothing."""
    return f"{value:.4f}".rstrip("0").rstrip(".")


def wall(at: datetime) -> str:
    return at.isoformat(timespec="minutes")


class Cabinet:
    """All methods may be called by any thread. ``clock`` counts seconds since 1970."""

    def __init__(self, database: Database, clock: Callable[[], float] = time.time) -> None:
        self._database = database
        self._clock = clock

    def now(self) -> datetime:
        return datetime.fromtimestamp(self._clock()).replace(second=0, microsecond=0)

    # --- Reading ---

    def all(self) -> list[Medicine]:
        """Those in use first, each in the order of their names."""
        periods: dict[int, list[Period]] = defaultdict(list)
        for row in self._database.read(
            "SELECT medicine, since, until, plan FROM meds_plans ORDER BY since, id"
        ):
            periods[row["medicine"]].append(_period(row))
        rows = self._database.read("SELECT * FROM meds_medicines ORDER BY archived, name COLLATE NOCASE, id")
        return [_medicine(row, periods[row["id"]]) for row in rows]

    def active(self) -> list[Medicine]:
        return [medicine for medicine in self.all() if not medicine.archived]

    def get(self, medicine_id: int) -> Medicine:
        rows = self._database.read("SELECT * FROM meds_medicines WHERE id = ?", medicine_id)
        if not rows:
            raise Problem("This medicine is no longer available.", status=404, code="gone")
        plans = self._database.read(
            "SELECT since, until, plan FROM meds_plans WHERE medicine = ? ORDER BY since, id", medicine_id
        )
        return _medicine(rows[0], [_period(row) for row in plans])

    # --- Changing ---

    def save(self, data: dict[str, Any]) -> Medicine:
        """Add a medicine, or change one completely. A new schedule counts from now on."""
        medicine_id, values, plan = data.get("id"), _checked(data), check_plan(data.get("plan"))
        with self._database.transaction():
            if medicine_id is None:
                if self._database.read("SELECT COUNT(*) AS n FROM meds_medicines")[0]["n"] >= MAX_MEDICINES:
                    raise Problem(t("Meds holds up to {most} medicines. Delete old ones first.", most=MAX_MEDICINES), status=507)  # fmt: skip
                rows = self._database.read(
                    "INSERT INTO meds_medicines (name, strength, unit, form, colour, note, photo, stock, low, remind, archived, created, version)"
                    " VALUES (?, ?, ?, ?, ?, ?, '', ?, ?, ?, 0, ?, 1) RETURNING id",
                    *values, self._clock(),
                )  # fmt: skip
                medicine_id = rows[0]["id"]
                self._begin(medicine_id, plan)
            else:
                old = self._newest(medicine_id, data.get("version"))
                self._database.write(
                    "UPDATE meds_medicines SET name = ?, strength = ?, unit = ?, form = ?, colour = ?, note = ?, stock = ?, low = ?,"
                    " remind = ?, version = version + 1 WHERE id = ?",
                    *values, old.id,
                )  # fmt: skip
                if plan != old.plan and not old.archived:
                    self._end(old)
                    self._begin(old.id, plan)
        return self.get(medicine_id)

    def _newest(self, medicine_id: object, version: object) -> Medicine:
        if type(medicine_id) is not int:
            raise Problem(_WRONG)
        medicine = self.get(medicine_id)
        if medicine.version != version:
            raise Problem("This medicine was changed on another device.", status=409, code="changed")
        return medicine

    def _begin(self, medicine_id: int, plan: dict[str, Any]) -> None:
        self._database.write(
            "INSERT INTO meds_plans (medicine, since, until, plan) VALUES (?, ?, ?, ?)",
            medicine_id, wall(self.now()), _OPEN, json.dumps(plan),
        )  # fmt: skip
        self._database.write(
            "DELETE FROM meds_plans WHERE medicine = ? AND id NOT IN (SELECT id FROM meds_plans WHERE medicine = ? ORDER BY since DESC, id DESC LIMIT ?)",
            medicine_id, medicine_id, MAX_PLANS,
        )  # fmt: skip

    def _end(self, medicine: Medicine) -> None:
        """The present schedule ends. If nothing was planned since it began, nobody needs to remember it."""
        now, period = self.now(), medicine.periods[-1] if medicine.periods else None
        if period is None or period.until is not None:
            return
        if any(True for _ in slots(period.plan, period.since, now)):
            self._database.write("UPDATE meds_plans SET until = ? WHERE medicine = ? AND until = ''", wall(now), medicine.id)  # fmt: skip
        else:
            self._database.write("DELETE FROM meds_plans WHERE medicine = ? AND until = ''", medicine.id)

    def archive(self, medicine_id: int, archived: bool) -> None:
        """Put a medicine away, or take it out again. While it is away, nothing is planned and nothing is missed."""
        with self._database.transaction():
            medicine = self.get(medicine_id)
            if medicine.archived == archived:
                return
            plan = medicine.plan
            if archived:
                self._end(medicine)
                if (
                    self.get(medicine_id).plan != plan
                ):  # The schedule stays known for the day on which it is needed again.
                    now = wall(self.now())
                    self._database.write("INSERT INTO meds_plans (medicine, since, until, plan) VALUES (?, ?, ?, ?)", medicine_id, now, now, json.dumps(plan))  # fmt: skip
            else:
                self._begin(medicine_id, plan)
            self._database.write("UPDATE meds_medicines SET archived = ?, version = version + 1 WHERE id = ?", archived, medicine_id)  # fmt: skip

    def remove(self, medicine_id: int) -> str:
        """Delete a medicine with everything about it. Return its photo."""
        photo = self.get(medicine_id).photo
        self._database.write("DELETE FROM meds_medicines WHERE id = ?", medicine_id)
        return photo

    def set_photo(self, medicine_id: int, photo: str) -> str:
        """Return the photo that was there before."""
        with self._database.transaction():
            before = self.get(medicine_id).photo
            self._database.write("UPDATE meds_medicines SET photo = ?, version = version + 1 WHERE id = ?", photo, medicine_id)  # fmt: skip
        return before

    def photos(self) -> set[str]:
        return {
            row["photo"] for row in self._database.read("SELECT photo FROM meds_medicines WHERE photo != ''")
        }

    # --- The supply ---

    def refill(self, medicine_id: int, count: object) -> Medicine:
        """Add new pieces to the supply. Without one so far, counting starts now."""
        more = _count(count, t("Enter how many you got."))
        with self._database.transaction():
            medicine = self.get(medicine_id)
            stock = min(MAX_STOCK, max(0.0, medicine.stock or 0.0) + more)
            self._database.write("UPDATE meds_medicines SET stock = ?, version = version + 1 WHERE id = ?", stock, medicine_id)  # fmt: skip
            self._database.write("INSERT INTO meds_refills (medicine, at, count, stock) VALUES (?, ?, ?, ?)", medicine_id, self.now().timestamp(), more, stock)  # fmt: skip
            self._database.write(
                "DELETE FROM meds_refills WHERE medicine = ? AND id NOT IN (SELECT id FROM meds_refills WHERE medicine = ? ORDER BY id DESC LIMIT ?)",
                medicine_id, medicine_id, MAX_REFILLS,
            )  # fmt: skip
        return replace(medicine, stock=stock, version=medicine.version + 1)

    def refills(self, medicine_id: int) -> list[dict[str, Any]]:
        """When somebody got more, the newest first."""
        return [
            {"id": row["id"], "at": wall(datetime.fromtimestamp(row["at"])), "count": row["count"], "stock": row["stock"]}
            for row in self._database.read("SELECT * FROM meds_refills WHERE medicine = ? ORDER BY id DESC", medicine_id)
        ]  # fmt: skip

    def last_refills(self) -> dict[int, float]:
        """How many somebody got the last time, for each medicine."""
        return {
            row["medicine"]: row["count"]
            for row in self._database.read(
                "SELECT medicine, count, MAX(id) FROM meds_refills GROUP BY medicine"
            )
        }

    def undo_refill(self, refill_id: int) -> Medicine:
        """Take a refill back that was typed wrongly."""
        with self._database.transaction():
            rows = self._database.read("DELETE FROM meds_refills WHERE id = ? RETURNING medicine, count", refill_id)  # fmt: skip
            if not rows:
                raise Problem("This entry is no longer available.", status=404, code="gone")
            medicine = self.get(rows[0]["medicine"])
            if medicine.stock is not None:
                self._database.write("UPDATE meds_medicines SET stock = ROUND(MAX(0, stock - ?), 2), version = version + 1 WHERE id = ?", rows[0]["count"], medicine.id)  # fmt: skip
        return self.get(medicine.id)

    def use(self, medicine: Medicine, amount: float) -> float:
        """Take pieces out of the supply, or put them back if ``amount`` is negative. Return how many really changed."""
        if medicine.stock is None:
            return 0.0
        used = min(medicine.stock, amount)
        # Not a change that somebody typed, so an open form on another device can still be saved.
        self._database.write("UPDATE meds_medicines SET stock = ROUND(stock - ?, 2) WHERE id = ?", used, medicine.id)  # fmt: skip
        return used


def _count(value: object, problem: str, digits: int = 2) -> float:
    if not is_number(value):
        raise Problem(problem)
    if not 0 <= value <= MAX_STOCK:
        raise Problem(t("Use a number between 0 and {most}.", most=format(MAX_STOCK, ",.0f")))
    return round(float(value), digits)


def _checked(data: dict[str, Any]) -> tuple[Any, ...]:
    """What the form sends, in the order of the columns."""
    texts = {name: data.get(name, "") for name in ("name", "unit", "form", "colour", "note")}
    if not all(isinstance(text, str) for text in texts.values()):
        raise Problem(_WRONG)
    name, unit = one_line(texts["name"]), one_line(texts["unit"])
    if not name:
        raise Problem("Enter the name of the medicine.")
    if len(name) > MAX_NAME or len(unit) > MAX_UNIT or len(texts["note"]) > MAX_NOTE:
        raise Problem("One of the texts is too long.")
    if texts["form"] not in FORMS or texts["colour"] not in COLOURS:
        raise Problem(_WRONG)
    strength = data.get("strength")
    if strength is not None:
        strength = _count(strength, t("Enter the dose as a number."), 4)  # Such as 0.125 mg.
    stock = data.get("stock")
    if stock is not None:
        stock = _count(stock, t("Enter the supply as a number."))
    note = "\n".join(one_line(line) for line in texts["note"].splitlines()).strip()
    return (
        name, strength or None, unit if strength else "", texts["form"], texts["colour"], note, stock,
        _count(data.get("low", 0), t("Enter as a number when you want to be reminded.")), data.get("remind") is not False,
    )  # fmt: skip


def _period(row: sqlite3.Row) -> Period:
    until = datetime.fromisoformat(row["until"]) if row["until"] else None
    return Period(datetime.fromisoformat(row["since"]), until, json.loads(row["plan"]))


def _medicine(row: sqlite3.Row, periods: Sequence[Period]) -> Medicine:
    return Medicine(**{**dict(row), "remind": bool(row["remind"]), "archived": bool(row["archived"]), "periods": tuple(periods)})  # fmt: skip
