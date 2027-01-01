# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a model can read about medicines. It is off until the person wants it, and it never changes anything."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from veil.addons.meds.about import AboutMeds
from veil.addons.meds.cabinet import Cabinet
from veil.addons.meds.log import Log
from veil.core.agent.schema import fields, text
from veil.core.agent.tools import AgentTool
from veil.core.contract import Addon
from veil.core.errors import Problem
from veil.core.i18n import N

if TYPE_CHECKING:
    from veil.core.job import Job

MAX_DAYS = 100
_DAY = text("A day such as 2026-03-31.", 10)
TOOLS = (
    AgentTool("list", N("Look at the medicines"), "All medicines that the person takes now, with their strength, note and supply.", fields()),
    AgentTool("doses", N("Look at the doses"), "What was planned and taken between two days, both included.", fields("first", "last", first=_DAY, last=_DAY)),
)  # fmt: skip


class MedicineTools(AboutMeds, Addon):
    cabinet: Cabinet
    log: Log

    def tool_list(self, job: Job) -> str:
        return "\n".join(
            f"- {one.title}{': ' + one.note if one.note else ''} (plan: {one.plan['kind']}{', supply: ' + format(one.stock, 'g') if one.stock is not None else ''})"
            for one in self.cabinet.active()
        ) or "There are no medicines."  # fmt: skip

    def tool_doses(self, job: Job, first: str, last: str) -> str:
        try:
            begin, end = date.fromisoformat(first), date.fromisoformat(last)
        except ValueError:
            raise Problem("Write the days like 2026-03-31.") from None
        if not 0 <= (end - begin).days < MAX_DAYS:
            raise Problem(f"Choose up to {MAX_DAYS} days, and the first one first.")
        doses = self.log.between(begin, end, self.cabinet.all())
        return "\n".join(f"- {dose.public()['slot'] or dose.public()['at']}: {dose.medicine.title}: {dose.state}" for dose in doses[:500]) or "Nothing was planned or taken on these days."  # fmt: skip
