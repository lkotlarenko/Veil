# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tables of Books, and how much fits into them."""

from __future__ import annotations

from veil.core.database import Migration

MAX_BOOKS = 50_000
MAX_GONE = 20_000  # Books whose file is gone, but which somebody read, rated or marked.
MAX_SHELVES = 200
MAX_ON_SHELF = 5000
MAX_NAME = 120
MAX_TEXT = 300  # Of a title, an author or a series.
MAX_REVIEW = 5000
MAX_MARKS = 5000  # Of one book.
MAX_ALL_MARKS = 200_000
MAX_QUOTE = 4000
MAX_NOTE = 4000
MAX_DAYS = 200_000  # Rows of the reading history: one for each book and day.
MAX_GOAL = 1000

# A book keeps its row and its number when its file moves, or when it is away for a while. So marks, shelves and the history stay.
MIGRATIONS: tuple[Migration, ...] = (
    (
        "CREATE TABLE books_folders (id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE)",
        "CREATE TABLE books_items (id INTEGER PRIMARY KEY, folder INTEGER NOT NULL REFERENCES books_folders (id),"
        " relative TEXT NOT NULL, directory TEXT NOT NULL, size INTEGER NOT NULL, modified REAL NOT NULL,"
        " gone INTEGER NOT NULL DEFAULT 0, looked INTEGER NOT NULL DEFAULT 0, broken TEXT NOT NULL DEFAULT '',"
        " title TEXT NOT NULL, sort TEXT NOT NULL, search TEXT NOT NULL, added REAL NOT NULL,"
        " author TEXT NOT NULL DEFAULT '', series TEXT NOT NULL DEFAULT '', place REAL NOT NULL DEFAULT 0, language TEXT NOT NULL DEFAULT '',"
        " publisher TEXT NOT NULL DEFAULT '', year INTEGER NOT NULL DEFAULT 0, about TEXT NOT NULL DEFAULT '', cover INTEGER NOT NULL DEFAULT 0,"
        " pages INTEGER NOT NULL DEFAULT 0, letters INTEGER NOT NULL DEFAULT 0, own TEXT NOT NULL DEFAULT '{}',"
        " status TEXT NOT NULL DEFAULT '', rating INTEGER NOT NULL DEFAULT 0, review TEXT NOT NULL DEFAULT '', started TEXT NOT NULL DEFAULT '',"
        " opened REAL NOT NULL DEFAULT 0, section INTEGER NOT NULL DEFAULT 0, letter INTEGER NOT NULL DEFAULT 0, percent REAL NOT NULL DEFAULT 0,"
        " seconds REAL NOT NULL DEFAULT 0, touched REAL NOT NULL DEFAULT 0, UNIQUE (folder, relative))",
        "CREATE INDEX books_items_place ON books_items (folder, directory)",
        "CREATE INDEX books_items_opened ON books_items (opened)",
        "CREATE TABLE books_done (book INTEGER NOT NULL REFERENCES books_items (id) ON DELETE CASCADE, day TEXT NOT NULL, PRIMARY KEY (book, day)) WITHOUT ROWID",
        "CREATE TABLE books_shelves (id INTEGER PRIMARY KEY, name TEXT NOT NULL, created REAL NOT NULL)",
        "CREATE TABLE books_on (shelf INTEGER NOT NULL REFERENCES books_shelves (id) ON DELETE CASCADE,"
        " book INTEGER NOT NULL REFERENCES books_items (id) ON DELETE CASCADE, position INTEGER NOT NULL, PRIMARY KEY (shelf, book)) WITHOUT ROWID",
        "CREATE INDEX books_on_book ON books_on (book)",
        "CREATE TABLE books_marks (id INTEGER PRIMARY KEY, book INTEGER NOT NULL REFERENCES books_items (id) ON DELETE CASCADE, kind TEXT NOT NULL,"
        " section INTEGER NOT NULL, start INTEGER NOT NULL, finish INTEGER NOT NULL, quote TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',"
        " colour TEXT NOT NULL DEFAULT '', created REAL NOT NULL, changed REAL NOT NULL)",
        "CREATE INDEX books_marks_book ON books_marks (book, section, start)",
        "CREATE TABLE books_days (day TEXT NOT NULL, book INTEGER NOT NULL REFERENCES books_items (id) ON DELETE CASCADE,"
        " seconds REAL NOT NULL, PRIMARY KEY (day, book)) WITHOUT ROWID",
        "CREATE TABLE books_goals (year INTEGER PRIMARY KEY, books INTEGER NOT NULL)",
    ),
    ("ALTER TABLE books_days ADD COLUMN pages REAL NOT NULL DEFAULT 0",),
)
