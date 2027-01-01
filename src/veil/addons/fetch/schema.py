# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tables of Fetch. Released migrations never change."""

from __future__ import annotations

from veil.core.database import Migration

_LIST: Migration = (
    "CREATE TABLE fetch_packages (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, place INTEGER NOT NULL,"
    " root TEXT NOT NULL, inside TEXT NOT NULL, keeper TEXT NOT NULL, created REAL NOT NULL)",
    "CREATE TABLE fetch_items (id INTEGER PRIMARY KEY AUTOINCREMENT, place INTEGER NOT NULL, token TEXT NOT NULL UNIQUE,"
    " package INTEGER NOT NULL REFERENCES fetch_packages (id) ON DELETE CASCADE, url TEXT NOT NULL, name TEXT NOT NULL,"
    " size INTEGER NOT NULL, loaded INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',"
    " tag TEXT NOT NULL DEFAULT '', parts TEXT NOT NULL DEFAULT '[]', checksum TEXT NOT NULL DEFAULT '',"
    " checked TEXT NOT NULL DEFAULT '', unpack INTEGER NOT NULL DEFAULT 0, speed INTEGER NOT NULL DEFAULT 0,"
    " file TEXT NOT NULL DEFAULT '', unpacked TEXT NOT NULL DEFAULT '', finished REAL)",
    "CREATE INDEX fetch_items_by_package ON fetch_items (package, place)",
)

# 0 means as many as the settings say.
_CONNECTIONS: Migration = ("ALTER TABLE fetch_items ADD COLUMN connections INTEGER NOT NULL DEFAULT 0",)

# The page on which the file was found. Its site may want to know it, and tells the new address of an old file.
_PAGE: Migration = ("ALTER TABLE fetch_items ADD COLUMN page TEXT NOT NULL DEFAULT ''",)

MIGRATIONS: tuple[Migration, ...] = (_LIST, _CONNECTIONS, _PAGE)
