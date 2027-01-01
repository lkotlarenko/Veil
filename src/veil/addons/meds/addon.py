# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Meds: what to take when, and what was taken. It only repeats what somebody wrote down, and never gives advice."""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from veil.addons.meds.about import DOSE, REFILLS, SUPPLY
from veil.addons.meds.cabinet import Cabinet, Medicine, number, wall
from veil.addons.meds.exporting import as_json, as_table
from veil.addons.meds.given import SharedMedicines
from veil.addons.meds.log import DUE, LATE, MISSED, SKIPPED, STATES, TAKEN, Dose, Log
from veil.addons.meds.numbers import counted, first_day, insights, rate, summary
from veil.addons.meds.plans import Slot
from veil.addons.meds.tools import MedicineTools
from veil.core.calendar_feeds import DatedItem
from veil.core.contract import AddonContext
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.figures import Columns, Details, Figures, Number, Part, Point, Ranking
from veil.core.finding import Found, Query, best_first
from veil.core.glances import Glance
from veil.core.i18n import N, many, number_text, t
from veil.core.media.kept_pictures import ENDING, KeptPictures
from veil.core.media.pictures import picture_workers
from veil.core.notifications.notes import Action, Note, Reminder
from veil.core.routes import Call, FileReply, Reply, Route

NEXT = "next"  # The key of the one reminder that is planned. What it says has the key of its time.
TITLE = N("Time for your medicine")
GRACE = 3600.0  # Whoever answers a reminder later than this took the dose late.
STALE = 4 * 3600.0  # Veil was off at the time of a reminder. After this, it says what is still open today.
PAGE_DAYS = 14
FILTERED_DAYS = 366  # That one request looks through for what somebody wants to see.
AGAIN = "again"  # The key of a second reminder.
# How long after a reminder Veil asks again, by the name of the choice in the settings.
PAUSES = {"After 15 minutes": 900.0, "After 30 minutes": 1800.0, "After an hour": 3600.0}
PHOTO_EDGE = 1000
AHEAD = 366  # Days in which a supply is looked at.
MAX_EXPORT_DAYS = 366 * 5
FORM_ICONS = {
    "tablet": "tablets", "capsule": "pill", "liquid": "droplet", "drops": "droplet", "injection": "syringe",
    "inhaler": "spray-can", "cream": "heart-pulse", "patch": "bandage", "other": "pill",
}  # fmt: skip


class MedsAddon(SharedMedicines, MedicineTools):
    def __init__(self, context: AddonContext, clock: Callable[[], float] = time.time) -> None:
        super().__init__(context)
        self._clock = clock
        self.cabinet = Cabinet(context.database, clock)
        self.log = Log(context.database, self.cabinet, self._running_low)
        self._workers = picture_workers(1)
        self.photos = KeptPictures(context.storage / "photos", self._workers, PHOTO_EDGE, self.cabinet.photos)

    @classmethod
    def restored(cls, database: Database, storage: Path) -> None:
        for row in database.read("SELECT id, photo FROM meds_medicines WHERE photo != ''"):
            if not (storage / "photos" / f"{row['photo']}{ENDING}").is_file():
                database.write("UPDATE meds_medicines SET photo = '' WHERE id = ?", row["id"])

    def close(self) -> None:
        self._workers.close()

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "day", self._day),
            Route("GET", "medicines", lambda call: {"medicines": self._listed(), "today": self._today()}),
            Route("GET", "refills/{id}", lambda call: {"refills": self.cabinet.refills(self.cabinet.get(_id(call.params)).id)}),
            Route("GET", "medicine/{id}", lambda call: {"medicine": self.cabinet.get(_id(call.params)).public(), "today": self._today()}),
            Route("GET", "history", self._history),
            Route("GET", "numbers", self._numbers),
            Route("GET", "sheet", self._sheet),
            Route("GET", "export", self._export),
            Route("GET", "photo/{name}", self._photo),
            Route("POST", "save", self._changing(self._save)),
            Route("POST", "archive", self._changing(self._archive)),
            Route("POST", "delete", self._changing(self._delete)),
            Route("POST", "refill", self._changing(self._refill)),
            Route("POST", "refill/undo", self._changing(self._undo_refill)),
            Route("POST", "photo", self._changing(self._set_photo)),
            Route("POST", "write", self._changing(self._write)),
            Route("POST", "undo", self._changing(self._undo)),
        )  # fmt: skip

    def _changed(self) -> None:
        self.plan_reminders(self._clock())
        self.context.tell_pages()

    def _changing(self, handler: Callable[[Call], Reply]) -> Callable[[Call], Reply]:
        """After a change, the pages on other devices show the new state, and the next reminder is the right one."""

        def handle(call: Call) -> Reply:
            reply = handler(call)
            self._changed()
            return reply

        return handle

    def _today(self) -> str:
        return self.cabinet.now().date().isoformat()

    # --- Reading ---

    def _listed(self) -> list[dict[str, Any]]:
        now, last = self.cabinet.now(), self.cabinet.last_refills()
        found = []
        for medicine in self.cabinet.all():
            slot = medicine.next(now)
            found.append(medicine.public() | {"empty": self._empty(medicine), "next": wall(slot.at) if slot else "", "last_refill": last.get(medicine.id, 0)})  # fmt: skip
        return found

    def _day(self, call: Call) -> Reply:
        now, active, last = self.cabinet.now(), self.cabinet.active(), self.cabinet.last_refills()
        day = _day(call.text("day", 10), now.date())
        reply = {**self.log.day(day), "day": day.isoformat(), "today": self._today(), "now": wall(now), "any": bool(active)}  # fmt: skip
        # Whoever takes something every ten days wants to know when it is the next time.
        coming = [(slot.at, medicine) for medicine in active if (slot := medicine.next(now))]
        if coming:
            at = min(at for at, _ in coming)
            reply["next"] = {
                "at": wall(at),
                "names": [medicine.title for when, medicine in coming if when == at],
            }
        reply["low"] = [medicine.public() | {"last_refill": last.get(medicine.id, 0)} for medicine in active if medicine.stock is not None and medicine.stock <= medicine.low]  # fmt: skip
        return reply

    def _chosen(self, call: Call) -> list[Medicine]:
        medicine = _id(call.data, "medicine")
        return [self.cabinet.get(medicine)] if medicine else self.cabinet.all()

    def _history(self, call: Call) -> Reply:
        """The days before and with ``before``, the newest first. Days on which nothing was planned are left out."""
        today = self.cabinet.now().date()
        last, medicines = min(_day(call.text("before", 10), today), today), self._chosen(call)
        wanted = {TAKEN: {TAKEN, LATE}, LATE: {LATE}, SKIPPED: {SKIPPED}, MISSED: {MISSED}}.get(call.text("state", 10))  # fmt: skip
        begins = min((date.fromtimestamp(medicine.created) for medicine in medicines), default=today)
        rows = self.context.database.read("SELECT MIN(day) AS day FROM meds_doses")
        begins = min(begins, date.fromisoformat(rows[0]["day"])) if rows[0]["day"] else begins
        first = last - timedelta(days=(FILTERED_DAYS if wanted else PAGE_DAYS) - 1)
        days: dict[str, list[dict[str, Any]]] = {}
        for dose in self.log.between(first, last, medicines):
            if wanted and dose.state not in wanted:
                continue
            day = dose.slot[:10] or wall(datetime.fromtimestamp(dose.at))[:10]
            days.setdefault(day, []).append(dose.public())
        shown = sorted(days, reverse=True)
        before = (first - timedelta(days=1)).isoformat() if first > begins else ""
        if len(shown) > PAGE_DAYS:
            shown = shown[:PAGE_DAYS]
            before = (date.fromisoformat(shown[-1]) - timedelta(days=1)).isoformat()
        return {"days": [{"day": day, "doses": days[day]} for day in shown], "before": before}

    def _numbers(self, call: Call) -> Reply:
        today = self.cabinet.now().date()
        doses = self.log.between(first_day(today), today, self._chosen(call))
        return {**summary(doses, today), **insights(doses, today), "today": today.isoformat()}

    def insight(self, first: date, last: date) -> Details:
        """The names of medicines stay out of the statistics."""
        today = self.cabinet.now().date()
        counts = Counter(
            dose.state for dose in self.log.between(first, min(last, today), self.cabinet.all()) if dose.slot
        )
        rows = [
            (t("Taken on time"), counts[TAKEN]),
            (t("Taken late"), counts[LATE]),
            (t("Skipped on purpose"), counts[SKIPPED]),
            (t("Missed"), counts[MISSED]),
        ]
        whole = sum(count for _name, count in rows)
        streak = summary(self.log.between(first_day(today), today, self.cabinet.all()), today)["streak"]
        return Details(
            (Number(t("Days in a row without a missed dose"), number_text(streak)),),
            (Ranking(t("Planned doses"), [Part(name, count / whole, number_text(count)) for name, count in rows if count]),), {"taken": rate(counts)},
        )  # fmt: skip

    def figures(self) -> Figures | None:
        """The names of medicines stay out of the statistics."""
        today = self.cabinet.now().date()
        found = summary(self.log.between(first_day(today), today, self.cabinet.all()), today)
        if not any(month["rate"] is not None for month in found["months"]):
            return None
        rate = found["recent"]["rate"]
        return Figures(
            (
                Number(t("Taken in the last 30 days"), t("Nothing was planned") if rate is None else f"{rate} %"),
                Number(t("Days in a row without a missed dose"), str(found["streak"])),
            ),
            Columns(t("Taken doses of each month"), [Point(month["month"], month["rate"]) for month in found["months"]], "%", 100),
        )  # fmt: skip

    def _sheet(self, call: Call) -> Reply:
        """Everything for one printed page: what is taken now, and how the last weeks went."""
        today, days = self.cabinet.now().date(), max(1, min(call.number("days", 30), 366))
        medicines = self.cabinet.active()
        first, counts = (
            today - timedelta(days=days - 1),
            {medicine.id: Counter[str]() for medicine in medicines},
        )
        for dose in self.log.between(first, today, medicines):
            counts[dose.medicine.id][dose.state if dose.slot or dose.state == SKIPPED else "needed"] += 1
        return {
            "today": today.isoformat(), "first": first.isoformat(),
            "medicines": [{**medicine.public(), "counts": {**counted(counts[medicine.id]), "needed": counts[medicine.id]["needed"]}} for medicine in medicines],
        }  # fmt: skip

    def _export(self, call: Call) -> Reply:
        now = self.cabinet.now()
        first, last = _day(call.text("first", 10), now.date()), _day(call.text("last", 10), now.date())
        if not 0 <= (last - first).days <= MAX_EXPORT_DAYS or last > now.date():
            raise Problem("Choose up to five years, and no days that are still to come.")
        medicines = self._chosen(call)
        doses = self.log.between(first, last, medicines)
        if call.text("form", 10) == "json":
            refills = {medicine.id: self.cabinet.refills(medicine.id) for medicine in medicines}
            return {
                "name": t("Medicines until {last}.json", last=last),
                "text": as_json(medicines, doses, now, refills),
            }
        return {"name": t("Medicines until {last}.csv", last=last), "text": as_table(doses)}

    def _photo(self, call: Call) -> Reply:
        return FileReply(self.photos.path(call.params["name"]), "image/webp", immutable=True)

    # --- Changing ---

    def _save(self, call: Call) -> Reply:
        medicine = self.cabinet.save(call.data)
        self._forget_supply(medicine)
        return {"medicine": medicine.public()}

    def _archive(self, call: Call) -> Reply:
        self.cabinet.archive(_id(call.data), call.data.get("archived") is True)
        return {}

    def _delete(self, call: Call) -> Reply:
        medicine = _id(call.data)
        self.photos.drop(self.cabinet.remove(medicine))
        self.context.withdraw_note(f"{SUPPLY}:{medicine}")
        return {}

    def _refill(self, call: Call) -> Reply:
        medicine = self.cabinet.refill(_id(call.data), call.data.get("count"))
        self._forget_supply(medicine)
        return {"medicine": medicine.public()}

    def _undo_refill(self, call: Call) -> Reply:
        self.cabinet.undo_refill(_id(call.data))
        return {}

    def _set_photo(self, call: Call) -> Reply:
        medicine = self.cabinet.get(_id(call.data)).id
        if call.data.get("file"):
            (file, *_) = self.context.inputs.open_all([call.data["file"]], ("image",))
            self.photos.put(file.path, lambda name: self.cabinet.set_photo(medicine, name))
        else:
            self.photos.drop(self.cabinet.set_photo(medicine, ""))
        return {"medicine": self.cabinet.get(medicine).public()}

    def _write(self, call: Call) -> Reply:
        dose = self.log.write(call.data)
        self._withdraw(dose.slot)
        return {"dose": dose.public()}

    def _undo(self, call: Call) -> Reply:
        self._forget_supply(self.cabinet.get(self.log.undo(_id(call.data))))
        return {}

    # --- Reminders ---

    def plan_reminders(self, now: float) -> None:
        """There is only ever one planned reminder, for the next moment at which something is to be taken."""
        at = self.log.next_reminder(datetime.fromtimestamp(now))
        if at is None:
            self.context.cancel_reminder(NEXT)
        else:
            self.context.remind(Reminder(DOSE, TITLE, key=NEXT, at=at.timestamp(), path="today"))

    def reminder_due(self, reminder: Reminder) -> Note | None:
        now = self._clock()
        again, _, planned = reminder.key.partition(":")
        if again == AGAIN:
            slot = datetime.fromisoformat(planned)
        else:
            self.plan_reminders(now)
            slot = datetime.fromtimestamp(reminder.at).replace(second=0, microsecond=0)
        if now - reminder.at > STALE:
            count = len(self._due())
            return replace(_note(f"{DOSE}:{self._today()}"), text=many(count, "{n} planned for today is still open.", "{n} planned for today are still open.")) if count else None  # fmt: skip
        doses = self.log.open_at(slot)
        if not doses:
            return None
        if again != AGAIN and (pause := PAUSES.get(str(self.context.settings.get("again")))):
            self.context.remind(
                Reminder(DOSE, TITLE, key=f"{AGAIN}:{wall(slot)}", at=now + pause, path="today")
            )
        text = many(len(doses), "Planned for now.", "{n} medicines are planned for now.")
        return replace(_note(f"{DOSE}:{wall(slot)}"), text=text, private=", ".join(_described(dose) for dose in doses), actions=(Action(TAKEN, t("Taken")), Action(SKIPPED, t("Skip"))))  # fmt: skip

    def note_action(self, key: str, action: str) -> None:
        """The button of a reminder counts for everything that is planned for its time and still open."""
        kind, _, what = key.partition(":")
        if kind != DOSE or "T" not in what or action not in STATES:
            return
        slot, now = datetime.fromisoformat(what), self.cabinet.now()
        self.context.cancel_reminder(f"{AGAIN}:{what}")
        late = action == TAKEN and (now - slot).total_seconds() > GRACE
        for dose in self.log.open_at(slot):
            taken = {"day": now.date().isoformat(), "time": now.strftime("%H:%M")} if action == TAKEN else {}
            self.log.write({"medicine": dose.medicine.id, "slot": dose.slot, "state": LATE if late else action, **taken})  # fmt: skip
        self.context.tell_pages()

    def _due(self) -> list[Dose]:
        """What should have been taken today by now."""
        today = self.cabinet.now().date()
        return [dose for dose in self.log.between(today, today, self.cabinet.active()) if dose.state == DUE]

    def _withdraw(self, slot: str) -> None:
        """Nobody needs a reminder of something that has an entry."""
        if slot and not self.log.open_at(datetime.fromisoformat(slot)):
            self.context.withdraw_note(f"{DOSE}:{slot}")
            self.context.cancel_reminder(f"{AGAIN}:{slot}")
        if not self._due():
            self.context.withdraw_note(f"{DOSE}:{self._today()}")

    def _running_low(self, medicine: Medicine) -> None:
        left = number(medicine.stock or 0)
        self.context.notify(Note(SUPPLY, t("A medicine is running low"), t("Think of getting more."), private=t("{title}: {left} left", title=medicine.title, left=left), path=f"medicine/{medicine.id}", key=f"{SUPPLY}:{medicine.id}"))  # fmt: skip

    def _forget_supply(self, medicine: Medicine) -> None:
        if medicine.stock is None or medicine.stock > medicine.low:
            self.context.withdraw_note(f"{SUPPLY}:{medicine.id}")

    # --- For other parts of Veil ---

    def _empty(self, medicine: Medicine) -> str:
        """The day on which the supply falls to the number for reminders, if the schedule is kept."""
        slot = self._runs_low(medicine)
        return slot.at.date().isoformat() if slot else ""

    def _runs_low(self, medicine: Medicine) -> Slot | None:
        if medicine.stock is None or medicine.archived:
            return None
        now, left = self.cabinet.now(), medicine.stock
        for slot in medicine.expected(now, now + timedelta(days=AHEAD)):
            left -= slot.amount
            if left <= medicine.low:
                return slot
        return None

    def dated_items(self, feed: str, first: date, last: date) -> Sequence[DatedItem]:
        if feed == REFILLS:
            found = []
            for medicine in self.cabinet.active():
                slot = self._runs_low(medicine)
                if slot and first <= slot.at.date() <= last:
                    found.append(DatedItem(t("Refill {title}", title=medicine.title), slot.at.date(), text=t("The supply will run low."), path=f"medicine/{medicine.id}", icon="package"))  # fmt: skip
            return found
        words = {TAKEN: t("Taken"), LATE: t("Taken late"), SKIPPED: t("Skipped"), "missed": t("Missed")}
        return [
            DatedItem(
                dose.medicine.title, date.fromisoformat(at[:10]), at[11:], text=words.get(dose.state, ""), path=f"day/{at[:10]}",
                icon=FORM_ICONS[dose.medicine.form], done=dose.state in {TAKEN, LATE},
            )
            for dose in self.log.between(first, last, self.cabinet.all())
            if (at := dose.slot or wall(datetime.fromtimestamp(dose.at)))
        ]  # fmt: skip

    def measured(self, measure: str, first: date, last: date) -> Mapping[date, float]:
        """How much of what was planned was taken, on each day that is over or has an entry."""
        days: dict[date, Counter[str]] = {}
        for dose in self.log.between(first, min(last, self.cabinet.now().date()), self.cabinet.all()):
            if dose.slot:
                days.setdefault(date.fromisoformat(dose.slot[:10]), Counter())[dose.state] += 1
        return {day: found for day, counts in days.items() if (found := rate(counts)) is not None}

    def find_items(self, query: Query) -> Sequence[Found]:
        found = [
            Found(medicine.title, f"medicine/{medicine.id}", t("No longer taken") if medicine.archived else medicine.note, FORM_ICONS[medicine.form])
            for medicine in self.cabinet.all() if query.fits(medicine.name, medicine.note, medicine.dose)
        ]  # fmt: skip
        return best_first(found, query)

    def glance(self, name: str) -> Glance | None:
        """What is to be taken now, or next. The names of medicines stay out of the homepage."""
        now = self.cabinet.now()
        medicines = self.cabinet.active()
        if not medicines:
            return None
        planned = [dose for dose in self.log.between(now.date(), now.date(), medicines) if dose.slot]
        part = sum(dose.done for dose in planned) / len(planned) if planned else None
        if due := sum(dose.state == DUE for dose in planned):
            return Glance(t("{due} to take", due=due), t("Planned for now or earlier today"), "today", part)
        if left := [dose for dose in planned if not dose.done]:
            return Glance(
                t("Next at {slot}", slot=left[0].slot[11:]),
                t("{count} more today", count=len(left)),
                "today",
                part,
            )
        return Glance(t("All done"), t("Nothing more to take today"), "today", part)


def _note(key: str) -> Note:
    return Note(DOSE, TITLE, key=key, path="today")


def _described(dose: Dose) -> str:
    amount = "" if dose.amount == 1 else f"{number(dose.amount)} × "
    return f"{amount}{dose.medicine.title}"


def _id(data: dict[str, Any], name: str = "id") -> int:
    """Read a number of the database. Anything else cannot exist."""
    value = data.get(name)
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) < 16:
        return int(value)
    return value if type(value) is int and 0 < value < 10**15 else 0


def _day(text: str, usual: date) -> date:
    if not text:
        return usual
    try:
        day = date.fromisoformat(text)
    except ValueError:
        raise Problem("There is no such day.", status=404) from None
    if not 1900 <= day.year <= 2200:
        raise Problem("There is no such day.", status=404)
    return day
