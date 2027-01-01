# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a model can read about health. It is off until the person wants it, and it never changes anything."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from veil.addons.health.about import AboutHealth
from veil.addons.health.checked import MARKS, METRICS
from veil.addons.health.diary import Diary
from veil.addons.health.habits import Habits
from veil.core.agent.schema import fields, text
from veil.core.agent.tools import AgentTool
from veil.core.contract import Addon
from veil.core.errors import Problem
from veil.core.i18n import N

if TYPE_CHECKING:
    from veil.core.job import Job

MAX_DAYS = 400
_DAY = text("A day such as 2026-03-31.", 10)
TOOLS = (
    AgentTool("overview", N("Look at the health numbers"), "What the person writes down about their health, with the newest number of each kind, and the habits.", fields()),
    AgentTool("numbers", N("Look at one kind of number"), "One kind of number for each day between two days.", fields("what", "first", "last", what=text("A name from the overview.", 20), first=_DAY, last=_DAY)),
)  # fmt: skip


class HealthTools(AboutHealth, Addon):
    diary: Diary
    habits: Habits

    def tool_overview(self, job: Job) -> str:
        known = {**METRICS, **MARKS}
        lines = [f"- {what}: {row['value']:g}{'/' + format(row['second'], 'g') if row['second'] else ''} {known[what].unit if what in known else ''} on {row['day']}" for what, row in self.diary.newest().items()]  # fmt: skip
        lines += [f"- {name}: written down once a day" for name in MARKS]
        lines += [f"- {one['what']}: the own tracker “{one['name']}”" for one in self.diary.trackers()]
        lines += [f"- habit “{one['name']}”: {one['days']} days, longest {one['longest']}" for one in self.habits.all() if not one["archived"]]  # fmt: skip
        return "\n".join(lines)

    def tool_numbers(self, job: Job, what: str, first: str, last: str) -> str:
        known = {*METRICS, *MARKS, *(one["what"] for one in self.diary.trackers())}
        if what not in known:
            raise Problem(f"This is not known. Choose one of: {', '.join(sorted(known))}.")
        try:
            begin, end = date.fromisoformat(first), date.fromisoformat(last)
        except ValueError:
            raise Problem("Write the days like 2026-03-31.") from None
        if not 0 <= (end - begin).days < MAX_DAYS:
            raise Problem(f"Choose up to {MAX_DAYS} days, and the first one first.")
        found = self.diary.daily(what, begin, end)
        return "\n".join(f"{day}: {value:g}" for day, value in sorted(found.items())) or "There is nothing for these days."  # fmt: skip
