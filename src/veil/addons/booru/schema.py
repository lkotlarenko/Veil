# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tables of the Booru Explorer. Released migrations never change."""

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

MIGRATIONS: tuple[Migration, ...] = (*_SOURCES, _LIBRARY)
