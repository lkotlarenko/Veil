# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the web search keeps for each person. A step that was released never changes."""

from veil.core.database import Migration

MIGRATIONS: tuple[Migration, ...] = (
    (
        "CREATE TABLE web_engines (id TEXT PRIMARY KEY, name TEXT NOT NULL, form TEXT NOT NULL, address TEXT NOT NULL, short TEXT NOT NULL, kinds TEXT NOT NULL,"
        " weight REAL NOT NULL DEFAULT 1, active INTEGER NOT NULL DEFAULT 1, created REAL NOT NULL)",
        "CREATE TABLE web_rules (site TEXT PRIMARY KEY, rule INTEGER NOT NULL)",
    ),
)
