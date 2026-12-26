# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tables of Meds, and what everything in it is limited to."""

from __future__ import annotations

from veil.core.database import Migration
from veil.core.i18n import N

# A schedule is never changed: the old one ends, and a new one begins. So the past stays what it was.
# ``slot`` is the planned time, such as 2026-03-09T08:00, and empty for what was taken when needed.
MIGRATIONS: tuple[Migration, ...] = (
    (
        "CREATE TABLE meds_medicines (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, strength REAL, unit TEXT NOT NULL,"
        " form TEXT NOT NULL, colour TEXT NOT NULL, note TEXT NOT NULL, photo TEXT NOT NULL, stock REAL, low REAL NOT NULL,"
        " remind INTEGER NOT NULL, archived INTEGER NOT NULL, created REAL NOT NULL, version INTEGER NOT NULL)",
        "CREATE TABLE meds_plans (id INTEGER PRIMARY KEY AUTOINCREMENT, medicine INTEGER NOT NULL REFERENCES meds_medicines (id) ON DELETE CASCADE,"
        " since TEXT NOT NULL, until TEXT NOT NULL, plan TEXT NOT NULL)",
        "CREATE INDEX meds_plans_of ON meds_plans (medicine, since)",
        "CREATE TABLE meds_doses (id INTEGER PRIMARY KEY AUTOINCREMENT, medicine INTEGER NOT NULL REFERENCES meds_medicines (id) ON DELETE CASCADE,"
        " day TEXT NOT NULL, slot TEXT NOT NULL, state TEXT NOT NULL, at REAL NOT NULL, amount REAL NOT NULL, used REAL NOT NULL, note TEXT NOT NULL)",
        "CREATE UNIQUE INDEX meds_doses_once ON meds_doses (medicine, slot) WHERE slot != ''",
        "CREATE INDEX meds_doses_by_day ON meds_doses (day, medicine)",
    ),
    (
        "CREATE TABLE meds_refills (id INTEGER PRIMARY KEY AUTOINCREMENT, medicine INTEGER NOT NULL REFERENCES meds_medicines (id) ON DELETE CASCADE,"
        " at REAL NOT NULL, count REAL NOT NULL, stock REAL NOT NULL)",
        "CREATE INDEX meds_refills_of ON meds_refills (medicine, at)",
    ),
)
MAX_MEDICINES = 200
MAX_PLANS = 500  # Of one medicine. Older ones are forgotten, together with what was missed then.
MAX_DOSES = 500_000
MAX_REFILLS = 200  # Of one medicine. Older ones are forgotten.
MAX_NEEDED = 100  # In a day, of one medicine.
MAX_NAME, MAX_UNIT, MAX_NOTE, MAX_REASON = 100, 20, 2000, 300
MAX_STOCK = 1_000_000.0
# Units with a word or letters that differ between languages. Every other one is shown as it was written.
UNITS = {"IU": N("IU"), "pill": N("pill"), "drop": N("drop")}
FORMS = ("tablet", "capsule", "liquid", "drops", "injection", "inhaler", "cream", "patch", "other")
COLOURS = ("red", "orange", "yellow", "green", "teal", "blue", "purple", "pink", "gray")
