# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tables of Drop. Released migrations never change."""

from __future__ import annotations

from veil.core.database import Migration

_FILES: Migration = (
    "CREATE TABLE drop_files (id TEXT PRIMARY KEY, name TEXT NOT NULL, size INTEGER NOT NULL,"
    " state TEXT NOT NULL, created REAL NOT NULL, expires REAL) WITHOUT ROWID",
)

_WHO: Migration = (
    "ALTER TABLE drop_files ADD COLUMN who TEXT NOT NULL DEFAULT ''",
)  # In the Drop of a household.

_CLOUD: Migration = (
    "ALTER TABLE drop_files ADD COLUMN service TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE drop_files ADD COLUMN stored INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE drop_files ADD COLUMN here INTEGER NOT NULL DEFAULT 1",
    "ALTER TABLE drop_files ADD COLUMN until REAL",
)

MIGRATIONS: tuple[Migration, ...] = (_FILES, _CLOUD, _WHO)
