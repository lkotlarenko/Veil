# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tables of Scan. Released migrations never change."""

from __future__ import annotations

from veil.core.database import Migration

_PAGES: Migration = (
    "CREATE TABLE scan_documents (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, created REAL NOT NULL, changed REAL NOT NULL)",
    "CREATE TABLE scan_pages (id INTEGER PRIMARY KEY AUTOINCREMENT, document INTEGER NOT NULL, place INTEGER NOT NULL,"
    " version INTEGER NOT NULL, recipe TEXT NOT NULL, size INTEGER NOT NULL, created REAL NOT NULL)",
    "CREATE INDEX scan_by_document ON scan_pages (document, place)",
)

_TEXTS: Migration = (
    "CREATE TABLE scan_texts (page INTEGER PRIMARY KEY, version INTEGER NOT NULL, languages TEXT NOT NULL, width INTEGER NOT NULL,"
    " height INTEGER NOT NULL, text TEXT NOT NULL, search TEXT NOT NULL, lines TEXT NOT NULL, size INTEGER NOT NULL, made REAL NOT NULL)",
    "CREATE TABLE scan_languages (id TEXT PRIMARY KEY, place INTEGER NOT NULL)",
)

MIGRATIONS: tuple[Migration, ...] = (_PAGES, _TEXTS)
