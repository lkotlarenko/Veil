# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tables and limits of Feeds. A step that was released never changes."""

from veil.core.database import Migration

MAX_FEEDS, MAX_FOLDERS = 500, 50
MAX_ARTICLES = 60_000  # Of all feeds together.
MAX_STARRED = 5000
MAX_TITLE, MAX_NAME = 400, 60

# ``added`` and ``read`` are moments, and 0 means not at all. ``seen`` tells when an article was last in its feed.
MIGRATIONS: tuple[Migration, ...] = (
    (
        "CREATE TABLE feeds_folders (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE COLLATE NOCASE)",
        "CREATE TABLE feeds_feeds (id INTEGER PRIMARY KEY AUTOINCREMENT, address TEXT NOT NULL UNIQUE, title TEXT NOT NULL, own_title TEXT NOT NULL DEFAULT '',"
        " site TEXT NOT NULL DEFAULT '', icon TEXT NOT NULL DEFAULT '', folder INTEGER REFERENCES feeds_folders (id) ON DELETE SET NULL,"
        " whole INTEGER NOT NULL DEFAULT 0, etag TEXT NOT NULL DEFAULT '', modified TEXT NOT NULL DEFAULT '', checked REAL NOT NULL DEFAULT 0,"
        " next REAL NOT NULL DEFAULT 0, failures INTEGER NOT NULL DEFAULT 0, problem TEXT NOT NULL DEFAULT '', added REAL NOT NULL)",
        "CREATE TABLE feeds_items (id INTEGER PRIMARY KEY AUTOINCREMENT, feed INTEGER NOT NULL REFERENCES feeds_feeds (id) ON DELETE CASCADE, key TEXT NOT NULL,"
        " title TEXT NOT NULL, author TEXT NOT NULL, link TEXT NOT NULL, excerpt TEXT NOT NULL, picture INTEGER NOT NULL DEFAULT -1, files TEXT NOT NULL,"
        " published REAL NOT NULL, added REAL NOT NULL, seen REAL NOT NULL, mark TEXT NOT NULL, read REAL NOT NULL DEFAULT 0, starred REAL NOT NULL DEFAULT 0,"
        " whole INTEGER NOT NULL DEFAULT 0,"
        " UNIQUE (feed, key))",
        "CREATE INDEX feeds_items_order ON feeds_items (published DESC, id DESC)",
        "CREATE INDEX feeds_items_unread ON feeds_items (feed, read)",
        "CREATE TABLE feeds_texts (item INTEGER PRIMARY KEY REFERENCES feeds_items (id) ON DELETE CASCADE, words TEXT NOT NULL, content TEXT NOT NULL,"
        " pictures TEXT NOT NULL)",
    ),
)
