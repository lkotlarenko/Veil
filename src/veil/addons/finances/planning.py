# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What comes back or is planned: bills and subscriptions, budgets, savings goals and debts."""

from __future__ import annotations

import calendar
from collections.abc import Callable, Iterator
from datetime import date, timedelta
from typing import Any

from veil.addons.finances.checked import (
    COLOURS,
    CURRENCIES,
    IN,
    OUT,
    amount,
    day_of,
    key,
    line,
    one_of,
    whole,
    words,
)
from veil.addons.finances.ledger import LINES, Ledger, same
from veil.addons.finances.schema import (
    MAX_BILLS,
    MAX_BUDGETS,
    MAX_DEBTS,
    MAX_GOALS,
    MAX_GUESTS,
    MAX_NOTE,
    MAX_PAYMENTS,
)
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import N, t

UNITS = ("day", "week", "month", "year")
PERIODS = ("month", "year")
OWE, LENT = "owe", "lent"
MAX_OPEN = 60  # Dates of one bill that nobody answered. Older ones are not asked for any more.
AHEAD = 366


def nth_day(first: date, unit: str, every: int, count: int) -> date:
    """The day after so many rounds. A bill of the 31st comes on the last day of shorter months, and on the 31st again after that."""
    if unit in {"day", "week"}:
        return first + timedelta(days=count * every * (7 if unit == "week" else 1))
    months = first.year * 12 + first.month - 1 + count * every * (12 if unit == "year" else 1)
    year, month = divmod(months, 12)
    return date(year, month + 1, min(first.day, calendar.monthrange(year, month + 1)[1]))


def due_days(bill: dict[str, Any], start: date, end: date) -> Iterator[date]:
    """Every day from ``start`` to ``end`` on which a bill comes. This costs the same however long ago it began."""
    first, every, unit = date.fromisoformat(bill["first"]), bill["every"], bill["unit"]
    if bill["last"]:
        end = min(end, date.fromisoformat(bill["last"]))
    long = every * {"day": 1, "week": 7, "month": 28, "year": 365}[unit]
    longest = every * {"day": 1, "week": 7, "month": 31, "year": 366}[unit]
    count = max(0, (start - first).days // longest - 1)
    while long and (day := nth_day(first, unit, every, count)) <= end:
        if day >= start:
            yield day
        count += 1


class Planning:
    def __init__(self, database: Database, ledger: Ledger, over: Callable[[dict[str, Any]], None]) -> None:
        self._database = database
        self._ledger = ledger
        self._over = over

    def _count(self, table: str) -> int:
        return int(self._database.read(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"])  # noqa: S608 - names of our own tables

    def _row(self, table: str, number: object, gone: str) -> dict[str, Any]:
        rows = self._database.read(f"SELECT * FROM {table} WHERE id = ?", key(number))  # noqa: S608
        if not rows:
            raise Problem(gone, status=404, code="gone")
        return dict(rows[0])

    def _store(self, table: str, data: dict[str, Any], values: dict[str, Any], gone: str, most: int) -> int:
        """Add a row, or change one that nobody else has changed meanwhile."""
        with self._database.transaction():
            if data.get("id") is not None:
                old = self._row(table, data["id"], gone)
                same(old, data)
                self._database.write(f"UPDATE {table} SET {', '.join(f'{name} = ?' for name in values)}, version = version + 1 WHERE id = ?", *values.values(), old["id"])  # fmt: skip  # noqa: S608
                return int(old["id"])
            if self._count(table) >= most:
                raise Problem(t("There is room for {most} of these. Delete old ones first.", most=most), status=507)  # fmt: skip
            rows = self._database.read(f"INSERT INTO {table} ({', '.join(values)}) VALUES ({', '.join('?' * len(values))}) RETURNING id", *values.values())  # fmt: skip  # noqa: S608
            return int(rows[0]["id"])

    # --- Bills and subscriptions ---

    def bill(self, bill: object) -> dict[str, Any]:
        return self._row("finances_bills", bill, N("This bill is no longer available."))

    def bills(self) -> list[dict[str, Any]]:
        """Every bill with the day on which it comes next, and what it costs in a year."""
        today = self._ledger.today()
        found = []
        rows = self._database.read("SELECT b.*, a.currency FROM finances_bills b JOIN finances_accounts a ON a.id = b.account ORDER BY b.archived, b.name COLLATE NOCASE, b.id")  # fmt: skip
        for row in rows:
            bill = dict(row)
            times = {"day": 365.25, "week": 365.25 / 7, "month": 12, "year": 1}[bill["unit"]] / bill["every"]
            following = "" if bill["archived"] else next((day.isoformat() for day in self.open_days(bill, today + timedelta(days=AHEAD * 3))), "")  # fmt: skip
            found.append({**bill, "archived": bool(bill["archived"]), "next": following, "yearly": round(bill["amount"] * times)})  # fmt: skip
        return found

    def save_bill(self, data: dict[str, Any]) -> int:
        kind, unit = one_of(data.get("kind"), (IN, OUT)), one_of(data.get("unit"), UNITS)
        first, last = day_of(data.get("first")), data.get("last") or ""
        if last and day_of(last) < first:
            raise Problem("The last day is before the first one.")
        values: dict[str, Any] = {
            "name": line(data.get("name"), wanted=N("Give it a name.")), "kind": kind, "amount": amount(data.get("amount")),
            "account": self._ledger.account(data.get("account"))["id"], "category": self._ledger.known_category(data.get("category"), kind),
            "every": whole(data.get("every"), 1, 365), "unit": unit, "first": first.isoformat(), "last": last,
            "before": whole(data.get("before"), -1, 60), "note": words(data.get("note"), MAX_NOTE), "archived": data.get("archived") is True,
        }  # fmt: skip
        if data.get("id") is None:
            values["asked"] = self._ledger.today().isoformat()  # Nobody wants to answer for the years before.
        return self._store("finances_bills", data, values, N("This bill is no longer available."), MAX_BILLS)

    def remove_bill(self, bill: object) -> None:
        """What was paid already stays."""
        self._database.write("DELETE FROM finances_bills WHERE id = ?", self.bill(bill)["id"])

    def open_days(self, bill: dict[str, Any], until: date, since: date | None = None) -> list[date]:
        """The dates that nobody has answered yet, the oldest first."""
        done = {row["day"] for row in self._database.read("SELECT day FROM finances_dues WHERE bill = ?", bill["id"])}  # fmt: skip
        begin = max(date.fromisoformat(bill["asked"]), since or self._ledger.today() - timedelta(days=AHEAD))
        found = []
        for day in due_days(bill, begin, until):
            if day.isoformat() not in done:
                found.append(day)
                if len(found) >= MAX_OPEN:
                    break
        return found

    def coming(self, days: int = 31) -> list[dict[str, Any]]:
        """All open dates until some days from now, in order."""
        until = self._ledger.today() + timedelta(days=days)
        found = [
            {"bill": bill["id"], "name": bill["name"], "kind": bill["kind"], "amount": bill["amount"], "currency": bill["currency"], "category": bill["category"], "day": day.isoformat()}
            for bill in self.bills() if not bill["archived"] for day in self.open_days(bill, until)
        ]  # fmt: skip
        return sorted(found, key=lambda one: (one["day"], one["name"].casefold()))

    def pay(self, data: dict[str, Any]) -> int:
        """Write the entry of a date. The amount and the day may differ from what was planned."""
        with self._database.transaction():
            bill, slot = self._slot(data)
            entry = self._ledger.save(
                {
                    "kind": bill["kind"], "day": data.get("on") or slot, "account": data.get("account") or bill["account"],
                    "amount": data.get("amount", bill["amount"]), "category": bill["category"], "payee": bill["name"], "note": "",
                }
            )  # fmt: skip
            self._database.write("INSERT INTO finances_dues VALUES (?, ?, ?)", bill["id"], slot, entry)
        return entry

    def skip(self, data: dict[str, Any]) -> None:
        with self._database.transaction():
            bill, slot = self._slot(data)
            self._database.write("INSERT INTO finances_dues VALUES (?, ?, NULL)", bill["id"], slot)

    def _slot(self, data: dict[str, Any]) -> tuple[dict[str, Any], str]:
        bill, day = self.bill(data.get("bill")), day_of(data.get("day"))
        if day not in due_days(bill, day, day):
            raise Problem("This bill does not come on this day.")
        if self._database.read("SELECT 1 FROM finances_dues WHERE bill = ? AND day = ?", bill["id"], day.isoformat()):  # fmt: skip
            raise Problem("This is done already.", status=409, code="changed")
        return bill, day.isoformat()

    # --- Budgets ---

    def budget(self, budget: object) -> dict[str, Any]:
        return self._row("finances_budgets", budget, N("This budget is no longer available."))

    def budgets(self, on: date | None = None) -> list[dict[str, Any]]:
        """Every budget with what was spent in the month or year of a day."""
        on = on or self._ledger.today()
        found = []
        for row in self._database.read("SELECT * FROM finances_budgets ORDER BY category IS NOT NULL, id"):
            first, last = span(row["period"], on)
            spent = self._database.read(
                f"SELECT COALESCE(SUM(amount), 0) AS n FROM {LINES} WHERE kind = 'out' AND currency = ? AND day BETWEEN ? AND ? AND (? IS NULL OR category = ?)",  # noqa: S608
                row["currency"], first, last, row["category"], row["category"],
            )[0]["n"]  # fmt: skip
            shared = self._database.read("SELECT COALESCE(SUM(amount), 0) AS n FROM finances_guests WHERE budget = ? AND day BETWEEN ? AND ?", row["id"], first, last)[0]["n"]  # fmt: skip
            days = (date.fromisoformat(last) - date.fromisoformat(first)).days + 1
            gone = min(days, max(0, (self._ledger.today() - date.fromisoformat(first)).days + 1))
            found.append({**dict(row), "spent": spent + shared, "shared": shared, "first": first, "last": last, "time": gone / days, "days_left": days - gone})  # fmt: skip
        return found

    def save_budget(self, data: dict[str, Any]) -> int:
        category = self._ledger.known_category(data.get("category"), OUT)
        values: dict[str, Any] = {
            "name": line(data.get("name")), "category": category, "currency": one_of(data.get("currency"), CURRENCIES),
            "amount": amount(data.get("amount")), "period": one_of(data.get("period"), PERIODS), "told": "",
        }  # fmt: skip
        if data.get("id") is None:
            values["created"] = self._ledger.now()
        return self._store("finances_budgets", data, values, N("This budget is no longer available."), MAX_BUDGETS)  # fmt: skip

    def remove_budget(self, budget: object) -> None:
        self._database.write("DELETE FROM finances_budgets WHERE id = ?", self.budget(budget)["id"])

    def guests(self, budget: int) -> list[dict[str, Any]]:
        """What other people have written into a shared budget, the newest first."""
        rows = self._database.read("SELECT id, day, amount, what FROM finances_guests WHERE budget = ? ORDER BY day DESC, id DESC LIMIT 200", budget)  # fmt: skip
        return [dict(row) for row in rows]

    def add_guest(self, budget: int, money: int, what: str) -> None:
        with self._database.transaction():
            rows = self._database.read("SELECT COUNT(*) AS n FROM finances_guests WHERE budget = ?", budget)
            if rows[0]["n"] >= MAX_GUESTS:
                raise Problem("There is no more room in this budget.", status=507)
            self._database.write("INSERT INTO finances_guests (budget, day, amount, what, created) VALUES (?, ?, ?, ?, ?)", budget, self._ledger.today().isoformat(), money, what, self._ledger.now())  # fmt: skip
        self.look_at_budgets()

    def remove_guest(self, line_id: object) -> None:
        if not self._database.write("DELETE FROM finances_guests WHERE id = ?", key(line_id)):
            raise Problem("This is no longer available.", status=404, code="gone")

    def look_at_budgets(self) -> None:
        """Say once for each month or year that a budget is used up. This runs after a change, and never by itself."""
        for budget in self.budgets():
            if budget["spent"] > budget["amount"] and budget["told"] != budget["first"]:
                self._database.write("UPDATE finances_budgets SET told = ? WHERE id = ?", budget["first"], budget["id"])  # fmt: skip
                self._over(budget)

    # --- Savings goals ---

    def goals(self) -> list[dict[str, Any]]:
        balances = self._ledger.balances(self._ledger.today().isoformat())
        rows = self._database.read("SELECT * FROM finances_goals ORDER BY day = '', day, id")
        return [{**dict(row), "saved": max(0, balances.get(row["account"], 0)) if row["account"] else row["saved"]} for row in rows]  # fmt: skip

    def save_goal(self, data: dict[str, Any]) -> int:
        account = self._ledger.account(data["account"]) if data.get("account") is not None else None
        values: dict[str, Any] = {
            "name": line(data.get("name"), wanted=N("Give the goal a name.")), "target": amount(data.get("target")),
            "currency": account["currency"] if account else one_of(data.get("currency"), CURRENCIES), "saved": amount(data.get("saved", 0), 0),
            "account": account["id"] if account else None, "day": day_of(data["day"]).isoformat() if data.get("day") else "",
            "colour": one_of(data.get("colour"), COLOURS),
        }  # fmt: skip
        if data.get("id") is None:
            values["created"] = self._ledger.now()
        return self._store("finances_goals", data, values, N("This goal is no longer available."), MAX_GOALS)

    def put_aside(self, goal: object, more: object) -> None:
        """Add something to a goal, or take it out with a negative amount."""
        row = self._row("finances_goals", goal, N("This goal is no longer available."))
        if row["account"]:
            raise Problem("This goal follows an account. Write the money down there.")
        saved = row["saved"] + amount(more, -row["saved"])
        self._database.write("UPDATE finances_goals SET saved = ?, version = version + 1 WHERE id = ?", saved, row["id"])  # fmt: skip

    def remove_goal(self, goal: object) -> None:
        row = self._row("finances_goals", goal, N("This goal is no longer available."))
        self._database.write("DELETE FROM finances_goals WHERE id = ?", row["id"])

    # --- Debts and instalments ---

    def debts(self) -> list[dict[str, Any]]:
        """What somebody owes or has lent, what is paid, and when the next part is due."""
        payments: dict[int, list[dict[str, Any]]] = {}
        for row in self._database.read("SELECT id, debt, day, amount, entry FROM finances_payments ORDER BY day, id"):  # fmt: skip
            payments.setdefault(row["debt"], []).append({"id": row["id"], "day": row["day"], "amount": row["amount"], "written": row["entry"] is not None})  # fmt: skip
        found = []
        for row in self._database.read("SELECT * FROM finances_debts ORDER BY id"):
            done = payments.get(row["id"], [])
            paid = sum(one["amount"] for one in done)
            left = max(0, row["total"] - paid)
            # The parts are equal, apart from cents that are left over. They are in the first ones.
            part, over = divmod(row["total"], row["parts"])
            count, sum_so_far = 0, 0
            while count < row["parts"] and (sum_so_far := sum_so_far + part + (count < over)) <= paid:
                count += 1
            following = nth_day(date.fromisoformat(row["first"]), "month", 1, count).isoformat() if left else ""  # fmt: skip
            found.append({**dict(row), "paid": paid, "left": left, "next": following, "part": min(left, max(0, sum_so_far - paid)) if left else 0, "done": count, "payments": done})  # fmt: skip
        return found

    def save_debt(self, data: dict[str, Any]) -> int:
        values: dict[str, Any] = {
            "name": line(data.get("name"), wanted=N("Give it a name.")), "side": one_of(data.get("side"), (OWE, LENT)),
            "currency": one_of(data.get("currency"), CURRENCIES), "total": amount(data.get("total")), "parts": whole(data.get("parts"), 1, 600),
            "first": day_of(data.get("first")).isoformat(), "note": words(data.get("note"), MAX_NOTE),
        }  # fmt: skip
        if data.get("id") is None:
            values["created"] = self._ledger.now()
        return self._store("finances_debts", data, values, N("This debt is no longer available."), MAX_DEBTS)

    def pay_debt(self, data: dict[str, Any]) -> None:
        """Write down a payment, on an account as well if somebody wants that."""
        money, day = amount(data.get("amount")), day_of(data.get("day")).isoformat()
        with self._database.transaction():
            debt = self._row("finances_debts", data.get("debt"), N("This debt is no longer available."))
            rows = self._database.read("SELECT COUNT(*) AS n FROM finances_payments WHERE debt = ?", debt["id"])  # fmt: skip
            if rows[0]["n"] >= MAX_PAYMENTS:
                raise Problem(t("A debt can have up to {most} payments.", most=MAX_PAYMENTS), status=507)
            entry = None
            if data.get("account") is not None:
                if self._ledger.account(data["account"])["currency"] != debt["currency"]:
                    raise Problem("Choose an account with the same currency.")
                entry = self._ledger.save({"kind": OUT if debt["side"] == OWE else IN, "day": day, "account": data["account"], "amount": money, "category": data.get("category"), "payee": debt["name"]})  # fmt: skip
            self._database.write("INSERT INTO finances_payments (debt, day, amount, entry) VALUES (?, ?, ?, ?)", debt["id"], day, money, entry)  # fmt: skip

    def undo_payment(self, payment: object) -> None:
        with self._database.transaction():
            row = self._row("finances_payments", payment, N("This payment is no longer available."))
            self._database.write("DELETE FROM finances_payments WHERE id = ?", row["id"])
            if row["entry"]:
                self._database.write("DELETE FROM finances_entries WHERE id = ?", row["entry"])

    def remove_debt(self, debt: object) -> None:
        """The entries of its payments stay, because that money really moved."""
        row = self._row("finances_debts", debt, N("This debt is no longer available."))
        self._database.write("DELETE FROM finances_debts WHERE id = ?", row["id"])


def span(period: str, on: date) -> tuple[str, str]:
    """The first and the last day of a month or year."""
    if period == "year":
        return f"{on.year:04}-01-01", f"{on.year:04}-12-31"
    last = calendar.monthrange(on.year, on.month)[1]
    return f"{on:%Y-%m}-01", f"{on:%Y-%m}-{last:02}"
