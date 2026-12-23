# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tables of Folio and its limits.

A work is a series or a single book, and a chapter is what somebody opens: a file, a folder with
pictures or a chapter from the internet. ``origin`` says where a work comes from: ``folder``, ``own``
for files that were handed to Folio, ``feed:<id>`` for a catalog or ``ext:<id>`` for an extension.
"""

from __future__ import annotations

from veil.core.database import Migration

MIGRATIONS: tuple[Migration, ...] = (
    (
        "CREATE TABLE folio_folders (id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE)",
        # ``kept`` is 1 for works in the library. Others are only remembered for a while.
        "CREATE TABLE folio_works (id INTEGER PRIMARY KEY AUTOINCREMENT, origin TEXT NOT NULL, key TEXT NOT NULL,"
        " title TEXT NOT NULL, sort TEXT NOT NULL, search TEXT NOT NULL, people TEXT NOT NULL DEFAULT '[]',"
        " about TEXT NOT NULL DEFAULT '', tags TEXT NOT NULL DEFAULT '[]', state TEXT NOT NULL DEFAULT '',"
        " rating INTEGER NOT NULL DEFAULT 0, mode TEXT NOT NULL DEFAULT '', link TEXT NOT NULL DEFAULT '',"
        " cover TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',"
        " chosen_mode TEXT NOT NULL DEFAULT '', kept INTEGER NOT NULL DEFAULT 1, added REAL NOT NULL,"
        " opened REAL NOT NULL DEFAULT 0, changed REAL NOT NULL DEFAULT 0, checked REAL NOT NULL DEFAULT 0,"
        " extra TEXT NOT NULL DEFAULT '',"
        " UNIQUE (origin, key))",
        "CREATE INDEX folio_works_by_title ON folio_works (kept, sort)",
        "CREATE INDEX folio_works_by_use ON folio_works (opened)",
        # ``place`` is the order for reading. ``gone`` chapters are only kept for what the reader did with them.
        "CREATE TABLE folio_chapters (id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " work INTEGER NOT NULL REFERENCES folio_works (id) ON DELETE CASCADE, key TEXT NOT NULL,"
        " title TEXT NOT NULL DEFAULT '', number REAL, volume REAL, place INTEGER NOT NULL DEFAULT 0,"
        " language TEXT NOT NULL DEFAULT '', team TEXT NOT NULL DEFAULT '', published REAL NOT NULL DEFAULT 0,"
        " link TEXT NOT NULL DEFAULT '', locked INTEGER NOT NULL DEFAULT 0, kind TEXT NOT NULL,"
        " size INTEGER NOT NULL DEFAULT 0, modified REAL NOT NULL DEFAULT 0, pages INTEGER NOT NULL DEFAULT 0,"
        " front INTEGER NOT NULL DEFAULT 0,"
        " known INTEGER NOT NULL DEFAULT 0, problem TEXT NOT NULL DEFAULT '', file TEXT NOT NULL DEFAULT '',"
        " gone INTEGER NOT NULL DEFAULT 0, page INTEGER NOT NULL DEFAULT 0, read INTEGER NOT NULL DEFAULT 0,"
        " opened REAL NOT NULL DEFAULT 0, added REAL NOT NULL, extra TEXT NOT NULL DEFAULT '', UNIQUE (work, key))",
        "CREATE INDEX folio_chapters_in_order ON folio_chapters (work, gone, place)",
        "CREATE INDEX folio_chapters_by_use ON folio_chapters (opened) WHERE opened > 0",
        "CREATE INDEX folio_chapters_unknown ON folio_chapters (id) WHERE known = 0",
        "CREATE TABLE folio_shelves (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL COLLATE NOCASE UNIQUE,"
        " place INTEGER NOT NULL)",
        "CREATE TABLE folio_shelved (shelf INTEGER NOT NULL REFERENCES folio_shelves (id) ON DELETE CASCADE,"
        " work INTEGER NOT NULL REFERENCES folio_works (id) ON DELETE CASCADE, PRIMARY KEY (shelf, work))"
        " WITHOUT ROWID",
        "CREATE INDEX folio_shelved_by_work ON folio_shelved (work)",
        "CREATE TABLE folio_marks (id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " chapter INTEGER NOT NULL REFERENCES folio_chapters (id) ON DELETE CASCADE, page INTEGER NOT NULL,"
        " note TEXT NOT NULL DEFAULT '', created REAL NOT NULL, UNIQUE (chapter, page))",
        # Files that Folio keeps itself. On the disk they only have this random id.
        "CREATE TABLE folio_files (id TEXT PRIMARY KEY, kind TEXT NOT NULL, size INTEGER NOT NULL,"
        " state TEXT NOT NULL, created REAL NOT NULL) WITHOUT ROWID",
        # Catalogs on the internet. Their passwords are among the secrets of Veil. A page only learns the ids of
        # places in a catalog, never sends an address.
        "CREATE TABLE folio_feeds (id TEXT PRIMARY KEY, name TEXT NOT NULL, url TEXT NOT NULL, user TEXT NOT NULL,"
        " added REAL NOT NULL) WITHOUT ROWID",
        "CREATE TABLE folio_places (id TEXT PRIMARY KEY, feed TEXT NOT NULL REFERENCES folio_feeds (id)"
        " ON DELETE CASCADE, address TEXT NOT NULL, used REAL NOT NULL) WITHOUT ROWID",
        "CREATE INDEX folio_places_by_use ON folio_places (used)",
        # Extensions for sites, and the repositories where they come from. What an extension keeps, such as a
        # login, is among the secrets of Veil.
        "CREATE TABLE folio_repositories (id TEXT PRIMARY KEY, name TEXT NOT NULL, url TEXT NOT NULL,"
        " added REAL NOT NULL) WITHOUT ROWID",
        "CREATE TABLE folio_extensions (id TEXT PRIMARY KEY, name TEXT NOT NULL, version INTEGER NOT NULL,"
        " about TEXT NOT NULL, repository TEXT NOT NULL, folder TEXT NOT NULL, added REAL NOT NULL,"
        " updated REAL NOT NULL) WITHOUT ROWID",
    ),
)

LOCAL = ("folder", "own")
STATUSES = ("reading", "planned", "completed", "paused", "dropped")
# Right to left like manga, left to right like comics, or one long strip.
MODES = ("rtl", "ltr", "strip")
# How a series is going on, as far as its source knows.
STATES = ("", "ongoing", "completed", "cancelled", "hiatus")
MAX_WORKS = 50_000
MAX_CHAPTERS = 200_000
MAX_WORK_CHAPTERS = 10_000
MAX_PAGES = 5000
MAX_SHELVES = 100
MAX_MARKS = 10_000
MAX_NAME = 100
MAX_NOTES = 20_000
MAX_NOTE = 2000
MAX_TITLE = 500
MAX_ABOUT = 10_000
MAX_FEEDS = 50
MAX_PLACES = 20_000
MAX_REPOSITORIES = 30
MAX_EXTENSIONS = 300
MAX_VISITED = 3000  # Works that somebody only looked at.
MAX_LIST = 200  # Works that a page gets at once.
