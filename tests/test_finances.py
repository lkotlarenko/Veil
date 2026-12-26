# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finances: accounts, entries, plans, other programs, and what others learn about it."""

from __future__ import annotations

import csv
import io
import re
import zipfile
from collections.abc import Callable, Iterator
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from tests.conftest import Serve
from tests.helpers import PASSWORD, Browser, finish
from tests.household import invite
from tests.test_inputs import upload
from veil.addons.finances.addon import FinancesAddon
from veil.addons.finances.checked import money_text
from veil.addons.finances.planning import due_days, nth_day
from veil.app import Application
from veil.core.finding import Query
from veil.core.folders import Folders
from veil.core.i18n import speaking
from veil.core.notifications.notes import Note, Reminder

API = "/api/addons/finances"


class Clock:
    def __init__(self) -> None:
        self.at = datetime(2026, 3, 9, 12, 0)

    def __call__(self) -> float:
        return self.at.timestamp()


class Purse:
    """One person with Finances open."""

    def __init__(self, app: Application, browser: Browser, clock: Clock) -> None:
        self.app, self.browser, self.clock = app, browser, clock
        addon = app.addons.addons["finances"]
        assert isinstance(addon, FinancesAddon)
        self.addon = addon
        self.notes: list[Note] = []
        addon.context.notify = lambda note: self.notes.append(note) or True  # type: ignore[method-assign, func-returns-value]

    def post(self, path: str, status: int = 200, /, **data: Any) -> Any:
        reply = self.browser.post(f"{API}/{path}", data)
        assert reply.status == status, reply.json
        return reply.json

    def get(self, path: str, status: int = 200) -> Any:
        reply = self.browser.get(f"{API}/{path}")
        assert reply.status == status, reply.json
        return reply.json

    def account(self, name: str = "Bank", currency: str = "EUR", start: int = 0) -> int:
        return int(self.post("account/save", name=name, kind="checking", currency=currency, start=start, colour="blue")["id"])  # fmt: skip

    def category(self, name: str) -> int:
        return int(next(one["id"] for one in self.get("basics")["categories"] if one["name"] == name))

    def spend(self, account: int, amount: int, day: str = "2026-03-09", **more: Any) -> Any:
        return self.post("save", **{"kind": "out", "account": account, "amount": amount, "day": day, **more})["entry"]  # fmt: skip

    def balance(self, account: int) -> int:
        return next(int(one["balance"]) for one in self.get("basics")["accounts"] if one["id"] == account)

    def bill(self, account: int, **more: Any) -> int:
        usual = {"name": "Rent", "kind": "out", "amount": 90000, "account": account, "every": 1, "unit": "month", "first": "2026-03-31", "before": 3}  # fmt: skip
        return int(self.post("bill/save", **{**usual, **more})["id"])

    def run(self, path: str, **data: Any) -> Any:
        job = finish(self.app.jobs, self.post(path, **data)["job"]["id"])
        assert job.state == "succeeded", job.error
        return job

    def put(self, name: str, data: bytes) -> str:
        return str(upload(self.browser, name, data).json["file"]["ref"])

    def bring(self, account: int, ref: str, *, write: bool = True, **more: Any) -> Any:
        (sheet, *_) = self.run("import/look", file=ref).result["sheets"]
        chosen = {name: sheet[name] for name in ("head", "columns", "order", "sign")}
        return self.run("import/run", **{"file": ref, "sheet": 0, "account": account, "write": write, **chosen, **more}).result  # fmt: skip


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def app(folders: Folders, clock: Clock, monkeypatch: pytest.MonkeyPatch) -> Iterator[Application]:
    usual = FinancesAddon.__init__
    monkeypatch.setattr(FinancesAddon, "__init__", lambda self, context: usual(self, context, clock))
    found = Application(folders, addons=[FinancesAddon], announce=lambda code: None)
    found.owner.set(PASSWORD)
    yield found
    found.close()


@pytest.fixture
def purse(app: Application, serve: Serve, clock: Clock) -> Purse:
    browser = serve(app)
    browser.login()
    return Purse(app, browser, clock)


# --- Entries ---


def test_opening_it_writes_nothing(purse: Purse) -> None:
    assert purse.get("basics")["categories"] == [] == purse.get("overview")["accounts"]
    assert purse.addon.context.database.read("SELECT * FROM finances_categories") == []
    purse.account()
    first = purse.get("basics")["categories"]
    assert {"Groceries", "Salary"} < {one["name"] for one in first}
    for one in first:
        purse.post("category/remove", id=one["id"])
    purse.account("Cash")
    assert purse.get("basics")["categories"] == [], "Whoever wants none does not get them back."


def test_money_comes_goes_and_moves(purse: Purse) -> None:
    bank, cash, abroad = purse.account(start=10000), purse.account("Cash"), purse.account("Trip", "JPY")
    purse.spend(bank, 1250, payee="  Corner\tshop ", category=purse.category("Groceries"), tags=["Food", "food", " "])  # fmt: skip
    purse.spend(bank, 5000, kind="in")
    purse.spend(bank, 2000, kind="move", target=cash)
    purse.spend(bank, 1000, kind="move", target=abroad, arrived=1630)
    purse.spend(bank, 700, day="2026-03-10")
    assert [purse.balance(one) for one in (bank, cash, abroad)] == [10750, 2000, 1630], "tomorrow does not count yet"  # fmt: skip
    found = purse.get("entries")
    assert found["count"] == 5 and found["sums"] == [{"currency": "EUR", "in": 5000, "out": 1950}]
    (shop,) = purse.get("entries?search=corner%20SHOP")["entries"]
    assert (shop["payee"], shop["tags"]) == ("Corner shop", ["food"])
    assert purse.get("entries?tag=food")["count"] == purse.get(f"entries?category={shop['category']}")["count"] == 1  # fmt: skip
    assert purse.get("entries?category=-1")["count"] == 2 and purse.get(f"entries?account={cash}")["count"] == 1  # fmt: skip
    assert purse.get("entries?first=2026-03-10")["count"] == 1 and purse.get("entries?kind=move")["count"] == 2  # fmt: skip


def test_an_entry_can_have_parts(purse: Purse) -> None:
    bank, food, gifts = purse.account(), purse.category("Groceries"), purse.category("Gifts")
    parts = [{"category": food, "amount": 700}, {"category": gifts, "amount": 300, "note": "For Ana"}]
    purse.post("save", 400, kind="out", account=bank, amount=1001, day="2026-03-09", parts=parts)
    entry = purse.spend(bank, 1000, parts=parts)
    assert [one["amount"] for one in entry["parts"]] == [700, 300] and entry["category"] is None
    assert purse.get("entries?search=ana")["count"] == 1
    shown = purse.get("insights")["shown"]
    assert [(one["category"], one["amount"]) for one in shown["out"]] == [(food, 700), (gifts, 300)]
    changed = purse.post("save", **{**entry, "parts": [], "category": food})["entry"]
    assert changed["parts"] == [] and purse.balance(bank) == -1000


def test_two_devices_never_overwrite_each_other(purse: Purse) -> None:
    entry = purse.spend(purse.account(), 100)
    purse.post("save", **{**entry, "amount": 200})
    purse.post("save", 409, **{**entry, "amount": 300})


@pytest.mark.parametrize("wrong", [
    {"amount": 0}, {"amount": -5}, {"amount": 1.5}, {"amount": True}, {"amount": 10**15}, {"amount": "5"}, {"day": "2026-02-30"}, {"day": 7}, {"day": "0001-01-01"},
    {"kind": "x"}, {"tags": "x"}, {"tags": ["x"] * 11}, {"parts": "x"}, {"parts": [1]}, {"parts": [{"amount": 50}] * 51}, {"kind": "move"},
])  # fmt: skip
def test_strange_entries_are_refused(purse: Purse, wrong: dict[str, Any]) -> None:
    bank = purse.account()
    status = 404 if wrong == {"kind": "move"} else 400
    purse.post("save", status, **{"kind": "out", "account": bank, "amount": 100, "day": "2026-03-09", **wrong})  # fmt: skip
    purse.post("save", 404, kind="out", account=bank, amount=1, day="2026-03-09", category=purse.category("Salary"))  # fmt: skip
    assert purse.get("entries")["count"] == 0


def test_accounts_and_categories_are_kept_in_order(purse: Purse) -> None:
    bank = purse.account()
    purse.spend(bank, 100, category=purse.category("Gifts"))
    same = {"name": "Bank", "kind": "savings", "start": 0, "colour": "red"}
    purse.post("account/save", 400, id=bank, version=1, currency="USD", **same)
    purse.post("account/save", id=bank, version=1, currency="EUR", archived=True, **same)
    purse.post("category/save", 400, name="gifts", kind="out", icon="tag", colour="red")
    purse.post("category/save", 400, name="Pets", kind="out", icon="skull", colour="red")
    assert purse.post("category/save", name="Pets", kind="out", icon="tag", colour="red")["id"]
    purse.post("category/remove", id=purse.category("Gifts"))
    assert purse.get("entries")["entries"][0]["category"] is None
    purse.post("account/remove", id=bank)
    assert purse.get("entries")["count"] == 0


def test_a_receipt_stays_with_its_entry(purse: Purse) -> None:
    bank = purse.account()
    entry = purse.spend(bank, 100)
    picture = io.BytesIO()
    Image.new("RGB", (2400, 900), "teal").save(picture, "JPEG", exif=b"Exif\0\0SECRET")
    names = [purse.post("receipt", id=entry["id"], file=purse.put("bill.jpg", picture.getvalue()))["entry"]["receipt"] for _ in range(2)]  # fmt: skip
    folder = purse.addon.context.storage / "receipts"
    assert [file.stem for file in folder.iterdir()] == names[1:]
    shown = purse.browser.get(f"{API}/receipt/{names[1]}")
    assert shown.body[8:12] == b"WEBP" and b"SECRET" not in shown.body
    purse.get(f"receipt/{names[0]}", 404)
    purse.post("account/remove", id=bank)
    assert list(folder.iterdir()) == []


# --- Plans ---


def test_a_bill_of_the_last_day_stays_there() -> None:
    first = date(2026, 1, 31)
    assert [nth_day(first, "month", 1, at).day for at in range(4)] == [31, 28, 31, 30]
    bill = {"first": "2024-02-29", "last": "", "every": 1, "unit": "year"}
    assert list(due_days(bill, date(2025, 1, 1), date(2028, 12, 31))) == [date(2025, 2, 28), date(2026, 2, 28), date(2027, 2, 28), date(2028, 2, 29)]  # fmt: skip


@pytest.mark.parametrize("unit", ["day", "week", "month", "year"])
@pytest.mark.parametrize("every", [1, 2, 5, 13])
def test_due_days_skip_nothing_however_long_ago_they_began(unit: str, every: int) -> None:
    bill = {"first": "1990-01-31", "last": "2026-06-30", "every": every, "unit": unit}
    everything = [nth_day(date(1990, 1, 31), unit, every, at) for at in range(14000)] if unit == "day" else [nth_day(date(1990, 1, 31), unit, every, at) for at in range(600 if unit != "week" else 2000) if unit != "year" or at * every < 200]  # fmt: skip
    start, end = date(2025, 5, 5), date(2030, 1, 1)
    assert list(due_days(bill, start, end)) == [
        day for day in everything if start <= day <= date(2026, 6, 30)
    ]


def test_a_bill_is_paid_left_out_and_open_again(purse: Purse) -> None:
    bank = purse.account()
    rent = purse.bill(bank)
    assert [one["day"] for one in purse.get("plans")["coming"]] == ["2026-03-31"]
    entry = purse.post("bill/pay", bill=rent, day="2026-03-31", on="2026-03-30", amount=91000)["entry"]
    assert (entry["day"], entry["amount"], entry["payee"]) == ("2026-03-30", 91000, "Rent")
    purse.post("bill/pay", 409, bill=rent, day="2026-03-31")
    purse.post("bill/pay", 400, bill=rent, day="2026-03-30")
    assert purse.get("plans")["bills"][0]["next"] == "2026-04-30"
    purse.post("remove", id=entry["id"])
    assert purse.get("plans")["bills"][0]["next"] == "2026-03-31", "without the entry, it is not paid"
    purse.post("bill/skip", bill=rent, day="2026-03-31")
    assert purse.get("plans")["bills"][0]["next"] == "2026-04-30" and purse.balance(bank) == 0
    old = purse.bill(bank, name="Old", first="2020-01-15")
    assert next(one for one in purse.get("plans")["bills"] if one["id"] == old)["next"] == "2026-03-15", "nobody is asked about years ago"  # fmt: skip


def test_reminders_about_bills(purse: Purse, monkeypatch: pytest.MonkeyPatch) -> None:
    planned: list[Reminder] = []
    monkeypatch.setattr(purse.addon.context, "remind", lambda one: bool(planned.append(one)) or True)  # type: ignore[func-returns-value]
    bank = purse.account()
    purse.bill(bank, name="Silent", before=-1, first="2026-03-10")
    daily = purse.bill(bank, name="Paper", unit="day", first="2026-01-01", before=0)
    purse.post("bill/remove", id=daily)
    rent = purse.bill(bank)
    assert datetime.fromtimestamp(planned[-1].at) == datetime(2026, 3, 28, 9, 0)
    purse.clock.at = datetime(2026, 3, 28, 9, 0, 5)
    note = purse.addon.reminder_due(planned[-1])
    assert note and note.text == "Due on March 31." and "Rent" not in note.title + note.text and "Rent (€900.00)" in note.private  # fmt: skip
    assert datetime.fromtimestamp(planned[-1].at) == datetime(2026, 4, 27, 9, 0)
    purse.addon.note_action(note.key, "paid")
    (entry,) = purse.get("entries")["entries"]
    assert (entry["day"], entry["amount"]) == ("2026-03-28", 90000)
    assert purse.addon.reminder_due(Reminder("bill", "", key="next", at=datetime(2026, 3, 28, 9).timestamp())) is None  # fmt: skip
    # The computer was off when two of them came up.
    purse.bill(bank, name="Water", first="2026-04-30")
    purse.clock.at = datetime(2026, 4, 29)
    note = purse.addon.reminder_due(Reminder("bill", "", key="next", at=datetime(2026, 4, 27, 9).timestamp()))  # fmt: skip
    assert note and note.text == "2 bills are due soon." and note.actions == Note("bill", "").actions
    assert rent


def test_a_daily_bill_that_nobody_answered_still_reminds(purse: Purse, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    planned: list[Reminder] = []
    monkeypatch.setattr(purse.addon.context, "remind", lambda one: bool(planned.append(one)) or True)  # type: ignore[func-returns-value]
    purse.bill(purse.account(), unit="day", first="2026-03-09", before=0)
    purse.clock.at += timedelta(days=200)
    purse.addon.plan_reminders(purse.clock())
    assert datetime.fromtimestamp(planned[-1].at).date() == purse.clock.at.date() + timedelta(days=1)


def test_a_budget_warns_once(purse: Purse) -> None:
    bank, food = purse.account(), purse.category("Groceries")
    budget = purse.post("budget/save", name="", category=food, currency="EUR", amount=1000, period="month")["id"]  # fmt: skip
    purse.post("budget/save", name="All", category=None, currency="EUR", amount=99000, period="year")
    purse.spend(bank, 900, category=food)
    purse.spend(bank, 5000, day="2026-02-28", category=food)
    everything, groceries = purse.get("plans")["budgets"]
    assert (everything["spent"], groceries["spent"], groceries["days_left"]) == (5900, 900, 22)
    assert purse.notes == []
    for _ in range(2):
        purse.spend(bank, 200, category=food)
    (note,) = purse.notes
    assert "1" not in note.title + note.text and note.private == "Groceries: €1.00 more than planned"
    purse.clock.at = datetime(2026, 4, 2)
    purse.spend(bank, 1001, day="2026-04-01", category=food)
    assert len(purse.notes) == 2
    purse.post("budget/remove", id=budget)


def test_goals_and_debts(purse: Purse) -> None:
    bank = purse.account(start=5000)
    trip = purse.post("goal/save", name="Trip", currency="EUR", target=10000, colour="teal", day="2026-12-01")["id"]  # fmt: skip
    purse.post("goal/add", id=trip, amount=2500)
    purse.post("goal/add", 400, id=trip, amount=-2501)
    follows = purse.post("goal/save", name="Cushion", account=bank, target=10000, colour="red")["id"]
    purse.post("goal/add", 400, id=follows, amount=1)
    assert {one["name"]: one["saved"] for one in purse.get("plans")["goals"]} == {"Trip": 2500, "Cushion": 5000}  # fmt: skip
    debt = purse.post("debt/save", name="Laptop", side="owe", currency="EUR", total=1000, parts=3, first="2026-01-31")["id"]  # fmt: skip
    purse.post("debt/pay", debt=debt, amount=334, day="2026-01-31", account=bank)
    purse.post("debt/pay", debt=debt, amount=100, day="2026-02-01")
    (shown,) = purse.get("plans")["debts"]
    assert (shown["left"], shown["done"], shown["part"], shown["next"]) == (566, 1, 233, "2026-02-28")
    assert purse.balance(bank) == 5000 - 334
    purse.post("debt/undo", id=shown["payments"][0]["id"])
    assert purse.balance(bank) == 5000 and purse.get("plans")["debts"][0]["paid"] == 100
    purse.post("debt/pay", 400, debt=debt, amount=5, day="2026-02-01", account=purse.account("Yen", "JPY"))
    purse.post("debt/pay", debt=debt, amount=2000, day="2026-02-01")
    assert (purse.get("plans")["debts"][0]["left"], purse.get("plans")["debts"][0]["next"]) == (0, "")


def test_what_months_say(purse: Purse) -> None:
    bank, cash = purse.account(start=1000), purse.account("Cash")
    purse.spend(bank, 5000, kind="in", day="2026-01-15")
    purse.spend(bank, 1500, day="2026-02-10", category=purse.category("Housing"))
    purse.spend(bank, 700, kind="move", target=cash, day="2026-02-11")
    shown = purse.get("insights?length=quarter")["shown"]
    assert shown["months"][-3:] == [{"month": "2026-01", "in": 5000, "out": 0}, {"month": "2026-02", "in": 0, "out": 1500}, {"month": "2026-03", "in": 0, "out": 0}]  # fmt: skip
    assert [one["amount"] for one in shown["worth"]][-4:] == [1000, 6000, 4500, 4500], "money that only moves is still there"  # fmt: skip
    assert shown["first"] == "2026-01-01" and [one["amount"] for one in shown["out"]] == [1500]
    purse.get("insights?currency=USD", 404)


# --- Other programs ---

STATEMENT = """Extrato da conta;;;
Data;Histórico;Valor;Saldo
01/03/2026;Padaria São João;-12,50;987,50
02/03/2026;Salário;3.500,00;4.487,50
02/03/2026;Café;-4,00;4.483,50
02/03/2026;Café;-4,00;4.479,50
03/03/2026;Quebrado;abc;
31/02/2026;Dia errado;-1,00;
04/03/2026;Saldo;0,00;4.479,50
"""


def test_a_statement_of_a_bank_is_looked_at_then_brought_and_taken_back(purse: Purse) -> None:
    bank = purse.account(currency="BRL")
    ref = purse.put("extrato.csv", STATEMENT.encode("cp1252"))
    dry = purse.bring(bank, ref, write=False)
    assert (dry["ready"], dry["known"], dry["wrong"]) == (4, 0, 2)
    assert [one["row"] for one in dry["mistakes"]] == [7, 8] and "Quebrado" in dry["mistakes"][0]["text"]
    assert purse.get("entries")["count"] == 0
    done = purse.bring(bank, ref)
    assert purse.balance(bank) == -1250 + 350000 - 800
    again = purse.bring(bank, ref)
    assert (again["ready"], again["known"]) == (0, 4), "nothing comes twice"
    purse.clock.at += timedelta(seconds=1)
    purse.spend(bank, 100)
    assert purse.post("import/undo", created=done["created"])["count"] == 4
    assert purse.get("entries")["count"] == 1
    for wrong in ("x", True, None, 10**400):
        purse.post("import/undo", 400, created=wrong)


def test_columns_for_what_came_and_went_and_bills_of_cards(purse: Purse) -> None:
    bank = purse.account(currency="USD")
    table = b"Transaction Date,Description,Debit,Credit\n03/14/2026,Shop,5.25,\n03/15/2026,Pay,,100.00\n"
    assert purse.bring(bank, purse.put("a.csv", table))["ready"] == 2 and purse.balance(bank) == 0
    purse.clock.at = datetime(2026, 4, 1)
    assert purse.balance(bank) == 9475
    card = purse.account("Card", "USD")
    purse.bring(card, purse.put("b.csv", b"Date,Description,Amount\n2026-03-01,Shop,20.00\n"), turned=True)
    assert purse.balance(card) == -2000


def test_everything_goes_out_and_comes_back(purse: Purse) -> None:
    bank, cash = purse.account(currency="BRL"), purse.account("Cash", "BRL")
    food, gifts = purse.category("Groceries"), purse.category("Gifts")
    purse.spend(bank, 123456, payee="=1+1", note="+note", tags=["a", "b"], category=food)
    purse.spend(bank, 1000, parts=[{"category": food, "amount": 600}, {"category": gifts, "amount": 400}])
    purse.spend(bank, 5000, kind="move", target=cash)
    before = purse.get("entries")["entries"]
    for form in ("csv", "xlsx"):
        job = purse.run("export", format=form)
        data = (job.folder / job.file).read_bytes()
        assert job.file == f"Finances until March 9, 2026.{form}"
        ref = purse.put(f"back.{form}", data)
        assert purse.bring(bank, ref, write=False)["known"] == 4
        for one in purse.get("entries")["entries"]:
            purse.post("remove", id=one["id"])
        assert purse.bring(bank, ref)["ready"] == 4
        back = purse.get("entries")["entries"]
        assert [purse.balance(bank), purse.balance(cash)] == [-129456, 5000]
        assert {(one["payee"], one["note"], tuple(one["tags"])) for one in back} == {(one["payee"], one["note"], tuple(one["tags"])) for one in before}  # fmt: skip


@pytest.mark.parametrize("text", ["=cmd|' /C calc'!A0", "+1", "-1", "@SUM(1)", "\uff1d1+1"])
def test_no_export_can_run_anything(purse: Purse, text: str) -> None:
    """Every text that somebody can write ends up in the export: names, notes, tags, accounts, categories and budgets."""
    bank = purse.account(text)
    kind = purse.post("category/save", name=text, kind="out", icon="tag", colour="red")["id"]
    purse.spend(bank, 100, payee=text, note=text, tags=[text], category=kind)
    purse.spend(bank, 100, kind="move", target=purse.account(f"{text} 2"))
    purse.post("budget/save", name=text, category=kind, currency="EUR", amount=1, period="month")
    job = purse.run("export", format="csv")
    rows = list(csv.reader(io.StringIO((job.folder / job.file).read_text("utf-8-sig"))))
    assert len(rows) == 3
    for cell in (cell for row in rows[1:] for cell in row):
        assert not re.match(r"[=+@\uff1d]", cell) and (cell[:1] != "-" or re.fullmatch(r"-\d+\.\d\d", cell)), cell  # fmt: skip
    job = purse.run("export", format="xlsx")
    with zipfile.ZipFile(job.folder / job.file) as box:
        for name in box.namelist():
            assert b"<f" not in box.read(name).replace(b"<font", b"").replace(b"<fill", b"")
        sheets = box.read("xl/worksheets/sheet1.xml").decode()
        assert sheets.count('s="4" t="inlineStr"') >= 6


def test_an_import_makes_accounts_and_categories_only_when_it_is_meant(purse: Purse) -> None:
    bank = purse.account()
    table = b"Date,Amount,Account,Category,Payee\n2026-03-01,-5,Wallet,Toys,A\n2026-03-01,-6,wallet,toys,B\n"
    ref = purse.put("a.csv", table)
    dry = purse.bring(bank, ref, write=False)
    assert (dry["accounts"], dry["categories"]) == (["Wallet"], ["Toys"])
    assert len(purse.get("basics")["accounts"]) == 1
    purse.bring(bank, ref)
    assert [one["name"] for one in purse.get("basics")["accounts"]] == ["Bank", "Wallet"]
    assert purse.get(f"entries?category={purse.category('Toys')}")["count"] == 2


@pytest.mark.parametrize("wrong", [{"columns": {}}, {"columns": {"day": 0}}, {"columns": {"day": 0, "amount": "1"}}, {"columns": {"day": 0, "amount": 1, "x": 1}},
                                   {"order": "x"}, {"sign": ";"}, {"head": 9999}, {"sheet": -1}])  # fmt: skip
def test_strange_imports_are_refused(purse: Purse, wrong: dict[str, Any]) -> None:
    ref = purse.put("a.csv", b"2026-03-01,5\n")
    usual = {"file": ref, "sheet": 0, "head": -1, "columns": {"day": 0, "amount": 1}, "order": "ymd", "sign": ".", "account": purse.account()}  # fmt: skip
    purse.post("import/run", 400, **{**usual, **wrong})


# --- Others ---


def test_people_share_a_budget_but_no_entries(purse: Purse) -> None:
    bank = purse.account("SECRETBANK")
    purse.spend(bank, 1000, payee="SECRETSHOP", category=purse.category("Groceries"))
    budget = purse.post("budget/save", name="", category=purse.category("Groceries"), currency="EUR", amount=20000, period="month")["id"]  # fmt: skip
    ben = invite(purse.app, purse.browser, "Ben")
    given = {"addon": "finances", "kind": "budget", "item": str(budget), "people": {ben.id: "change"}}
    assert purse.browser.post("/api/shares/give", given).status == 200
    (share,) = ben.browser.get("/api/shares").json["got"]
    ben.browser.post("/api/shares/answer", {"id": share["id"], "accept": True})
    shown = ben.browser.get(f"/api/shared/{share['id']}").json
    assert "SECRET" not in str(shown) and "€190.00" in str(shown) and "Groceries" in str(shown)
    for values, status in (({"amount": "25,50", "what": "Market"}, 200), ({"amount": "-3"}, 400), ({"amount": "x"}, 400), ({"amount": "1.0055"}, 400)):  # fmt: skip
        reply = ben.browser.post("/api/shared/change", {"id": share["id"], "version": "1", "values": values})  # fmt: skip
        assert reply.status == status, reply.json
    old = {"id": share["id"], "version": "0", "values": {"amount": "1"}}
    assert ben.browser.post("/api/shared/change", old).status == 409
    (now,) = purse.get("plans")["budgets"]
    assert (now["spent"], now["shared"]) == (3550, 2550) and purse.balance(bank) == -1000
    (line,) = purse.get(f"guests/{budget}")["guests"]
    assert (line["what"], line["amount"]) == ("Market", 2550)
    purse.post("budget/guest/remove", id=line["id"])
    assert purse.get("plans")["budgets"][0]["spent"] == 1000


def test_other_parts_of_veil_learn_little(purse: Purse) -> None:
    addon = purse.addon
    assert addon.figures() is None and addon.glance("budget") is None and addon.glance("bills") is None
    bank = purse.account()
    purse.bill(bank, first="2026-03-12")
    purse.spend(bank, 4321, payee="Corner shop")
    purse.post("budget/save", name="All", category=None, currency="EUR", amount=10000, period="month")
    glances = [addon.glance("bills"), addon.glance("budget")]
    assert [one.value for one in glances if one] == ["1 bill", "43 %"]
    figures = addon.figures()
    assert figures and "43.21" not in str(figures) and "€" not in str(figures)
    addon.context.settings.set("amounts", True)
    assert "€43.21" in str(addon.figures())
    (item,) = addon.dated_items("bills", date(2026, 3, 1), date(2026, 3, 31))
    assert (item.title, item.day, item.done, item.text) == ("Rent", date(2026, 3, 12), False, "")
    assert [one.title for one in addon.find_items(Query.of("córner"))] == ["Corner shop"]


def test_amounts_look_right_in_every_language() -> None:
    said: Callable[[str], str] = lambda language: _said(language)  # noqa: E731
    assert said("en") == "$1,234.50 -€0.05 ¥1,200 CHF\xa03.00"
    assert said("pt-BR") == "$\xa01.234,50 -€\xa00,05 ¥\xa01.200 CHF\xa03,00"
    assert said("es") == "1234,50\xa0$ -0,05\xa0€ 1200\xa0¥ 3,00\xa0CHF"


def _said(language: str) -> str:
    with speaking(language):
        return " ".join(money_text(*one) for one in ((123450, "USD"), (-5, "EUR"), (1200, "JPY"), (300, "CHF")))  # fmt: skip


def test_a_restored_backup_without_receipts_forgets_them(purse: Purse, tmp_path: Path) -> None:
    entry = purse.spend(purse.account(), 1)
    purse.addon.ledger.set_receipt(entry["id"], "a" * 32)
    FinancesAddon.restored(purse.app.database, tmp_path)
    assert purse.get(f"entry/{entry['id']}")["entry"]["receipt"] == ""
