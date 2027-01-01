# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a model can read about money. It is off until the person wants it, and it never changes anything."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from veil.addons.finances.about import AboutFinances
from veil.addons.finances.checked import money_text
from veil.addons.finances.ledger import Choice, Ledger
from veil.addons.finances.planning import Planning
from veil.core.agent.schema import fields, text
from veil.core.agent.tools import AgentTool
from veil.core.contract import Addon
from veil.core.errors import Problem
from veil.core.i18n import N

if TYPE_CHECKING:
    from veil.core.job import Job

MAX_FOUND = 100
_DAY = text("A day such as 2026-03-31.", 10)
TOOLS = (
    AgentTool("overview", N("Look at the finances"), "Accounts with their balance, budgets, goals, debts and the bills of the next month.", fields()),
    AgentTool("entries", N("Look for income and expenses"), "Income and expenses between two days, with their sums.", fields("first", "last", first=_DAY, last=_DAY, words=text("Words in the payee or note.", 100))),
)  # fmt: skip


class FinanceTools(AboutFinances, Addon):
    ledger: Ledger
    planning: Planning

    def tool_overview(self, job: Job) -> str:
        names = {one["id"]: one["name"] for one in self.ledger.categories()}
        lines = [f"- account “{one['name']}”: {money_text(one['balance'], one['currency'])}" for one in self.ledger.accounts() if not one["archived"]]  # fmt: skip
        lines += [f"- budget for {names.get(one['category'], 'everything')} in this {one['period']}: {money_text(one['spent'], one['currency'])} of {money_text(one['amount'], one['currency'])}" for one in self.planning.budgets()]  # fmt: skip
        lines += [f"- goal “{one['name']}”: {money_text(one['saved'], one['currency'])} of {money_text(one['target'], one['currency'])}" for one in self.planning.goals()]  # fmt: skip
        lines += [f"- debt “{one['name']}”: {money_text(one['left'], one['currency'])} left" for one in self.planning.debts()]  # fmt: skip
        lines += [f"- bill “{one['name']}” on {one['day']}: {money_text(one['amount'], one['currency'])}" for one in self.planning.coming(31)]  # fmt: skip
        return "\n".join(lines) or "Nothing is written down yet."

    def tool_entries(self, job: Job, first: str, last: str, words: str = "") -> str:
        try:
            chosen = Choice(first=date.fromisoformat(first).isoformat(), last=date.fromisoformat(last).isoformat(), search=words)  # fmt: skip
        except ValueError:
            raise Problem("Write the days like 2026-03-31.") from None
        names = {one["id"]: one["name"] for one in self.ledger.categories()}
        found = self.ledger.find(chosen, 0, MAX_FOUND)
        lines = [f"{one['day']} {one['kind']} {money_text(one['amount'], one['currency'])} {one['payee']} ({names.get(one['category'], 'no category')}){' ' + one['note'] if one['note'] else ''}" for one in found["entries"]]  # fmt: skip
        sums = [f"In {one['currency']}: {money_text(one['in'], one['currency'])} came in, {money_text(one['out'], one['currency'])} went out." for one in found["sums"]]  # fmt: skip
        more = [f"Only the newest {MAX_FOUND} of {found['count']} entries are shown. The sums are about all."] if found["count"] > MAX_FOUND else []  # fmt: skip
        return "\n".join([*sums, *more, *lines]) or "There are no entries on these days."
