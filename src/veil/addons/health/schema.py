# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tables of Health, and how much fits into them.

All days and times are those of the clock on the wall where something happened, such as 2026-03-09 and 08:30. So a morning stays a
morning after a journey. Weights are in kilograms, lengths in centimetres and drinks in millilitres, whatever a page shows.
"""

from __future__ import annotations

from veil.core.database import Migration

MAX_VALUES = 500_000
MAX_A_DAY = 200  # Values of one kind on one day.
MAX_CUPS, MAX_TRACKERS, MAX_HABITS = 12, 30, 50
MAX_RUNS, MAX_URGES = 1000, 5000  # Of one habit.
MAX_NAME, MAX_NOTE, MAX_TEXT = 60, 1000, 2000

MIGRATIONS: tuple[Migration, ...] = (
    (
        # Many of one kind can be on the same day, such as drinks. ``second`` is the lower number of a blood pressure.
        "CREATE TABLE health_values (id INTEGER PRIMARY KEY AUTOINCREMENT, what TEXT NOT NULL, day TEXT NOT NULL, time TEXT NOT NULL,"
        " value REAL NOT NULL, second REAL, note TEXT NOT NULL DEFAULT '', batch INTEGER NOT NULL DEFAULT 0)",
        "CREATE INDEX health_values_what ON health_values (what, day, time)",
        "CREATE INDEX health_values_batch ON health_values (batch) WHERE batch != 0",
        # What there is once a day: sleep, mood, energy, and own trackers with a name such as t7.
        "CREATE TABLE health_marks (what TEXT NOT NULL, day TEXT NOT NULL, value REAL NOT NULL, batch INTEGER NOT NULL DEFAULT 0,"
        " PRIMARY KEY (what, day)) WITHOUT ROWID",
        "CREATE TABLE health_notes (day TEXT PRIMARY KEY, text TEXT NOT NULL, batch INTEGER NOT NULL DEFAULT 0) WITHOUT ROWID",
        "CREATE TABLE health_trackers (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, kind TEXT NOT NULL, unit TEXT NOT NULL,"
        " icon TEXT NOT NULL, colour TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0)",
        "CREATE TABLE health_cups (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, amount INTEGER NOT NULL, icon TEXT NOT NULL)",
        # From ``since`` on. So a new goal changes nothing about the days before.
        "CREATE TABLE health_goals (what TEXT NOT NULL, since TEXT NOT NULL, low REAL, high REAL, PRIMARY KEY (what, since)) WITHOUT ROWID",
        "CREATE TABLE health_habits (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, kind TEXT NOT NULL, began TEXT NOT NULL,"
        " reason TEXT NOT NULL, helps TEXT NOT NULL, icon TEXT NOT NULL, colour TEXT NOT NULL, told INTEGER NOT NULL DEFAULT 0,"
        " archived INTEGER NOT NULL DEFAULT 0)",
        # Times without something that are over. The present one is in the habit itself.
        "CREATE TABLE health_runs (id INTEGER PRIMARY KEY AUTOINCREMENT, habit INTEGER NOT NULL REFERENCES health_habits (id) ON DELETE CASCADE,"
        " began TEXT NOT NULL, ended TEXT NOT NULL, note TEXT NOT NULL)",
        "CREATE INDEX health_runs_habit ON health_runs (habit, ended)",
        "CREATE TABLE health_urges (id INTEGER PRIMARY KEY AUTOINCREMENT, habit INTEGER NOT NULL REFERENCES health_habits (id) ON DELETE CASCADE,"
        " at TEXT NOT NULL, strength INTEGER NOT NULL, trigger TEXT NOT NULL, note TEXT NOT NULL)",
        "CREATE INDEX health_urges_habit ON health_urges (habit, at)",
        "CREATE TABLE health_ticks (habit INTEGER NOT NULL REFERENCES health_habits (id) ON DELETE CASCADE, day TEXT NOT NULL,"
        " PRIMARY KEY (habit, day)) WITHOUT ROWID",
    ),
    # 1.11.0: a habit can be shown to somebody. After a backup was restored, the same number may be another habit.
    (
        "ALTER TABLE health_habits ADD COLUMN mark TEXT NOT NULL DEFAULT ''",
        "UPDATE health_habits SET mark = lower(hex(randomblob(8)))",
    ),
)  # fmt: skip
