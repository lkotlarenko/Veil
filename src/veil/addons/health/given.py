# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Habits that somebody shows to another person here, for a cheer or to do the same thing together.

They see how it goes. Reasons, notes, cravings and earlier attempts stay private, and so does everything else in Health.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from veil.addons.health.about import AboutHealth
from veil.addons.health.habits import BUILD, Habits, milestone_text
from veil.core.contract import Addon
from veil.core.i18n import many, t
from veil.core.sharing import Parcel, SharedItem

if TYPE_CHECKING:
    from veil.core.job import Job

COPIED = ("name", "kind", "icon", "colour")


class SharedHabits(AboutHealth, Addon):
    habits: Habits

    if TYPE_CHECKING:

        def _changed(self) -> None: ...

    def shared_item(self, kind: str, item: str) -> SharedItem | None:
        habit = next((one for one in self.habits.all() if str(one["id"]) == item), None)
        if habit is None:
            return None
        facts = [
            (t("Streak in days"), many(habit["days"], "One day", "{n} days")),
            (t("Longest streak"), many(habit["longest"], "One day", "{n} days")),
            (t("Next milestone"), milestone_text(habit["next"])),
        ]
        if habit["kind"] == BUILD:
            facts.append((t("Today"), t("Done today") if habit["today"] else t("Still open today")))
        return SharedItem(habit["name"], mark=self.habits.mark(habit["id"]), facts=facts)

    def pack_shared(self, job: Job, kind: str, item: str) -> Parcel:
        habit = self.habits.one(item)["habit"]
        return Parcel({name: habit[name] for name in COPIED})

    def unpack_shared(self, job: Job, parcel: Parcel) -> str:
        """The copy begins now, with days of its own."""
        number = self.habits.save(parcel.data)
        self._changed()
        return f"habit/{number}"
