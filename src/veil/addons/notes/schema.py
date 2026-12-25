# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tables of Notes. Released migrations never change."""

from __future__ import annotations

from veil.core.database import Migration

_NOTES: Migration = (
    "CREATE TABLE notes_notes (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, body TEXT NOT NULL,"
    " folder TEXT NOT NULL, tags TEXT NOT NULL, pinned INTEGER NOT NULL, created REAL NOT NULL, changed REAL NOT NULL,"
    " version INTEGER NOT NULL, words TEXT NOT NULL)",
    "CREATE INDEX notes_by_change ON notes_notes (pinned, changed)",
    "CREATE TABLE notes_clips (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, pinned INTEGER NOT NULL,"
    " created REAL NOT NULL, expires REAL)",
)

_IMAGES: Migration = (
    "CREATE TABLE notes_images (id TEXT PRIMARY KEY, name TEXT NOT NULL, ending TEXT NOT NULL, size INTEGER NOT NULL,"
    " width INTEGER NOT NULL, height INTEGER NOT NULL, created REAL NOT NULL, loose REAL) WITHOUT ROWID",
    "CREATE TABLE notes_shown (note INTEGER NOT NULL REFERENCES notes_notes (id) ON DELETE CASCADE, image TEXT NOT NULL,"
    " PRIMARY KEY (note, image)) WITHOUT ROWID",
    "CREATE INDEX notes_shown_by_image ON notes_shown (image)",
    "ALTER TABLE notes_clips ADD COLUMN image TEXT NOT NULL DEFAULT ''",
)

_MOVING: Migration = ("ALTER TABLE notes_images ADD COLUMN moving INTEGER NOT NULL DEFAULT 0",)

_SOUNDS: Migration = (
    "CREATE TABLE notes_sounds (id TEXT PRIMARY KEY, name TEXT NOT NULL, ending TEXT NOT NULL, size INTEGER NOT NULL,"
    " seconds REAL NOT NULL, heard INTEGER NOT NULL, text TEXT NOT NULL, created REAL NOT NULL, loose REAL)",
    "CREATE TABLE notes_heard (note INTEGER NOT NULL REFERENCES notes_notes (id) ON DELETE CASCADE, sound TEXT NOT NULL,"
    " PRIMARY KEY (note, sound)) WITHOUT ROWID",
    "CREATE INDEX notes_heard_by_sound ON notes_heard (sound)",
    "ALTER TABLE notes_clips ADD COLUMN sound TEXT NOT NULL DEFAULT ''",
)

MIGRATIONS: tuple[Migration, ...] = (_NOTES, _IMAGES, _MOVING, _SOUNDS)
