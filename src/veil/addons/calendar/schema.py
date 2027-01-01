# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tables of Calendar, and what everything in it is limited to."""

from __future__ import annotations

from veil.core.database import Migration

# A source is an account or an address elsewhere. Its address and password are only in security/secrets.py, because the
# address alone often opens a private calendar. ``every`` counts minutes, and 0 means that only people update it.
#
# An event with an empty ``moment`` is the event itself. One with a moment replaces a single repeat, and the moment is when that
# one would have begun. ``first`` and ``last`` are the days between which it can appear, one day larger for other time zones.
# ``raw`` keeps what Veil does not understand, so that it is still there when an event goes back to its server.
#
# ``calendar_objects`` is the state of an event at its server: ``waiting`` tells what the server does not know yet.
MIGRATIONS: tuple[Migration, ...] = (
    (
        "CREATE TABLE calendar_sources (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, name TEXT NOT NULL, host TEXT NOT NULL,"
        " user TEXT NOT NULL, home INTEGER NOT NULL, every INTEGER NOT NULL, tried REAL NOT NULL, synced REAL NOT NULL, problem TEXT NOT NULL,"
        " stopped INTEGER NOT NULL, mark TEXT NOT NULL)",
        "CREATE TABLE calendar_calendars (id INTEGER PRIMARY KEY AUTOINCREMENT, source INTEGER REFERENCES calendar_sources (id) ON DELETE CASCADE,"
        " name TEXT NOT NULL, colour TEXT NOT NULL, shown INTEGER NOT NULL, remind INTEGER NOT NULL, writable INTEGER NOT NULL,"
        " place TEXT NOT NULL, mark TEXT NOT NULL)",
        "CREATE TABLE calendar_events (id INTEGER PRIMARY KEY AUTOINCREMENT, calendar INTEGER NOT NULL REFERENCES calendar_calendars (id) ON DELETE CASCADE,"
        " uid TEXT NOT NULL, moment TEXT NOT NULL, title TEXT NOT NULL, place TEXT NOT NULL, note TEXT NOT NULL, all_day INTEGER NOT NULL,"
        " start TEXT NOT NULL, finish TEXT NOT NULL, zone TEXT NOT NULL, rule TEXT NOT NULL, skipped TEXT NOT NULL, more TEXT NOT NULL,"
        " reminders TEXT NOT NULL, first TEXT NOT NULL, last TEXT NOT NULL, raw TEXT NOT NULL, UNIQUE (calendar, uid, moment))",
        "CREATE INDEX calendar_events_by_day ON calendar_events (last, first)",
        "CREATE TABLE calendar_objects (calendar INTEGER NOT NULL REFERENCES calendar_calendars (id) ON DELETE CASCADE, uid TEXT NOT NULL,"
        " href TEXT NOT NULL, etag TEXT NOT NULL, waiting TEXT NOT NULL, PRIMARY KEY (calendar, uid)) WITHOUT ROWID",
        "CREATE TABLE calendar_zones (calendar INTEGER NOT NULL REFERENCES calendar_calendars (id) ON DELETE CASCADE, name TEXT NOT NULL,"
        " described TEXT NOT NULL, PRIMARY KEY (calendar, name)) WITHOUT ROWID",
        "CREATE TABLE calendar_overlays (source TEXT NOT NULL, feed TEXT NOT NULL, colour TEXT NOT NULL, PRIMARY KEY (source, feed)) WITHOUT ROWID",
    ),
    # 2.3.0: days that somebody counts down to. One of every year is the day on which it began.
    (
        "CREATE TABLE calendar_countdowns (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, day TEXT NOT NULL, yearly INTEGER NOT NULL)",
    ),
)
MAX_CALENDARS, MAX_SOURCES = 100, 20
MAX_COUNTDOWNS = 50
MAX_EVENTS = 30_000  # Of one calendar.
MAX_SHOWN = 5000  # At once.
MAX_DAYS = 400  # That a page can ask for at once.
MAX_NAME, MAX_TITLE, MAX_PLACE, MAX_NOTE = 100, 500, 500, 20_000
MAX_RAW = 200_000
MAX_UID = 500
MAX_REMINDERS = 5
EARLIEST, LATEST = (
    -24 * 60,
    28 * 24 * 60,
)  # Minutes before the start. Of a whole day, reminders can come later than its start.
FIRST_YEAR, LAST_YEAR = 1900, 2200
COLOURS = ("red", "orange", "yellow", "green", "teal", "blue", "purple", "pink", "gray")
EVERY = (0, 15, 60, 360, 1440)  # Minutes between two updates.
