# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finances in a real browser: entries, plans, charts, other programs and every kind of input."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from tests.browser import (  # type: ignore[attr-defined]
    CHECK_DESIGN,
    FAKE_PAD,
    OpenPage,
    Pad,
    playwright,
)
from tests.looks import LOOKS
from veil.addons.finances.addon import FinancesAddon
from veil.app import Application

expect = playwright.expect
DESKTOP = {"viewport": {"width": 1280, "height": 800}}
PHONE = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
NOW = datetime(2026, 3, 9, 12, 0)
PAGES = (("overview", "Newest entries"), ("entries", "came in"), ("plans", "Savings goals"), ("insights", "Planned and spent"), ("categories", "For income"),
         ("import", "Choose a file"), ("new/out", "Save and add another"), ("new/move", "What arrived"))  # fmt: skip


@pytest.fixture
def finances(filled: Application) -> FinancesAddon:
    addon = filled.addons.addons["finances"]
    assert isinstance(addon, FinancesAddon)
    addon._clock = addon.ledger._clock = NOW.timestamp
    return addon


def fill(finances: FinancesAddon) -> int:
    """A few months in the life of somebody. Return the entry with parts."""
    ledger, planning = finances.ledger, finances.planning
    account = {"kind": "checking", "currency": "USD", "start": 123456, "colour": "blue"}
    bank = ledger.save_account({"name": "An account with quite a long name at a bank", **account})
    cash = ledger.save_account({"name": "Cash", **account, "kind": "cash", "start": 5000, "colour": "green"})
    trip = ledger.save_account({"name": "Yen", **account, "kind": "wallet", "currency": "JPY", "start": 0})
    named = {one["name"]: one["id"] for one in ledger.categories()}
    for month in range(1, 4):
        ledger.save({"kind": "in", "day": f"2026-0{month}-01", "account": bank, "amount": 350000, "category": named["Salary"], "payee": "Work"})  # fmt: skip
        ledger.save({"kind": "out", "day": f"2026-0{month}-05", "account": bank, "amount": 120000 + month * 100, "category": named["Housing"], "payee": "Rent"})  # fmt: skip
        ledger.save({"kind": "out", "day": f"2026-0{month}-07", "account": cash, "amount": 2399, "category": named["Groceries"], "payee": "Corner shop", "tags": ["food"]})  # fmt: skip
    ledger.save({"kind": "move", "day": "2026-03-08", "account": bank, "amount": 10000, "target": trip, "arrived": 15000})  # fmt: skip
    parts = [{"category": named["Groceries"], "amount": 5000, "note": "Food"}, {"category": named["Gifts"], "amount": 2500}]  # fmt: skip
    entry = ledger.save({"kind": "out", "day": "2026-03-09", "account": bank, "amount": 7500, "payee": "Market", "parts": parts})  # fmt: skip
    bill = {"kind": "out", "account": bank, "every": 1, "unit": "month", "before": 2}
    planning.save_bill({"name": "Internet", **bill, "amount": 4999, "first": "2026-03-10", "category": named["Bills and services"]})  # fmt: skip
    planning.save_bill({"name": "Allowance", **bill, "kind": "in", "amount": 2000, "first": "2026-03-20"})
    planning.save_budget({"name": "", "category": named["Groceries"], "currency": "USD", "amount": 7000, "period": "month"})  # fmt: skip
    planning.save_budget({"name": "", "category": None, "currency": "USD", "amount": 200000, "period": "month"})  # fmt: skip
    planning.save_goal({"name": "A trip to the sea", "currency": "USD", "target": 100000, "saved": 25000, "colour": "teal", "day": "2026-12-24"})  # fmt: skip
    planning.save_debt({"name": "Laptop", "side": "owe", "currency": "USD", "total": 120000, "parts": 12, "first": "2026-02-10"})  # fmt: skip
    return entry


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_every_page_is_easy_to_read(open_page: OpenPage, finances: FinancesAddon, theme: str, size: dict[str, Any]) -> None:  # fmt: skip
    entry = fill(finances)
    page = open_page("#/finances", color_scheme=theme, **size)
    look_at_all(page, entry)


@pytest.mark.parametrize("look", ["small-largest", "small-contrast", "phone-wide-letters"])
def test_every_page_in_other_looks(open_page: OpenPage, finances: FinancesAddon, look: str) -> None:
    entry = fill(finances)
    options, prefs = LOOKS[look]
    page = open_page("#/finances", **{**PHONE, **options})
    page.evaluate(f"localStorage.setItem('veil.prefs', {json.dumps(json.dumps({'guideSeen': True, **prefs}))}); 0")  # fmt: skip
    page.reload()
    look_at_all(page, entry)


def look_at_all(page: Any, entry: int) -> None:
    start = page.url.split("#")[0]
    for place, seen in (*PAGES, (f"entry/{entry}", "The parts match the total."), ("account/1", "New entry")):
        page.goto(f"{start}#/finances/{place}")
        if place == "new/move":
            page.locator("main").get_by_role("button", name="To account: Cash").click()
            page.get_by_role("dialog").get_by_role("button", name="Yen").click()
        expect(page.locator("main").get_by_text(seen).first).to_be_visible()
        assert page.evaluate(CHECK_DESIGN) == [], place
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), place
    page.goto(f"{start}#/finances/plans")
    for name in ("Bill or subscription", "budget", "goal", "debt or instalments"):
        page.get_by_role("button", name=re.compile(f"Add.*{name}$", re.IGNORECASE)).click()
        expect(page.get_by_role("dialog")).to_be_visible()
        assert page.evaluate(CHECK_DESIGN) == [], name
        page.keyboard.press("Escape")
        expect(page.get_by_role("dialog")).to_have_count(0)


WIDE_LETTERS = "* { letter-spacing: 0.12em !important; word-spacing: 0.16em !important; }"
IN_LINE = """name => {
  const button = [...document.querySelectorAll('main :is(a, button)')].find(one => one.textContent.trim() === name).getBoundingClientRect();
  const main = document.querySelector('main').getBoundingClientRect(); const row = [...document.querySelectorAll('main :is(a, button)')].find(one => one.textContent.trim() === name).parentElement;
  const others = [...row.children].map(one => one.getBoundingClientRect());
  return { alone: others.length < 2, inside: button.left >= main.left - 1 && button.right <= main.right + 1, tall: button.height >= 44,
    odd: others.some(one => Math.abs(one.top - button.top) > 1 && one.top < button.bottom && button.top < one.bottom), sizes: new Set(others.map(one => Math.round(one.height))).size };
}"""


@pytest.mark.parametrize("theme", ["light", "dark", "contrast"])
@pytest.mark.parametrize("letters", ["", WIDE_LETTERS], ids=["usual", "wide"])
@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_the_import_button_stands_in_line(open_page: OpenPage, finances: FinancesAddon, theme: str, letters: str, size: dict[str, Any]) -> None:  # fmt: skip
    colours = {"contrast": "more"} if theme == "contrast" else {"color_scheme": theme}
    page = open_page("#/finances", **colours, **size)
    page.evaluate("rules => { const sheet = new CSSStyleSheet(); sheet.replaceSync(rules); document.adoptedStyleSheets = [sheet]; }", letters)  # fmt: skip
    long, short = "Import entries from another program", "Import"
    expect(page.get_by_role("button", name=long)).to_be_visible()
    assert page.evaluate(IN_LINE, long) == {"alone": False, "inside": True, "tall": True, "odd": False, "sizes": page.evaluate(IN_LINE, long)["sizes"]}  # fmt: skip
    assert page.evaluate(CHECK_DESIGN) == []
    fill(finances)
    page.goto(page.url.split("#")[0] + "#/finances/entries")
    page.goto(page.url.split("#")[0] + "#/finances")
    link = page.locator("main").get_by_role("link", name=short, exact=True)
    expect(link).to_be_visible()
    assert page.evaluate(IN_LINE, short) == {"alone": False, "inside": True, "tall": True, "odd": False, "sizes": 1}  # fmt: skip
    assert page.evaluate(CHECK_DESIGN) == []
    link.click()
    expect(page.get_by_role("heading", name="Choose a file")).to_be_visible()


def test_somebody_begins(open_page: OpenPage, finances: FinancesAddon) -> None:
    page = open_page("#/finances", **PHONE)
    page.get_by_role("button", name="Add an account").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Name").fill("Bank")
    dialog.get_by_label("Opening balance (USD)").fill("1,000")
    dialog.get_by_role("button", name="Save").click()
    expect(page.locator(".fn-sum")).to_have_text("$1,000.00")
    page.get_by_role("link", name="Expense", exact=True).click()
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_role("alert").filter(has_text="Enter an amount.")).to_be_visible()
    page.get_by_label("Amount (USD)").fill("12.5")
    page.get_by_label("Who or what").fill("Bakery")
    page.get_by_role("button", name=re.compile("^Category")).click()
    page.get_by_role("dialog").get_by_role("button", name="Groceries").click()
    page.get_by_role("button", name="Save and add another").click()
    page.get_by_text("Saved.").wait_for()
    page.get_by_label("Who or what").fill("bak")
    page.get_by_role("button", name="Bakery").click()
    expect(page.get_by_role("button", name="Category: Groceries")).to_be_visible()
    page.get_by_label("Amount (USD)").fill("10")
    page.get_by_role("button", name="Split into categories").click()
    amounts = page.locator(".fn-part").get_by_label("Amount (USD)")
    expect(amounts).to_have_count(2)
    amounts.nth(0).fill("7")
    expect(page.get_by_text("$3.00 are left to share out.")).to_be_visible()
    amounts.nth(1).fill("3")
    expect(page.get_by_text("The parts match the total.")).to_be_visible()
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.locator(".fn-sum")).to_have_text("$977.50")
    assert [one["amount"] for one in finances.ledger.each(finances._choice({}))] == [1250, 1000]


@pytest.mark.parametrize("place", ["overview", "plans"])
def test_budgets_have_bars_without_a_visit_to_the_charts(open_page: OpenPage, finances: FinancesAddon, place: str) -> None:  # fmt: skip
    fill(finances)
    page = open_page(f"#/finances/{place}", **DESKTOP)
    track = page.locator(".bars-track").first
    expect(track).to_be_visible()
    assert track.bounding_box()["height"] > 4 and track.bounding_box()["width"] > 300


def test_a_bill_is_paid_with_one_dialog(open_page: OpenPage, finances: FinancesAddon) -> None:
    fill(finances)
    page = open_page("#/finances/plans", **DESKTOP)
    page.get_by_role("button", name="Paid: Internet").click()
    page.get_by_role("dialog").get_by_label("Amount (USD)").fill("51.00")
    page.get_by_role("dialog").get_by_role("button", name="Paid", exact=True).click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(page.get_by_text("next on Apr 10, 2026")).to_be_visible()
    page.get_by_role("button", name="Payment: Laptop").click()
    page.get_by_role("dialog").get_by_role("button", name="Paid", exact=True).click()
    expect(page.get_by_text("1 of 12 parts")).to_be_visible()
    page.get_by_role("button", name="Payment: Laptop").click()
    page.get_by_text("Payments so far (1)").click()
    page.get_by_role("button", name=re.compile("Take back.*2026")).click()
    page.get_by_role("dialog").last.get_by_role("button", name="Take back", exact=True).click()
    expect(page.get_by_text("0 of 12 parts")).to_be_visible()


def test_charts_say_what_is_under_the_keys(open_page: OpenPage, finances: FinancesAddon) -> None:
    fill(finances)
    page = open_page("#/finances/insights", **DESKTOP)
    page.get_by_role("group", name=re.compile("^Each month")).focus()
    expect(page.locator(".chart-tip:visible")).to_have_text(re.compile(r"Income: \$3,500\.00 · Spent: \$1,301\.99Mar 2026"))  # fmt: skip
    page.keyboard.press("ArrowLeft")
    expect(page.locator(".chart-tip:visible")).to_contain_text("Feb 2026")
    page.get_by_role("link", name=re.compile("^Groceries")).click()
    expect(page.locator(".fn-list > li")).to_have_count(2)
    expect(page.get_by_role("button", name="Remove Groceries")).to_be_visible()


def test_a_table_comes_in_and_goes_back(open_page: OpenPage, finances: FinancesAddon) -> None:
    fill(finances)
    page = open_page("#/finances/import", **DESKTOP)
    table = "Datum;Text;Betrag\n24.02.2026;Tea;-3,20\n25.02.2026;Cake;-4,10\nx;y;z\n"
    with page.expect_file_chooser() as chooser:
        page.get_by_role("button", name="From this device").click()
    chooser.value.set_files([{"name": "bank.csv", "mimeType": "text/csv", "buffer": table.encode()}])
    page.get_by_role("button", name="Continue").click()
    expect(page.get_by_role("button", name="Datum: Day")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name=re.compile("^Text")).click()
    page.get_by_role("dialog").get_by_role("button", name="Who or what").click()
    page.get_by_role("button", name="Show preview").click()
    expect(page.get_by_text("2 new entries. 1 row cannot be read.")).to_be_visible()
    expect(page.locator(".fn-sample")).to_contain_text("−$3.20")
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="Import 2 entries").click()
    expect(page.get_by_text("2 entries added")).to_be_visible()
    page.get_by_role("button", name="Take it back").click()
    page.get_by_role("dialog").get_by_role("button", name="Take back").click()
    expect(page.get_by_text("2 entries were deleted.")).to_be_visible()


def test_an_export_is_a_download(open_page: OpenPage, finances: FinancesAddon, tmp_path: Path) -> None:
    fill(finances)
    page = open_page("#/finances/entries", **DESKTOP)
    page.get_by_role("button", name=re.compile("^More")).last.click()
    page.get_by_role("dialog").get_by_role("button", name="Export what is shown").click()
    page.get_by_role("dialog").get_by_role("button", name="Export", exact=True).click()
    with page.expect_download() as download:
        page.get_by_role("dialog").get_by_role("button", name="Download").first.click()
    assert download.value.suggested_filename == "Finances until March 9, 2026.xlsx"


def test_everything_works_with_a_gamepad(open_page: OpenPage, finances: FinancesAddon) -> None:
    fill(finances)
    page = open_page("#/finances", **DESKTOP)
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.get_by_role("link", name="Expense", exact=True)).to_be_visible()
    pad = Pad(page)
    pad.walk_to("Expense")
    pad.press("A")
    expect(page.get_by_label("Amount (USD)")).to_be_visible()
    page.get_by_label("Amount (USD)").focus()
    pad.press("A")
    pad.type("42")
    pad.press("START")  # Done, which also saves the form.
    expect(page.get_by_text("Newest entries")).to_be_visible()
    assert finances.ledger.find(finances._choice({}), 0, 1)["entries"][0]["amount"] == 4200


@pytest.mark.parametrize(("text", "currency", "cents"), [
    ("12.5", "USD", 1250), ("12,50", "USD", 1250), ("1.234,56", "USD", 123456), ("1,234.56", "USD", 123456), ("1.234", "USD", 123400), ("1,234", "JPY", 1234), ("1.234", "KWD", 1234),
    ("-5", "USD", -500), ("1 000", "USD", 100000), (".5", "USD", 50), ("12.5", "JPY", None), ("1.2345", "USD", None), ("1.2.3", "USD", None), ("x", "USD", None), ("", "USD", None), ("1e5", "USD", None),
])  # fmt: skip
def test_amounts_as_people_write_them(open_page: OpenPage, text: str, currency: str, cents: int | None) -> None:  # fmt: skip
    page = open_page("#/")
    said = page.evaluate("""async ([text, currency]) => {
      const { learnDigits, readMoney } = await import('/addons/finances/parts.js');
      learnDigits({ currencies: { USD: 2, JPY: 0, KWD: 3 } });
      return readMoney(text, currency);
    }""", [text, currency])  # fmt: skip
    assert said == cents
