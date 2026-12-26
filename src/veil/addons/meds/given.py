# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Medicines that somebody shows to another person here, such as a parent to a daughter who helps with them.

They see the schedule and what happened today, but no other day, no note about a dose and no other medicine.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import TYPE_CHECKING, Any

from veil.addons.meds.about import AboutMeds
from veil.addons.meds.cabinet import Cabinet, Medicine, number
from veil.addons.meds.log import LATE, MISSED, SKIPPED, TAKEN, Dose, Log
from veil.core.contract import Addon
from veil.core.i18n import N, day_text, many, t
from veil.core.inputs import OfferedFile
from veil.core.media.kept_pictures import ENDING, KeptPictures
from veil.core.sharing import Parcel, SharedFile, SharedItem

if TYPE_CHECKING:
    from datetime import datetime

    from veil.core.jobs import Job

PHOTO = "photo"
WEEK = (N("Monday"), N("Tuesday"), N("Wednesday"), N("Thursday"), N("Friday"), N("Saturday"), N("Sunday"))
# What goes into a copy. The supply, the photo and what happened are not a part of the schedule.
COPIED = ("name", "strength", "unit", "form", "colour", "note", "low")


def item_id(item: str) -> int:
    return int(item) if item.isascii() and item.isdigit() and len(item) < 16 else 0


def plan_text(plan: dict[str, Any]) -> str:
    """A schedule in words."""
    if plan["kind"] == "needed":
        return t("When needed")
    if plan["kind"] == "hours":
        return many(plan["every"], "Every hour, from {at}", "Every {n} hours, from {at}", at=plan["at"])
    times = ", ".join(f"{item['at']} (× {number(item['amount'])})" for item in plan["times"])
    days = plan["days"]
    if days["kind"] == "week":
        return t("{days}: {times}", days=", ".join(t(WEEK[day - 1]) for day in days["on"]), times=times)
    if days["kind"] == "cycle":
        return t("{on} days with it, {off} days without: {times}", on=days["on"], off=days["off"], times=times)  # fmt: skip
    if days["kind"] == "every":
        return many(days["days"], "Every day: {times}", "Every {n} days: {times}", times=times)
    return t("Every day: {times}", times=times)


def _state(dose: Dose) -> str:
    return {TAKEN: t("Taken"), LATE: t("Taken late"), SKIPPED: t("Left out"), MISSED: t("Missed")}.get(dose.state, t("Still open"))  # fmt: skip


def _moment(at: datetime) -> str:
    return f"{day_text(at.date())}, {at:%H:%M}"


class SharedMedicines(AboutMeds, Addon):
    cabinet: Cabinet
    log: Log
    photos: KeptPictures

    if TYPE_CHECKING:

        def _changed(self) -> None: ...

    def _shared(self, item: str) -> Medicine | None:
        return next((medicine for medicine in self.cabinet.all() if medicine.id == item_id(item)), None)

    def shared_item(self, kind: str, item: str) -> SharedItem | None:
        medicine = self._shared(item)
        if medicine is None:
            return None
        now = self.cabinet.now()
        coming = medicine.next(now)
        facts = [
            (t("Schedule"), t("Not taken any more") if medicine.archived else plan_text(medicine.plan)),
            (t("Next dose"), _moment(coming.at) if coming else ""),
            (t("Supply"), number(medicine.stock) if medicine.stock is not None else ""),
        ]
        doses = self.log.between(now.date(), now.date(), [medicine])
        return SharedItem(
            medicine.title, mark=str(medicine.created), detail=day_text(now.date()), text=medicine.note,
            facts=[fact for fact in facts if fact[1]],
            pairs=[(dose.slot[11:] or self._clock_of(dose), _state(dose)) for dose in doses],
            files=[SharedFile(PHOTO, f"{medicine.name}{ENDING}", "image", self.photos.path(medicine.photo).stat().st_size)] if self._has_photo(medicine) else (),
        )  # fmt: skip

    @staticmethod
    def _clock_of(dose: Dose) -> str:
        return str(dose.public()["at"])[11:]

    def _has_photo(self, medicine: Medicine) -> bool:
        return bool(medicine.photo) and self.photos.path(medicine.photo).is_file()

    def shared_file(self, kind: str, item: str, file_id: str, *, small: bool) -> OfferedFile | None:
        medicine = self._shared(item)
        if medicine is None or file_id != PHOTO or not self._has_photo(medicine):
            return None
        return OfferedFile(self.photos.path(medicine.photo), f"{medicine.name}{ENDING}")

    def pack_shared(self, job: Job, kind: str, item: str) -> Parcel:
        medicine = self.cabinet.get(item_id(item))
        known = medicine.public()
        files = {}
        if self._has_photo(medicine):
            files[PHOTO] = Path(shutil.copyfile(self.photos.path(medicine.photo), job.folder / f"photo{ENDING}"))  # fmt: skip
        return Parcel({**{name: known[name] for name in COPIED}, "plan": medicine.plan}, files)

    def unpack_shared(self, job: Job, parcel: Parcel) -> str:
        """The copy counts from now on, so nothing before it was missed. How many are left, the other person has to say."""
        medicine = self.cabinet.save({**parcel.data, "stock": None, "remind": True})
        if photo := parcel.files.get(PHOTO):
            self.photos.put(photo, lambda name: self.cabinet.set_photo(medicine.id, name))
        self._changed()
        return f"medicine/{medicine.id}"
