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

# Links that wait in batches until somebody starts them. ``asked`` is the link as it was pasted, ``page`` where the file was found.
_COLLECTOR: Migration = (
    "CREATE TABLE fetch_batches (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, created REAL NOT NULL)",
    "CREATE TABLE fetch_links (id INTEGER PRIMARY KEY AUTOINCREMENT, batch INTEGER NOT NULL REFERENCES fetch_batches (id)"
    " ON DELETE CASCADE, place INTEGER NOT NULL, asked TEXT NOT NULL, url TEXT NOT NULL, page TEXT NOT NULL, name TEXT NOT NULL,"
    " size INTEGER NOT NULL, checksum TEXT NOT NULL, state TEXT NOT NULL, note TEXT NOT NULL, login INTEGER NOT NULL,"
    " maybe INTEGER NOT NULL, chosen INTEGER NOT NULL)",
    "CREATE INDEX fetch_links_by_batch ON fetch_links (batch, place)",
    # Where files of a website went the last time. This belongs to the settings of a person, so it is part of a backup.
    "CREATE TABLE fetch_sites (site TEXT PRIMARY KEY, kind TEXT NOT NULL, place TEXT NOT NULL, chosen REAL NOT NULL)",
    "ALTER TABLE fetch_items ADD COLUMN login INTEGER NOT NULL DEFAULT 0",  # Whether the site wants to know who asks.
)

MIGRATIONS: tuple[Migration, ...] = (_LIST, _CONNECTIONS, _PAGE, _COLLECTOR)
