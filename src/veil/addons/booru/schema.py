# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tables of Boards. Released migrations never change."""

from __future__ import annotations

from veil.core.database import Migration

_SOURCES: tuple[Migration, ...] = (
    ("CREATE TABLE booru_sources (id TEXT PRIMARY KEY, alias TEXT NOT NULL, source_url TEXT NOT NULL,"
     " source_img_path TEXT NOT NULL, api TEXT NOT NULL DEFAULT '', api_host TEXT NOT NULL DEFAULT '',"
     " api_requires_key INTEGER NOT NULL DEFAULT 0, enabled INTEGER NOT NULL DEFAULT 1) WITHOUT ROWID",),
)  # fmt: skip

_LIBRARY: Migration = (
    "CREATE TABLE booru_saved (source TEXT NOT NULL, url TEXT NOT NULL, item TEXT NOT NULL,"
    " created REAL NOT NULL, PRIMARY KEY (source, url)) WITHOUT ROWID",
    "CREATE TABLE booru_pinned (source TEXT NOT NULL, tags TEXT NOT NULL, created REAL NOT NULL,"
    " PRIMARY KEY (source, tags)) WITHOUT ROWID",
    "CREATE TABLE booru_avoid (source TEXT PRIMARY KEY, tags TEXT NOT NULL) WITHOUT ROWID",
)

# Where a site that also works without a key answers with one. It only counts while there is a key, see sources.py.
_KEYS: Migration = ("ALTER TABLE booru_sources ADD COLUMN key_host TEXT NOT NULL DEFAULT ''",)

# How a site wants the key, see KEY_WAYS in definition.py.
_WAYS: Migration = ("ALTER TABLE booru_sources ADD COLUMN key_way TEXT NOT NULL DEFAULT ''",)

# The folder for saved posts as files, as the id of a shared folder. Without one, it is the default folder.
_FAVORITES: Migration = (
    "CREATE TABLE booru_favorites (one INTEGER PRIMARY KEY CHECK (one = 1), folder TEXT NOT NULL) WITHOUT ROWID",
)

MIGRATIONS: tuple[Migration, ...] = (*_SOURCES, _LIBRARY, _KEYS, _WAYS, _FAVORITES)
