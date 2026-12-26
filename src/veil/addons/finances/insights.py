# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the entries say together: months, categories, and how everything one owns has changed. Each currency for itself."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

from veil.addons.finances.checked import IN, OUT
from veil.addons.finances.ledger import LINES, Ledger
from veil.addons.finances.planning import nth_day, span
from veil.core.database import Database

SPANS = {"month": 1, "quarter": 3, "year": 12}


def months_until(today: date, count: int) -> list[str]:
    begin = today.replace(day=1)
    return [f"{nth_day(begin, 'month', 1, at):%Y-%m}" for at in range(1 - count, 1)]


class Insights:
    def __init__(self, database: Database, ledger: Ledger) -> None:
        self._database = database
        self._ledger = ledger

    def currencies(self) -> list[str]:
        """Those of the accounts, the most used first."""
        rows = self._database.read(
            "SELECT a.currency, COUNT(e.id) AS n FROM finances_accounts a LEFT JOIN finances_entries e ON e.account = a.id GROUP BY a.currency ORDER BY MIN(a.archived), n DESC, MIN(a.id)"
        )
        return [row["currency"] for row in rows]

    def cashflow(self, currency: str, count: int = 12) -> list[dict[str, Any]]:
        """What came in and went out in each month. Money that only moved does not count."""
        months = months_until(self._ledger.today(), count)
        found: dict[str, dict[str, int]] = defaultdict(lambda: {IN: 0, OUT: 0})
        rows = self._database.read(
            "SELECT substr(e.day, 1, 7) AS month, e.kind, SUM(e.amount) AS n FROM finances_entries e JOIN finances_accounts a ON a.id = e.account"
            " WHERE e.kind != 'move' AND a.currency = ? AND e.day >= ? AND e.day <= ? GROUP BY month, e.kind",
            currency, f"{months[0]}-01", f"{months[-1]}-31",
        )  # fmt: skip
        for row in rows:
            found[row["month"]][row["kind"]] = row["n"]
        return [{"month": month, "in": found[month][IN], "out": found[month][OUT]} for month in months]

    def by_day(self, currency: str, kind: str, first: str, last: str) -> list[Any]:
        """Money that only moved does not count."""
        return self._database.read(
            "SELECT e.day, SUM(e.amount) AS n FROM finances_entries e JOIN finances_accounts a ON a.id = e.account"
            " WHERE e.kind = ? AND a.currency = ? AND e.day BETWEEN ? AND ? GROUP BY e.day", kind, currency, first, last,
        )  # fmt: skip

    def by_category(self, currency: str, kind: str, first: str, last: str) -> list[dict[str, Any]]:
        rows = self._database.read(
            f"SELECT category, SUM(amount) AS n, COUNT(DISTINCT id) AS entries FROM {LINES} WHERE kind = ? AND currency = ? AND day BETWEEN ? AND ? GROUP BY category ORDER BY n DESC",  # noqa: S608
            kind, currency, first, last,
        )  # fmt: skip
        return [{"category": row["category"], "amount": row["n"], "entries": row["entries"]} for row in rows]

    def worth(self, currency: str, count: int = 12) -> list[dict[str, Any]]:
        """What all accounts of a currency held together at the end of each month, and today."""
        today = self._ledger.today()
        accounts = {row["id"] for row in self._database.read("SELECT id FROM finances_accounts WHERE currency = ?", currency)}  # fmt: skip
        found = []
        for month in months_until(today, count):
            last = min(span("month", date.fromisoformat(f"{month}-01"))[1], today.isoformat())
            balances = self._ledger.balances(last)
            found.append({"month": month, "amount": sum(balances[account] for account in accounts)})
        return found

    def show(self, currency: str, length: str) -> dict[str, Any]:
        """Everything for the page of charts."""
        today = self._ledger.today()
        months = months_until(today, SPANS[length])
        first, last = f"{months[0]}-01", span("month", today)[1]
        return {
            "currency": currency, "first": first, "last": last, "months": self.cashflow(currency), "worth": self.worth(currency),
            "out": self.by_category(currency, OUT, first, last), "in": self.by_category(currency, IN, first, last),
        }  # fmt: skip
