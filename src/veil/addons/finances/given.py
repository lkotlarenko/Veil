# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Budgets that people of the household share.

Whoever may change one can write down what they spent. They see the budget and what is left of it, but no account and no entry.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from veil.addons.finances.about import AboutFinances
from veil.addons.finances.checked import digits, from_decimal, key, line, money_text
from veil.addons.finances.ledger import Ledger
from veil.addons.finances.planning import Planning
from veil.core.contract import Addon
from veil.core.errors import Problem
from veil.core.i18n import day_text, t
from veil.core.sharing import Parcel, SharedField, SharedItem
from veil.core.sheets.values import decimal_sign, read_day, read_number

if TYPE_CHECKING:
    from veil.core.jobs import Job

ADDING = "1"  # Two people who write something down never overwrite each other.


class SharedBudgets(AboutFinances, Addon):
    ledger: Ledger
    planning: Planning

    if TYPE_CHECKING:

        def _changed(self) -> None: ...

    def _name(self, budget: Mapping[str, Any]) -> str:
        names = {one["id"]: one["name"] for one in self.ledger.categories()}
        return budget["name"] or names.get(budget["category"]) or t("All expenses")

    def shared_item(self, kind: str, item: str) -> SharedItem | None:
        budget = next((one for one in self.planning.budgets() if one["id"] == key(item)), None)
        if budget is None:
            return None
        currency, left = budget["currency"], budget["amount"] - budget["spent"]
        last = read_day(budget["last"])
        facts = [
            (t("Planned for this month") if budget["period"] == "month" else t("Planned for this year"), money_text(budget["amount"], currency)),
            (t("Spent"), money_text(budget["spent"], currency)),
            (t("Left") if left >= 0 else t("Too much"), money_text(abs(left), currency)),
            (t("Until"), day_text(last, year=True) if last else ""),
        ]  # fmt: skip
        return SharedItem(
            self._name(budget), mark=str(budget["created"]), facts=facts, version=ADDING,
            pairs=[(one["what"] or t("Without a name"), f"{money_text(one['amount'], currency)} · {day_text(read_day(one['day']) or self.ledger.today())}") for one in self.planning.guests(budget["id"])[:50]],
            fields=(SharedField("amount", t("I spent, in {currency}", currency=currency), "", most=20), SharedField("what", t("What it was for"), "", most=100)),
        )  # fmt: skip

    def change_shared(self, kind: str, item: str, values: Mapping[str, Any], version: str) -> None:
        if version != ADDING:
            raise Problem("This was changed on another device. Look at it again first.", status=409, code="changed")  # fmt: skip
        budget, written = self.planning.budget(item), str(values.get("amount", ""))
        number = read_number(written, decimal_sign([written]))
        if number is None or number <= 0 or -int(number.as_tuple().exponent) > digits(budget["currency"]):
            raise Problem("Enter an amount above zero.")
        self.planning.add_guest(budget["id"], from_decimal(number, budget["currency"]), line(values.get("what", "")))  # fmt: skip
        self._changed()

    def pack_shared(self, job: Job, kind: str, item: str) -> Parcel:
        budget = self.planning.budget(item)
        return Parcel({"name": self._name(budget), "currency": budget["currency"], "amount": budget["amount"], "period": budget["period"]})  # fmt: skip

    def unpack_shared(self, job: Job, parcel: Parcel) -> str:
        self.planning.save_budget({**parcel.data, "category": None})
        self._changed()
        return "plans"
