# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finances in the demo. It has to say the same as the program."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, playwright  # type: ignore[attr-defined]
from tests.test_finances import Purse, app, clock, purse  # noqa: F401 - fixtures
from tests.test_ui_site import Open, site, visit  # noqa: F401 - fixtures
from tests.twins import Twins

expect = playwright.expect
NOW = datetime(2026, 3, 9, 12, 0)
PHONE = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
KINDS = ("accounts", "categories", "entries", "bills", "dues", "budgets", "goals", "debts", "payments")
EMPTY: dict[str, Any] = {"last": {}, **{kind: [] for kind in KINDS}}
PLACES = ["", "entries", "plans", "insights", "insights/year", "account/1", "entry/3", "new/out", "import"]


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("size", [{}, PHONE], ids=["desktop", "phone"])
def test_the_pages_fit(visit: Open, place: str, size: dict[str, Any]) -> None:  # noqa: F811
    page = visit(f"#/finances/{place}", **size)
    expect(page.locator("main h1")).to_be_visible()
    page.wait_for_load_state("networkidle")
    assert page.evaluate(CHECK_DESIGN) == []


@pytest.fixture
def twins(visit: Open, purse: Purse) -> Twins:  # noqa: F811
    page = visit("#/math")
    page.clock.set_fixed_time(NOW)
    twins = Twins(page, purse.browser, "finances", {"created", "told"})
    twins.begin(EMPTY)
    return twins


def everything(twins: Twins) -> None:
    for path in ("basics", "overview", "entries", "names", "plans", "insights", "insights?length=year", "insights?length=quarter&currency=EUR"):  # fmt: skip
        twins.ask(path)


def account(name: str, currency: str = "EUR", start: int = 0, **more: Any) -> dict[str, Any]:
    return {"name": name, "kind": "checking", "currency": currency, "start": start, "colour": "blue", **more}


def spent(amount: int, day: str = "2026-03-09", **more: Any) -> dict[str, Any]:
    return {"kind": "out", "account": 1, "amount": amount, "day": day, **more}


def begin(twins: Twins) -> None:
    twins.ask("account/save", account("Bank", start=100_000))
    twins.ask("account/save", account("Yen", "JPY", 5000))
    twins.ask("account/save", account("Savings"))


def test_entries_are_the_same(twins: Twins) -> None:
    everything(twins)
    begin(twins)
    twins.ask("save", spent(1250, payee=" Café  Olé ", note="two\nlines", category=1, tags=["Trip", "food", "trip"]))  # fmt: skip
    twins.ask("save", spent(5000, "2026-02-14", payee="Shop", parts=[{"category": 1, "amount": 3000, "note": "apples"}, {"category": None, "amount": 2000}]))  # fmt: skip
    twins.ask("save", spent(260_000, "2026-01-31", kind="in", category=12, payee="Work"))
    twins.ask("save", spent(260_001, "2026-04-01", kind="in", payee="Work"))
    twins.ask("save", spent(7000, "2026-02-28", kind="move", target=3))
    twins.ask("save", spent(7000, "2026-02-27", kind="move", target=2, arrived=1130))
    twins.ask("save", spent(300, account=2, category=2, payee="Shop", tags=["food"]))
    everything(twins)
    for path in ("entries?search=cafe%20OLE", "entries?search=apples", "entries?tag=food", "entries?category=-1", "entries?category=1", "entries?account=2",
                 "entries?kind=move", "entries?first=2026-02-14&last=2026-02-28", "entries?start=2&limit=2", "entry/2"):  # fmt: skip
        twins.ask(path)
    twins.ask("save", spent(1300, id=1, version=1, payee="Café"))
    twins.ask("save", spent(1300, id=1, version=1, payee="Old"))
    twins.ask("account/save", account("Home", id=1, version=1, archived=True, colour="red"))
    twins.ask("account/save", account("Home", "USD", id=1, version=2))
    twins.ask("category/save", {"name": "Fun", "kind": "out", "icon": "ticket", "colour": "pink"})
    twins.ask("category/save", {"id": 1, "name": "Food", "kind": "out", "icon": "coffee", "colour": "pink"})
    twins.ask("category/remove", {"id": 2})
    twins.ask("remove", {"id": 4})
    everything(twins)
    twins.ask("account/remove", {"id": 2})
    everything(twins)


def test_plans_are_the_same(twins: Twins) -> None:
    begin(twins)
    bill = {"kind": "out", "account": 1, "category": 4, "before": 1, "note": ""}
    for name, amount, every, unit, first in (("rent", 80_000, 1, "month", "2025-12-31"), ("Gym", 3333, 2, "week", "2026-02-20"), ("Card", 2400, 1, "year", "2024-02-29"), ("Bread", 150, 3, "day", "2026-03-01")):  # fmt: skip
        twins.ask("bill/save", {**bill, "name": name, "amount": amount, "every": every, "unit": unit, "first": first})  # fmt: skip
    twins.ask("bill/save", {**bill, "name": "Ends", "amount": 5, "every": 1, "unit": "week", "first": "2026-03-09", "last": "2026-03-20"})  # fmt: skip
    twins.ask("plans")
    twins.ask("bill/pay", {"bill": 1, "day": "2026-03-31", "amount": 81_000, "on": "2026-03-08"})
    twins.ask("bill/pay", {"bill": 1, "day": "2026-03-31"})
    twins.ask("bill/pay", {"bill": 1, "day": "2026-03-30"})
    twins.ask("bill/skip", {"bill": 4, "day": "2026-03-10"})
    for category, period in ((4, "month"), (None, "month"), (4, "year")):
        twins.ask("budget/save", {"name": "", "category": category, "currency": "EUR", "amount": 90_000, "period": period})  # fmt: skip
    twins.ask("goal/save", {"name": "Sea", "target": 500_000, "account": 3, "colour": "teal", "day": "2026-08-01"})  # fmt: skip
    twins.ask("goal/save", {"name": "Bike", "target": 50_000, "currency": "USD", "saved": 100, "colour": "red"})  # fmt: skip
    twins.ask("goal/add", {"id": 2, "amount": 555})
    twins.ask("goal/add", {"id": 2, "amount": -900})
    twins.ask("goal/add", {"id": 1, "amount": 5})
    twins.ask("debt/save", {"name": "Fridge", "side": "owe", "currency": "EUR", "total": 10_000, "parts": 3, "first": "2026-01-31", "note": ""})  # fmt: skip
    everything(twins)
    twins.ask("debt/pay", {"debt": 1, "day": "2026-01-31", "amount": 3334, "account": 1, "category": 3})
    twins.ask("debt/pay", {"debt": 1, "day": "2026-02-28", "amount": 4000})
    twins.ask("debt/pay", {"debt": 1, "day": "2026-02-28", "amount": 4000, "account": 2})
    everything(twins)
    twins.ask("debt/undo", {"id": 1})
    twins.ask("remove", {"id": 1})  # Then the date of the bill is open again.
    everything(twins)
    for path, number in (("bill/remove", 2), ("budget/remove", 1), ("goal/remove", 1), ("debt/remove", 1), ("bill/remove", 2)):  # fmt: skip
        twins.ask(path, {"id": number})
    everything(twins)


WRONG: list[tuple[str, dict[str, Any]]] = [
    ("save", spent(0)), ("save", spent(5, "2026-02-30")), ("save", {**spent(5), "account": 9}), ("save", spent(5, kind="gift")), ("save", spent(5, category=12)),
    ("save", spent(5, kind="move", target=1)), ("save", spent(5, kind="move", target=2)), ("save", spent(5, parts=[{"amount": 3}, {"amount": 3}])), ("save", spent(5, id=9)),
    ("save", spent(5, tags=["a"] * 11)), ("account/save", account(" ")), ("account/save", account("A", "XXX")), ("account/remove", {"id": 9}), ("remove", {"id": 9}),
    ("category/save", {"name": "housing", "kind": "out", "icon": "tag", "colour": "red"}), ("category/remove", {"id": 99}), ("bill/pay", {"bill": 9, "day": "2026-03-09"}),
    ("bill/save", {"name": "A", "kind": "out", "amount": 5, "account": 1, "every": 0, "unit": "day", "first": "2026-03-09", "before": 1}),
    ("bill/save", {"name": "A", "kind": "out", "amount": 5, "account": 1, "every": 1, "unit": "day", "first": "2026-03-09", "last": "2026-03-01", "before": 1}),
    ("budget/save", {"category": 12, "currency": "EUR", "amount": 5, "period": "month"}), ("budget/save", {"currency": "EUR", "amount": 5, "period": "week"}),
    ("goal/save", {"name": "", "currency": "EUR", "target": 5, "colour": "red"}), ("goal/add", {"id": 9, "amount": 5}), ("debt/pay", {"debt": 9, "amount": 5, "day": "2026-03-09"}),
    ("debt/save", {"name": "A", "side": "owe", "currency": "EUR", "total": 5, "parts": 0, "first": "2026-03-09"}), ("debt/undo", {"id": 9}), ("budget/guest/remove", {"id": 9}),
]  # fmt: skip


def test_both_refuse_the_same(twins: Twins) -> None:
    begin(twins)
    for path, data in WRONG:
        assert "error" in twins.ask(path, data), (path, data)
    for path in ("entry/9", "insights?currency=USD", "insights?length=week"):
        assert "error" in twins.ask(path), path


def test_the_calendar_shows_the_same_bills(visit: Open, purse: Purse, twins: Twins) -> None:  # noqa: F811
    begin(twins)
    twins.ask("bill/save", {"name": "Rent", "kind": "out", "amount": 5, "account": 1, "every": 1, "unit": "month", "first": "2026-01-31", "before": 1})  # fmt: skip
    twins.ask("bill/pay", {"bill": 1, "day": "2026-04-30"})
    twins.ask("bill/skip", {"bill": 1, "day": "2026-03-31"})
    first, last = date(2026, 3, 1), date(2026, 7, 31)
    shown = twins.page.evaluate("async args => (await import('./demo/finances.js')).billDates(...args)", ["bills", str(first), str(last)])  # fmt: skip
    expected = [vars(item) | {"day": str(item.day)} for item in purse.addon.dated_items("bills", first, last)]
    assert len(expected) == 5 and shown == expected
