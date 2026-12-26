# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tables of Docs. Released migrations never change."""

from __future__ import annotations

from veil.core.database import Migration

_DOCS: Migration = (
    "CREATE TABLE docs_documents (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, body TEXT NOT NULL, look TEXT NOT NULL,"
    " folder TEXT NOT NULL, pinned INTEGER NOT NULL, created REAL NOT NULL, changed REAL NOT NULL, version INTEGER NOT NULL,"
    " excerpt TEXT NOT NULL, words TEXT NOT NULL)",
    "CREATE INDEX docs_by_change ON docs_documents (pinned, changed)",
    "CREATE TABLE docs_versions (id INTEGER PRIMARY KEY AUTOINCREMENT, document INTEGER NOT NULL REFERENCES docs_documents (id) ON DELETE CASCADE,"
    " name TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL, look TEXT NOT NULL, created REAL NOT NULL)",
    "CREATE INDEX docs_versions_by_document ON docs_versions (document, created)",
    "CREATE TABLE docs_papers (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, body TEXT NOT NULL, folder TEXT NOT NULL,"
    " pinned INTEGER NOT NULL, created REAL NOT NULL, changed REAL NOT NULL, version INTEGER NOT NULL, words TEXT NOT NULL)",
    "CREATE TABLE docs_sources (id TEXT PRIMARY KEY, paper INTEGER NOT NULL REFERENCES docs_papers (id) ON DELETE CASCADE,"
    " place INTEGER NOT NULL, name TEXT NOT NULL, size INTEGER NOT NULL, about TEXT NOT NULL) WITHOUT ROWID",
    "CREATE INDEX docs_sources_by_paper ON docs_sources (paper, place)",
    "CREATE TABLE docs_pictures (id TEXT PRIMARY KEY, kind TEXT NOT NULL, size INTEGER NOT NULL, width INTEGER NOT NULL,"
    " height INTEGER NOT NULL, created REAL NOT NULL) WITHOUT ROWID",
    "CREATE TABLE docs_shown (document INTEGER NOT NULL REFERENCES docs_documents (id) ON DELETE CASCADE, picture TEXT NOT NULL,"
    " PRIMARY KEY (document, picture)) WITHOUT ROWID",
    "CREATE TABLE docs_placed (paper INTEGER NOT NULL REFERENCES docs_papers (id) ON DELETE CASCADE, picture TEXT NOT NULL,"
    " PRIMARY KEY (paper, picture)) WITHOUT ROWID",
    "CREATE TABLE docs_signatures (id INTEGER PRIMARY KEY AUTOINCREMENT, body TEXT NOT NULL, created REAL NOT NULL)",
)

MIGRATIONS: tuple[Migration, ...] = (_DOCS,)
