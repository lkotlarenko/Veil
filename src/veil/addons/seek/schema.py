# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tables and limits of Seek. A step that was released never changes."""

from veil.core.database import Migration

MAX_LENSES, MAX_SAVED, MAX_PINS, MAX_SHORTCUTS = 30, 500, 5000, 200
MAX_HISTORY = 500
MAX_NAME = 60

MIGRATIONS: tuple[Migration, ...] = (
    (
        "CREATE TABLE seek_lenses (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE COLLATE NOCASE, content TEXT NOT NULL)",
        "CREATE TABLE seek_saved (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, question TEXT NOT NULL, added REAL NOT NULL, UNIQUE (question))",
        "CREATE TABLE seek_pins (id INTEGER PRIMARY KEY AUTOINCREMENT, collection TEXT NOT NULL, kind TEXT NOT NULL, url TEXT NOT NULL, title TEXT NOT NULL,"
        " text TEXT NOT NULL, preview TEXT NOT NULL, picture TEXT NOT NULL, added REAL NOT NULL, UNIQUE (collection, url, picture))",
        "CREATE INDEX seek_pins_order ON seek_pins (collection, id DESC)",
        "CREATE TABLE seek_shortcuts (short TEXT PRIMARY KEY, name TEXT NOT NULL, address TEXT NOT NULL)",
        "CREATE TABLE seek_history (id INTEGER PRIMARY KEY AUTOINCREMENT, words TEXT NOT NULL, kind TEXT NOT NULL, added REAL NOT NULL, UNIQUE (words, kind))",
    ),
)
