# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tables of Finances, and how much fits into them."""

from __future__ import annotations

from veil.core.database import Migration

MAX_ACCOUNTS, MAX_CATEGORIES, MAX_BILLS, MAX_BUDGETS, MAX_GOALS, MAX_DEBTS = 100, 200, 300, 100, 100, 100
MAX_ENTRIES = 500_000
MAX_PARTS, MAX_TAGS, MAX_PAYMENTS, MAX_GUESTS = 50, 10, 1000, 5000  # Of one entry, debt or budget.
MAX_NAME, MAX_TAG, MAX_NOTE = 100, 30, 1000
MAX_AMOUNT = 10**14  # In the smallest unit, such as cents.

# Every amount is a whole number in the smallest unit of its currency. Nothing is ever rounded away.
MIGRATIONS: tuple[Migration, ...] = (
    (
        "CREATE TABLE finances_accounts (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, kind TEXT NOT NULL, currency TEXT NOT NULL,"
        " start INTEGER NOT NULL, colour TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL, version INTEGER NOT NULL DEFAULT 1)",
        "CREATE TABLE finances_categories (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, kind TEXT NOT NULL, icon TEXT NOT NULL,"
        " colour TEXT NOT NULL, own INTEGER NOT NULL DEFAULT 1)",
        "CREATE TABLE finances_bills (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, kind TEXT NOT NULL, amount INTEGER NOT NULL,"
        " account INTEGER NOT NULL REFERENCES finances_accounts (id) ON DELETE CASCADE, category INTEGER REFERENCES finances_categories (id) ON DELETE SET NULL,"
        " every INTEGER NOT NULL, unit TEXT NOT NULL, first TEXT NOT NULL, last TEXT NOT NULL DEFAULT '', asked TEXT NOT NULL, before INTEGER NOT NULL,"
        " note TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0, version INTEGER NOT NULL DEFAULT 1)",
        "CREATE TABLE finances_entries (id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT NOT NULL, kind TEXT NOT NULL,"
        " account INTEGER NOT NULL REFERENCES finances_accounts (id) ON DELETE CASCADE, amount INTEGER NOT NULL,"
        " target INTEGER REFERENCES finances_accounts (id) ON DELETE CASCADE, arrived INTEGER NOT NULL DEFAULT 0,"
        " category INTEGER REFERENCES finances_categories (id) ON DELETE SET NULL, payee TEXT NOT NULL, note TEXT NOT NULL,"
        " receipt TEXT NOT NULL DEFAULT '', search TEXT NOT NULL, created REAL NOT NULL, version INTEGER NOT NULL DEFAULT 1)",
        "CREATE INDEX finances_entries_day ON finances_entries (day, id)",
        "CREATE INDEX finances_entries_account ON finances_entries (account, day)",
        "CREATE INDEX finances_entries_target ON finances_entries (target, day) WHERE target IS NOT NULL",
        "CREATE TABLE finances_parts (entry INTEGER NOT NULL REFERENCES finances_entries (id) ON DELETE CASCADE, position INTEGER NOT NULL,"
        " category INTEGER REFERENCES finances_categories (id) ON DELETE SET NULL, amount INTEGER NOT NULL, note TEXT NOT NULL,"
        " PRIMARY KEY (entry, position)) WITHOUT ROWID",
        "CREATE TABLE finances_tags (entry INTEGER NOT NULL REFERENCES finances_entries (id) ON DELETE CASCADE, tag TEXT NOT NULL,"
        " PRIMARY KEY (entry, tag)) WITHOUT ROWID",
        "CREATE INDEX finances_tags_tag ON finances_tags (tag)",
        # A date of a bill that was paid or left out. If the entry is deleted, the date is open again.
        "CREATE TABLE finances_dues (bill INTEGER NOT NULL REFERENCES finances_bills (id) ON DELETE CASCADE, day TEXT NOT NULL,"
        " entry INTEGER REFERENCES finances_entries (id) ON DELETE CASCADE, PRIMARY KEY (bill, day)) WITHOUT ROWID",
        "CREATE INDEX finances_dues_entry ON finances_dues (entry) WHERE entry IS NOT NULL",
        "CREATE TABLE finances_budgets (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, category INTEGER REFERENCES finances_categories (id)"
        " ON DELETE CASCADE, currency TEXT NOT NULL, amount INTEGER NOT NULL, period TEXT NOT NULL, told TEXT NOT NULL DEFAULT '',"
        " created REAL NOT NULL, version INTEGER NOT NULL DEFAULT 1)",
        # What other people of the household have written into a shared budget. It is not on any account.
        "CREATE TABLE finances_guests (id INTEGER PRIMARY KEY AUTOINCREMENT, budget INTEGER NOT NULL REFERENCES finances_budgets (id) ON DELETE CASCADE,"
        " day TEXT NOT NULL, amount INTEGER NOT NULL, what TEXT NOT NULL, created REAL NOT NULL)",
        "CREATE INDEX finances_guests_budget ON finances_guests (budget, day)",
        "CREATE TABLE finances_goals (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, currency TEXT NOT NULL, target INTEGER NOT NULL,"
        " saved INTEGER NOT NULL, account INTEGER REFERENCES finances_accounts (id) ON DELETE SET NULL, day TEXT NOT NULL, colour TEXT NOT NULL,"
        " created REAL NOT NULL, version INTEGER NOT NULL DEFAULT 1)",
        "CREATE TABLE finances_debts (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, side TEXT NOT NULL, currency TEXT NOT NULL,"
        " total INTEGER NOT NULL, parts INTEGER NOT NULL, first TEXT NOT NULL, note TEXT NOT NULL, created REAL NOT NULL, version INTEGER NOT NULL DEFAULT 1)",
        # ``entry`` is the entry that was written together with the payment, if there is one.
        "CREATE TABLE finances_payments (id INTEGER PRIMARY KEY AUTOINCREMENT, debt INTEGER NOT NULL REFERENCES finances_debts (id) ON DELETE CASCADE,"
        " day TEXT NOT NULL, amount INTEGER NOT NULL, entry INTEGER REFERENCES finances_entries (id) ON DELETE CASCADE)",
        "CREATE INDEX finances_payments_debt ON finances_payments (debt, day)",
        "CREATE INDEX finances_payments_entry ON finances_payments (entry) WHERE entry IS NOT NULL",
    ),
)
