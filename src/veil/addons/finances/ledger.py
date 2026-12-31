# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Accounts, categories and entries. An entry is money that came in, went out or moved between two accounts."""

from __future__ import annotations

import time
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from veil.addons.finances.checked import (
    COLOURS,
    CURRENCIES,
    IN,
    MOVE,
    OUT,
    amount,
    day_of,
    key,
    line,
    one_of,
    searchable,
    words,
)
from veil.addons.finances.schema import (
    MAX_ACCOUNTS,
    MAX_AMOUNT,
    MAX_CATEGORIES,
    MAX_ENTRIES,
    MAX_NOTE,
    MAX_PARTS,
    MAX_TAG,
    MAX_TAGS,
)
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import N, number_text, t

ACCOUNTS = ("checking", "savings", "cash", "card", "wallet", "invest", "other")
PAGE = 100
MAX_PAGE = 200
MAX_WORDS = 8
ICONS = (
    "tag", "shopping-cart", "utensils", "house", "car", "heart-pulse", "gift", "music", "book-open", "smartphone", "plane", "wallet",
    "graduation-cap", "shirt", "paw-print", "baby", "wrench", "lightbulb", "coffee", "piggy-bank", "briefcase", "banknote", "ticket", "dumbbell",
)  # fmt: skip
# The first ones, which everybody can change. The name is a text of Veil until somebody writes an own one.
FIRST = (
    (N("Groceries"), OUT, "shopping-cart", "green"), (N("Eating out"), OUT, "utensils", "orange"), (N("Housing"), OUT, "house", "blue"),
    (N("Bills and services"), OUT, "lightbulb", "yellow"), (N("Transport"), OUT, "car", "teal"), (N("Health"), OUT, "heart-pulse", "red"),
    (N("Free time"), OUT, "ticket", "purple"), (N("Clothes"), OUT, "shirt", "pink"), (N("Education"), OUT, "graduation-cap", "blue"),
    (N("Gifts"), OUT, "gift", "pink"), (N("Other expenses"), OUT, "tag", "gray"), (N("Salary"), IN, "briefcase", "green"),
    (N("Interest"), IN, "piggy-bank", "teal"), (N("Other income"), IN, "banknote", "gray"),
)  # fmt: skip
# Every entry that counts as income or expense, one row for each of its parts. Money that only moves is neither.
LINES = (
    "(SELECT e.id, e.day, e.kind, e.account, a.currency, e.category, e.amount FROM finances_entries e JOIN finances_accounts a ON a.id = e.account"
    " WHERE e.kind != 'move' AND NOT EXISTS (SELECT 1 FROM finances_parts p WHERE p.entry = e.id)"
    " UNION ALL SELECT e.id, e.day, e.kind, e.account, a.currency, p.category, p.amount FROM finances_parts p"
    " JOIN finances_entries e ON e.id = p.entry JOIN finances_accounts a ON a.id = e.account)"
)


@dataclass(frozen=True)
class Choice:
    """Which entries to show. Empty values choose all."""

    account: int = 0
    category: int = 0  # -1 chooses those without one.
    kind: str = ""
    first: str = ""
    last: str = ""
    tag: str = ""
    search: str = ""


class Ledger:
    """All methods may be called by any thread."""

    def __init__(self, database: Database, clock: Callable[[], float] = time.time) -> None:
        self._database = database
        self._clock = clock

    def now(self) -> float:
        return self._clock()

    def today(self) -> date:
        return datetime.fromtimestamp(self._clock()).date()

    # --- Accounts ---

    def balances(self, until: str) -> dict[int, int]:
        """What is on every account at the end of a day."""
        found: dict[int, int] = defaultdict(int)
        for row in self._database.read("SELECT id, start FROM finances_accounts"):
            found[row["id"]] = row["start"]
        rows = self._database.read(
            "SELECT account, SUM(CASE kind WHEN 'in' THEN amount ELSE -amount END) AS more FROM finances_entries WHERE day <= ? GROUP BY account"
            " UNION ALL SELECT target, SUM(arrived) FROM finances_entries WHERE kind = 'move' AND day <= ? GROUP BY target",
            until, until,
        )  # fmt: skip
        for row in rows:
            found[row[0]] += row[1]
        return dict(found)

    def accounts(self) -> list[dict[str, Any]]:
        """Those in use first. Entries of days to come do not count yet."""
        balances = self.balances(self.today().isoformat())
        return [
            {**dict(row), "archived": bool(row["archived"]), "balance": balances[row["id"]]}
            for row in self._database.read("SELECT id, name, kind, currency, start, colour, archived, version FROM finances_accounts ORDER BY archived, id")
        ]  # fmt: skip

    def account(self, account: object) -> dict[str, Any]:
        rows = self._database.read("SELECT * FROM finances_accounts WHERE id = ?", key(account))
        if not rows:
            raise Problem("This account is no longer available.", status=404, code="gone")
        return dict(rows[0])

    def save_account(self, data: dict[str, Any]) -> int:
        name = line(data.get("name"), wanted=N("Give the account a name."))
        kind, colour = one_of(data.get("kind"), ACCOUNTS), one_of(data.get("colour"), COLOURS)
        start = amount(data.get("start"), -MAX_AMOUNT)
        currency = one_of(data.get("currency"), CURRENCIES)
        with self._database.transaction():
            if data.get("id") is None:
                if self._count("finances_accounts") >= MAX_ACCOUNTS:
                    raise Problem(t("Finances holds up to {most} accounts.", most=MAX_ACCOUNTS), status=507)
                self._first_categories()
                rows = self._database.read(
                    "INSERT INTO finances_accounts (name, kind, currency, start, colour, created) VALUES (?, ?, ?, ?, ?, ?) RETURNING id",
                    name, kind, currency, start, colour, self._clock(),
                )  # fmt: skip
                return int(rows[0]["id"])
            old = self.account(data["id"])
            same(old, data)
            if currency != old["currency"] and self._used(old["id"]):
                raise Problem("This account has entries already, so its currency stays. Make a new account for another one.")  # fmt: skip
            self._database.write(
                "UPDATE finances_accounts SET name = ?, kind = ?, currency = ?, start = ?, colour = ?, archived = ?, version = version + 1 WHERE id = ?",
                name, kind, currency, start, colour, data.get("archived") is True, old["id"],
            )  # fmt: skip
            return int(old["id"])

    def _used(self, account: int) -> bool:
        return bool(
            self._database.read(
                "SELECT 1 FROM finances_entries WHERE account = ? OR target = ? UNION SELECT 1 FROM finances_bills WHERE account = ? LIMIT 1",
                account, account, account,
            )
        )  # fmt: skip

    def remove_account(self, account: object) -> None:
        """Everything on it goes, too. The page has asked before."""
        self._database.write("DELETE FROM finances_accounts WHERE id = ?", self.account(account)["id"])

    # --- Categories ---

    def _first_categories(self) -> None:
        """They come with the first account, so that opening Finances alone writes nothing."""
        if not self._count("finances_accounts") and not self._count("finances_categories"):
            for name, kind, icon, colour in FIRST:
                self._database.write("INSERT INTO finances_categories (name, kind, icon, colour, own) VALUES (?, ?, ?, ?, 0)", name, kind, icon, colour)  # fmt: skip

    def categories(self) -> list[dict[str, Any]]:
        rows = self._database.read("SELECT * FROM finances_categories ORDER BY kind DESC, id")
        return [{"id": row["id"], "name": row["name"] if row["own"] else t(row["name"]), "kind": row["kind"], "icon": row["icon"], "colour": row["colour"]} for row in rows]  # fmt: skip

    def save_category(self, data: dict[str, Any]) -> int:
        name, kind = line(data.get("name"), wanted=N("Give the category a name.")), one_of(data.get("kind"), (IN, OUT))  # fmt: skip
        icon, colour = one_of(data.get("icon"), ICONS), one_of(data.get("colour"), COLOURS)
        with self._database.transaction():
            old = next((row for row in self.categories() if row["id"] == key(data.get("id"))), None)
            if data.get("id") is not None and old is None:
                raise Problem("This category is no longer available.", status=404, code="gone")
            if any(row["name"].casefold() == name.casefold() and row["kind"] == kind and row is not old for row in self.categories()):  # fmt: skip
                raise Problem("There is a category with this name already.")
            if old:
                own = name != old["name"]
                self._database.write(f"UPDATE finances_categories SET {'name = ?, own = 1' if own else 'id = id'}, icon = ?, colour = ? WHERE id = ?", *([name] if own else []), icon, colour, old["id"])  # fmt: skip  # noqa: S608
                return int(old["id"])
            if self._count("finances_categories") >= MAX_CATEGORIES:
                raise Problem(t("Finances holds up to {most} categories.", most=MAX_CATEGORIES), status=507)
            rows = self._database.read("INSERT INTO finances_categories (name, kind, icon, colour) VALUES (?, ?, ?, ?) RETURNING id", name, kind, icon, colour)  # fmt: skip
            return int(rows[0]["id"])

    def remove_category(self, category: object) -> None:
        """Its entries stay, without a category."""
        if not self._database.write("DELETE FROM finances_categories WHERE id = ?", key(category)):
            raise Problem("This category is no longer available.", status=404, code="gone")

    def known_category(self, value: object, kind: str) -> int | None:
        if value is None:
            return None
        rows = self._database.read("SELECT id FROM finances_categories WHERE id = ? AND kind = ?", key(value), kind)  # fmt: skip
        if not rows:
            raise Problem("This category is no longer available.", status=404, code="gone")
        return int(rows[0]["id"])

    # --- Entries ---

    def entry(self, entry: object) -> dict[str, Any]:
        rows = self._database.read(f"{_ENTRY} WHERE e.id = ?", key(entry))
        if not rows:
            raise Problem("This entry is no longer available.", status=404, code="gone")
        return self._described(rows)[0]

    def _described(self, rows: Sequence[Any]) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = [
            {name: row[name] for name in _SHOWN} | {"parts": [], "tags": []} for row in rows
        ]
        for at in range(0, len(found), 500):
            chosen = {one["id"]: one for one in found[at : at + 500]}
            marks = ", ".join("?" * len(chosen))
            for row in self._database.read(f"SELECT * FROM finances_parts WHERE entry IN ({marks}) ORDER BY entry, position", *chosen):  # fmt: skip  # noqa: S608
                chosen[row["entry"]]["parts"].append({"category": row["category"], "amount": row["amount"], "note": row["note"]})  # fmt: skip
            for row in self._database.read(f"SELECT entry, tag FROM finances_tags WHERE entry IN ({marks}) ORDER BY tag", *chosen):  # fmt: skip  # noqa: S608
                chosen[row["entry"]]["tags"].append(row["tag"])
        return found

    def save(self, data: dict[str, Any], created: float | None = None) -> int:
        """Write an entry, or change one completely. All entries of one import have the same ``created``."""
        kind, day = one_of(data.get("kind"), (IN, OUT, MOVE)), day_of(data.get("day")).isoformat()
        payee, note = line(data.get("payee")), words(data.get("note"), MAX_NOTE)
        money, tags = amount(data.get("amount")), _tags(data.get("tags"))
        with self._database.transaction():
            account = self.account(data.get("account"))
            target, arrived = None, 0
            if kind == MOVE:
                other = self.account(data.get("target"))
                if other["id"] == account["id"]:
                    raise Problem("Choose two different accounts.")
                target = other["id"]
                arrived = money if other["currency"] == account["currency"] else amount(data.get("arrived"))
            parts = [] if kind == MOVE else self._parts(data.get("parts"), kind, money)
            category = None if parts or kind == MOVE else self.known_category(data.get("category"), kind)
            values = (day, kind, account["id"], money, target, arrived, category, payee, note, searchable(payee, note, *tags, *(part[2] for part in parts)))  # fmt: skip
            if data.get("id") is None:
                if self._count("finances_entries") >= MAX_ENTRIES:
                    raise Problem(t("Finances holds up to {most} entries. Export and delete old ones first.", most=number_text(MAX_ENTRIES)), status=507)  # fmt: skip
                rows = self._database.read(
                    "INSERT INTO finances_entries (day, kind, account, amount, target, arrived, category, payee, note, search, created)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
                    *values, self._clock() if created is None else created,
                )  # fmt: skip
                entry = int(rows[0]["id"])
            else:
                old = self.entry(data["id"])
                same(old, data)
                entry = old["id"]
                self._database.write(
                    "UPDATE finances_entries SET day = ?, kind = ?, account = ?, amount = ?, target = ?, arrived = ?, category = ?, payee = ?,"
                    " note = ?, search = ?, version = version + 1 WHERE id = ?",
                    *values, entry,
                )  # fmt: skip
                self._database.write("DELETE FROM finances_parts WHERE entry = ?", entry)
                self._database.write("DELETE FROM finances_tags WHERE entry = ?", entry)
            for position, part in enumerate(parts):
                self._database.write(
                    "INSERT INTO finances_parts VALUES (?, ?, ?, ?, ?)", entry, position, *part
                )
            for tag in tags:
                self._database.write("INSERT INTO finances_tags VALUES (?, ?)", entry, tag)
        return entry

    def _parts(self, given: object, kind: str, money: int) -> list[tuple[int | None, int, str]]:
        """What an entry is made of, such as groceries and a gift on one receipt. Together, they are the whole amount."""
        if not given:
            return []
        if not isinstance(given, list) or len(given) > MAX_PARTS or not all(isinstance(part, dict) for part in given):  # fmt: skip
            raise Problem(t("An entry can have up to {most} parts.", most=MAX_PARTS))
        parts = [(self.known_category(part.get("category"), kind), amount(part.get("amount")), line(part.get("note"))) for part in given]  # fmt: skip
        if sum(part[1] for part in parts) != money:
            raise Problem("The parts do not add up to the whole amount.")
        return parts if len(parts) > 1 else []

    def remove(self, entry: object) -> str:
        """Delete an entry, and return the name of its receipt."""
        old = self.entry(entry)
        self._database.write("DELETE FROM finances_entries WHERE id = ?", old["id"])
        return str(old["receipt"])

    def set_receipt(self, entry: object, name: str) -> str:
        """Give an entry another photo, and return the one before."""
        old = self.entry(entry)
        self._database.write("UPDATE finances_entries SET receipt = ?, version = version + 1 WHERE id = ?", name, old["id"])  # fmt: skip
        return str(old["receipt"])

    def receipts(self) -> set[str]:
        return {row["receipt"] for row in self._database.read("SELECT receipt FROM finances_entries WHERE receipt != ''")}  # fmt: skip

    # --- Finding ---

    def _where(self, choice: Choice) -> tuple[str, list[Any]]:
        tests, values = ["1"], list[Any]()
        for condition, value in (("e.day >= ?", choice.first), ("e.day <= ?", choice.last), ("e.kind = ?", choice.kind)):  # fmt: skip
            if value:
                tests.append(condition)
                values.append(value)
        if choice.account:
            tests.append("(e.account = ? OR e.target = ?)")
            values += [choice.account] * 2
        if choice.category == -1:
            tests.append("e.kind != 'move' AND (e.category IS NULL AND NOT EXISTS (SELECT 1 FROM finances_parts p WHERE p.entry = e.id) OR EXISTS (SELECT 1 FROM finances_parts p WHERE p.entry = e.id AND p.category IS NULL))")  # fmt: skip
        elif choice.category:
            tests.append("(e.category = ? OR EXISTS (SELECT 1 FROM finances_parts p WHERE p.entry = e.id AND p.category = ?))")  # fmt: skip
            values += [choice.category] * 2
        if choice.tag:
            tests.append("EXISTS (SELECT 1 FROM finances_tags g WHERE g.entry = e.id AND g.tag = ?)")
            values.append(choice.tag)
        for word in searchable(choice.search).split()[:MAX_WORDS]:
            tests.append("instr(e.search, ?) > 0")
            values.append(word)
        return " AND ".join(tests), values

    def find(self, choice: Choice, start: int = 0, limit: int = PAGE) -> dict[str, Any]:
        """The entries, the newest first, and what they come to in each currency."""
        where, values = self._where(choice)
        rows = self._database.read(f"{_ENTRY} WHERE {where} ORDER BY e.day DESC, e.id DESC LIMIT ? OFFSET ?", *values, min(max(limit, 1), MAX_PAGE), max(0, start))  # fmt: skip
        sums = self._database.read(
            f"SELECT a.currency, COUNT(*) AS n, SUM(CASE e.kind WHEN 'in' THEN e.amount ELSE 0 END) AS came, SUM(CASE e.kind WHEN 'out' THEN e.amount ELSE 0 END) AS went"  # noqa: S608
            f" FROM finances_entries e JOIN finances_accounts a ON a.id = e.account WHERE {where} GROUP BY a.currency ORDER BY n DESC",
            *values,
        )  # fmt: skip
        return {"entries": self._described(rows), "count": sum(row["n"] for row in sums), "sums": [{"currency": row["currency"], "in": row["came"], "out": row["went"]} for row in sums]}  # fmt: skip

    def each(self, choice: Choice) -> Iterable[dict[str, Any]]:
        """All of them, the oldest first, in parts. New ones that are written meanwhile disturb nothing."""
        where, values = self._where(choice)
        day, last = "", 0
        while True:
            rows = self._database.read(f"{_ENTRY} WHERE {where} AND (e.day, e.id) > (?, ?) ORDER BY e.day, e.id LIMIT 500", *values, day, last)  # fmt: skip
            if not rows:
                return
            yield from self._described(rows)
            day, last = rows[-1]["day"], rows[-1]["id"]

    def tags(self) -> list[str]:
        return [row["tag"] for row in self._database.read("SELECT tag, COUNT(*) AS n FROM finances_tags GROUP BY tag ORDER BY n DESC, tag LIMIT 200")]  # fmt: skip

    def payees(self) -> list[dict[str, Any]]:
        """Names from the last months with what was chosen for them, so that nobody types them twice."""
        rows = self._database.read(
            "SELECT payee, kind, category, MAX(id) AS newest FROM finances_entries WHERE payee != '' AND kind != 'move' GROUP BY payee, kind ORDER BY newest DESC LIMIT 300"
        )
        return [{"payee": row["payee"], "kind": row["kind"], "category": row["category"]} for row in rows]

    def _count(self, table: str) -> int:
        return int(self._database.read(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"])  # noqa: S608 - names of our own tables


_SHOWN = ("id", "day", "kind", "account", "amount", "target", "arrived", "category", "payee", "note", "receipt", "version", "currency")  # fmt: skip
_ENTRY = "SELECT e.*, a.currency FROM finances_entries e JOIN finances_accounts a ON a.id = e.account"


def same(old: dict[str, Any], data: dict[str, Any]) -> None:
    if data.get("version") != old["version"]:
        raise Problem("This was changed on another device. Look at it again first.", status=409, code="changed")  # fmt: skip


def _tags(given: object) -> list[str]:
    if given is None:
        return []
    if not isinstance(given, list) or len(given) > MAX_TAGS:
        raise Problem(t("An entry can have up to {most} tags.", most=MAX_TAGS))
    return sorted({tag for one in given if (tag := line(one, MAX_TAG).casefold())})
