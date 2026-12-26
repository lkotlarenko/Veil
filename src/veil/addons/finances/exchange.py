# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Entries from and for other programs, as .csv and .xlsx.

An import is always looked at first: the same steps run without writing anything, and the page shows what would happen.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from veil.addons.finances.checked import (
    CURRENCIES,
    IN,
    MOVE,
    OUT,
    UNREADABLE,
    as_decimal,
    from_decimal,
    key,
    line,
    one_of,
    searchable,
    whole,
    words,
)
from veil.addons.finances.insights import Insights
from veil.addons.finances.ledger import Choice, Ledger
from veil.addons.finances.planning import Planning
from veil.addons.finances.schema import MAX_NAME, MAX_NOTE, MAX_TAG, MAX_TAGS
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import N, day_text, language, t
from veil.core.jobs import Job
from veil.core.sheets.cells import Cell
from veil.core.sheets.reading import Table
from veil.core.sheets.values import ORDERS, day_order, decimal_sign, read_day, read_number
from veil.core.sheets.xlsx_writer import Sheet

FIELDS = ("day", "amount", "out", "in", "payee", "note", "category", "account", "tags", "target", "currency")
# How banks and other programs call their columns. The first one that fits counts.
_NAMES = {
    "day": "date day data dia fecha datum booking transaction",
    "out": "debit withdrawal expense spent saida debito gasto cargo despesa",
    "in": "credit deposit income received entrada credito abono ingreso receita",
    "amount": "amount value sum total valor importe monto quantia betrag",
    "payee": "payee merchant recipient who name beneficiary quem favorecido beneficiario quien title titulo description descricao descripcion historico concepto",
    "note": "note notes memo comment details nota notas observacao observacion comentario",
    "category": "category categoria", "target": "target destination destino", "account": "account conta cuenta", "tags": "tag tags labels etiquetas",
    "currency": "currency moeda moneda divisa",
}  # fmt: skip
SHOWN = 8  # Rows of a table that the page shows.
MAX_MISTAKES = 20
HEADS = (N("Day"), N("Kind"), N("Account"), N("Amount"), N("Currency"), N("Category"), N("Who"), N("Note"), N("Tags"), N("Target account"), N("Arrived"))  # fmt: skip
KINDS = {IN: N("Income"), OUT: N("Expense"), MOVE: N("Transfer")}


# --- Reading ---


def look(tables: Sequence[Table]) -> list[dict[str, Any]]:
    """Say what is in the tables, and guess what each column means."""
    found = []
    for table in tables:
        wide = max(len(row) for row in table.rows)
        titles = next((at for at, row in enumerate(table.rows[:30]) if _is_head(row)), -1)
        head = table.rows[titles] if titles >= 0 else []
        body = table.rows[titles + 1 :]
        columns = _guess(head)
        for name, fits in (("day", lambda cell: read_day(cell) is not None), ("amount", lambda cell: read_number(cell) is not None)):  # fmt: skip
            if not {name, *((IN, OUT) if name == "amount" else ())} & set(columns):
                at = next((at for at in range(wide) if at not in columns.values() and _most(body, at, fits)), None)  # fmt: skip
                columns |= {} if at is None else {name: at}
        days, numbers = _column(body, columns.get("day")), [cell for name in ("amount", "in", "out") for cell in _column(body, columns.get(name))]  # fmt: skip
        found.append(
            {
                "name": table.name, "rows": len(body), "wide": wide, "head": titles, "titles": [cell[:60] for cell in head],
                "sample": [[cell[:60] for cell in row] for row in body[:SHOWN]], "columns": columns,
                "order": day_order(days, "mdy" if language() == "en" else "dmy"), "sign": decimal_sign(numbers),
            }
        )  # fmt: skip
    return found


def _plain(text: str) -> list[str]:
    marks = str.maketrans("áàâãäéèêíóòôõöúüçñ", "aaaaaeeeiooooouucn")
    return "".join(sign if sign.isalnum() else " " for sign in text.casefold().translate(marks)).split()


def _is_head(row: Sequence[str]) -> bool:
    return len(_guess(row)) >= 2


def _guess(head: Sequence[str]) -> dict[str, int]:
    found: dict[str, int] = {}
    for name, known in _NAMES.items():
        for word in known.split():
            at = next((at for at, cell in enumerate(head) if at not in found.values() and word in _plain(cell)), None)  # fmt: skip
            if at is not None:
                found[name] = at
                break
    if "amount" in found:
        return {name: at for name, at in found.items() if name not in {IN, OUT}}
    return found if {IN, OUT} <= found.keys() else {name: at for name, at in found.items() if name not in {IN, OUT}}  # fmt: skip


def _column(rows: Sequence[Sequence[str]], at: int | None) -> list[str]:
    return [] if at is None else [row[at] for row in rows[:2000] if at < len(row) and row[at]]


def _most(rows: Sequence[Sequence[str]], at: int, fits: Callable[[str], bool]) -> bool:
    cells = _column(rows, at)[:50]
    return bool(cells) and sum(map(bool, map(fits, cells))) > len(cells) * 0.8


@dataclass
class Plan:
    """How somebody wants a table to be read."""

    sheet: int
    head: int
    columns: Mapping[str, int]
    order: str
    sign: str
    account: int
    turned: bool  # An expense has no minus, as on the bill of a credit card.
    again: bool  # Also what is there already.

    @classmethod
    def of(cls, data: Mapping[str, Any]) -> Plan:
        columns = data.get("columns")
        if not isinstance(columns, dict) or not set(columns) <= set(FIELDS):
            raise Problem(UNREADABLE)
        chosen = {name: whole(at, 0, 99) for name, at in columns.items() if at is not None}
        if "day" not in chosen or not {"amount", IN, OUT} & set(chosen):
            raise Problem("Choose the columns with the day and the amount.")
        return cls(
            whole(data.get("sheet"), 0, 99), whole(data.get("head"), -1, 99), chosen, one_of(data.get("order"), ORDERS), one_of(data.get("sign"), (".", ",")),
            key(data.get("account")), data.get("turned") is True, data.get("again") is True,
        )  # fmt: skip


@dataclass
class Outcome:
    ready: int = 0
    known: int = 0
    wrong: int = 0
    mistakes: list[dict[str, Any]] = field(default_factory=list)
    accounts: list[str] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)
    sample: list[dict[str, Any]] = field(default_factory=list)
    created: float = 0.0

    def public(self) -> dict[str, Any]:
        return vars(self) | {"accounts": self.accounts[:30], "categories": self.categories[:30]}


class Importer:
    def __init__(self, database: Database, ledger: Ledger) -> None:
        self._database = database
        self._ledger = ledger

    def run(self, job: Job, tables: Sequence[Table], plan: Plan, *, write: bool) -> Outcome:
        """Write all entries of a table or none. Without ``write``, only say what would happen."""
        if plan.sheet >= len(tables):
            raise Problem("This table is not there any more.")
        rows = tables[plan.sheet].rows[plan.head + 1 :]
        outcome = Outcome()
        usual = self._ledger.account(plan.account)
        accounts = {account["name"].casefold(): account for account in self._ledger.accounts()}
        categories = {(one["kind"], one["name"].casefold()): one["id"] for one in self._ledger.categories()}
        known = self._known()
        with self._database.transaction():
            # Nothing else may have the same moment, because it is what takes this import back.
            last = self._database.read("SELECT COALESCE(MAX(created), 0) AS last FROM finances_entries")[0]["last"]  # fmt: skip
            outcome.created = max(self._ledger.now(), last + 0.001)
            for number, row in enumerate(rows):
                if number % 200 == 0:
                    job.check()
                    job.progress(done=number)
                try:
                    entry = self._entry(row, plan, usual, accounts, outcome, write)
                    if entry is None:
                        continue
                    same = _mark(
                        entry["account"], entry["day"], entry["kind"], entry["amount"], entry["payee"]
                    )
                    if known[same] > 0:
                        known[same] -= 1
                        outcome.known += 1
                        if not plan.again:
                            continue
                    category = entry.pop("words")
                    if category and entry["kind"] != MOVE:
                        found = categories.get((entry["kind"], category.casefold()))
                        if found is None:
                            outcome.categories.append(category)
                            found = self._ledger.save_category({"name": category, "kind": entry["kind"], "icon": "tag", "colour": "gray"}) if write else 0  # fmt: skip
                            categories[entry["kind"], category.casefold()] = found
                        entry["category"] = found
                    if len(outcome.sample) < SHOWN:
                        outcome.sample.append({name: entry[name] for name in ("day", "kind", "amount", "payee", "currency")} | {"category": category})  # fmt: skip
                    if write:
                        self._ledger.save(entry, outcome.created)
                    outcome.ready += 1
                except Problem as problem:
                    if problem.status == 507:
                        raise
                    outcome.wrong += 1
                    if len(outcome.mistakes) < MAX_MISTAKES:
                        outcome.mistakes.append({"row": plan.head + 2 + number, "why": str(problem), "text": " · ".join(filter(None, row))[:120]})  # fmt: skip
        return outcome

    def _entry(self, row: Sequence[str], plan: Plan, usual: dict[str, Any], accounts: dict[str, dict[str, Any]], outcome: Outcome, write: bool) -> dict[str, Any] | None:  # fmt: skip
        def cell(name: str) -> str:
            at = plan.columns.get(name)
            return row[at] if at is not None and at < len(row) else ""

        day = read_day(cell("day"), plan.order)
        if day is None:
            raise Problem("The day could not be read.")
        money = self._money(cell, plan)
        if money == 0:
            return None  # Such as the line with the balance.
        currency = cell("currency").upper()
        account = self._account(cell("account"), usual, currency, accounts, outcome, write)
        if currency in CURRENCIES and currency != account["currency"]:
            raise Problem("The currency differs from the one of the account.")
        cents = from_decimal(money, account["currency"])
        entry = {
            "day": day.isoformat(), "account": account["id"], "currency": account["currency"], "kind": IN if cents > 0 else OUT, "amount": abs(cents),
            "payee": line(cell("payee")), "note": words(cell("note"), MAX_NOTE), "words": line(cell("category"), MAX_NAME), "category": None,
            "tags": [tag for one in cell("tags").split(",") if (tag := line(one, MAX_TAG))][:MAX_TAGS],
        }  # fmt: skip
        if name := line(cell("target")):
            target = self._account(name, usual, "", accounts, outcome, write)
            if target["currency"] != account["currency"]:
                raise Problem("Write down transfers between two currencies yourself.")
            entry |= {"kind": MOVE, "target": target["id"]}
        return entry

    def _money(self, cell: Any, plan: Plan) -> Decimal:
        if "amount" in plan.columns:
            number = read_number(cell("amount"), plan.sign)
            if number is None:
                raise Problem("The amount could not be read.")
            return -number if plan.turned else number
        came, went = (read_number(cell(name), plan.sign) or Decimal(0) for name in (IN, OUT))
        if not came and not went and (cell(IN).strip(" -") or cell(OUT).strip(" -")) and not (cell(IN) + cell(OUT)).strip(" -.,0"):  # fmt: skip
            return Decimal(0)
        if not came and not went:
            raise Problem("The amount could not be read.")
        return abs(came) - abs(went)

    def _account(self, name: str, usual: dict[str, Any], currency: str, accounts: dict[str, dict[str, Any]], outcome: Outcome, write: bool) -> dict[str, Any]:  # fmt: skip
        """The account with this name. If there is none, a new one."""
        if not (name := line(name)):
            return usual
        if name.casefold() not in accounts:
            made = {"name": name, "kind": "other", "currency": currency if currency in CURRENCIES else usual["currency"], "start": 0, "colour": "gray"}  # fmt: skip
            outcome.accounts.append(name)
            made["id"] = self._ledger.save_account(made) if write else -len(outcome.accounts)
            accounts[name.casefold()] = made
        return accounts[name.casefold()]

    def _known(self) -> Counter[str]:
        """Every entry that is there already. The parts of a split one count for themselves, too, because that is how they are exported."""
        found = Counter[str]()
        for row in self._database.read("SELECT account, day, kind, amount, payee FROM finances_entries"):
            found[_mark(*row)] += 1
        for row in self._database.read("SELECT e.account, e.day, e.kind, p.amount, e.payee FROM finances_parts p JOIN finances_entries e ON e.id = p.entry"):  # fmt: skip
            found[_mark(*row)] += 1
        return found

    def undo(self, created: object) -> int:
        """Take a whole import back."""
        if not isinstance(created, float | int) or isinstance(created, bool):
            raise Problem(UNREADABLE)
        return self._database.write("DELETE FROM finances_entries WHERE created = ? AND receipt = ''", float(created))  # fmt: skip


def _mark(account: int, day: str, kind: str, money: int, payee: str) -> str:
    return f"{account}|{day}|{kind}|{money}|{searchable(payee)}"


# --- Writing ---


class Exporter:
    def __init__(self, ledger: Ledger, planning: Planning, insights: Insights) -> None:
        self._ledger, self._planning, self._insights = ledger, planning, insights

    def name(self, form: str) -> str:
        return t("Finances until {day}", day=day_text(self._ledger.today(), year=True)) + f".{form}"

    def entries(self, job: Job, choice: Choice) -> Iterator[Sequence[Cell]]:
        """A row for each entry. One that is split has a row for each of its parts, so every sum is right."""
        accounts = {account["id"]: account for account in self._ledger.accounts()}
        categories = {one["id"]: one["name"] for one in self._ledger.categories()}
        yield [t(head) for head in HEADS]
        for number, entry in enumerate(self._ledger.each(choice)):
            if number % 200 == 0:
                job.check()
                job.progress(done=number)
            account = accounts[entry["account"]]
            target = accounts.get(entry["target"]) if entry["target"] else None
            for part in entry["parts"] or [entry]:
                money = part["amount"] if entry["kind"] == IN else -part["amount"]
                yield [
                    read_day(entry["day"]), t(KINDS[entry["kind"]]), account["name"], as_decimal(money, account["currency"]), account["currency"],
                    categories.get(part["category"], ""), entry["payee"], part["note"] or entry["note"], ", ".join(entry["tags"]),
                    target["name"] if target else "", as_decimal(entry["arrived"], target["currency"]) if target else None,
                ]  # fmt: skip

    def sheets(self, job: Job, choice: Choice) -> list[Sheet]:
        """Everything for a program like Excel, a table for each kind of thing."""
        names = {one["id"]: one["name"] for one in self._ledger.categories()}
        accounts: list[Sequence[Cell]] = [[t("Account"), t("Balance"), t("Currency")]]
        accounts += [[one["name"], as_decimal(one["balance"], one["currency"]), one["currency"]] for one in self._ledger.accounts()]  # fmt: skip
        budgets: list[Sequence[Cell]] = [[t("Budget"), t("Planned"), t("Spent"), t("Currency"), t("From"), t("Until")]]  # fmt: skip
        budgets += [
            [one["name"] or names.get(one["category"], t("All expenses")), as_decimal(one["amount"], one["currency"]), as_decimal(one["spent"], one["currency"]),
             one["currency"], read_day(one["first"]), read_day(one["last"])]
            for one in self._planning.budgets()
        ]  # fmt: skip
        months: list[Sequence[Cell]] = [[t("Month"), t("Income"), t("Expenses"), t("Currency")]]
        for currency in self._insights.currencies():
            months += [[one["month"], as_decimal(one["in"], currency), as_decimal(one["out"], currency), currency] for one in self._insights.cashflow(currency)]  # fmt: skip
        return [
            Sheet(t("Entries"), self.entries(job, choice), (12, 11, 20, 13, 9, 20, 26, 30, 18, 18, 12)), Sheet(t("Accounts"), accounts, (24, 14, 9)),
            Sheet(t("Budgets"), budgets, (24, 13, 13, 9, 12, 12)), Sheet(t("Months"), months, (12, 13, 13, 9)),
        ]  # fmt: skip
