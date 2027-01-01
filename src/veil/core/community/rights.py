# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the owner takes away from an addon by other people, and what such an addon tried without being allowed to."""

from __future__ import annotations

import time
from collections.abc import Callable, Collection
from dataclasses import fields, replace
from typing import Any

from veil.core.capabilities import Capabilities, Manifest
from veil.core.database import Database

MOST_REFUSED = 50  # Different ones, for each addon.
MAX_DETAIL = 200
# Without these, an addon has no place for what is its own. They reach nothing else, so there is nothing to take away.
NEEDED = {"storage", "database", "library"}
LINKS = "accepts_links"  # Not a permission, but it can be taken away like one.
OPTIONAL = {field.name for field in fields(Capabilities)} - NEEDED | {LINKS}
_USUAL = Capabilities()
# What an addon says about itself goes together with the permission for it.
_BELONGS: dict[str, tuple[str, ...]] = {
    "input_files": ("accepts",), "badge": ("widgets",), "tools": ("tools",), "notifications": ("notifications",),
    "dates": ("dates",), "measures": ("measures",), LINKS: (LINKS,),
}  # fmt: skip
_KINDS = {"services": "service", "folders": "folders"}


def without(manifest: Manifest, revoked: Collection[str]) -> Manifest:
    """Return the same description as if the addon had never asked for these permissions."""
    taken = OPTIONAL & set(revoked)
    if not taken:
        return manifest
    rights = {name: getattr(_USUAL, name) for name in taken - {LINKS}}
    if "network" in taken:
        rights["resolve_links"] = ()
    gone: dict[str, Any] = {}
    for name in taken:
        for about in _BELONGS.get(name, ()):
            gone[about] = None if about.startswith("accepts") else ()
    kinds = {_KINDS[name] for name in taken if name in _KINDS}
    return replace(
        manifest, capabilities=replace(manifest.capabilities, **rights), **gone,
        settings=tuple(setting for setting in manifest.settings if setting.kind not in kinds),
    )  # fmt: skip


class Refused:
    """Remembers what addons tried. It counts the same attempt only once every second, so that none can wear out the disk."""

    def __init__(self, database: Database, clock: Callable[[], float] = time.time) -> None:
        self._database = database
        self._clock = clock
        self._last: dict[tuple[str, str, str], float] = {}

    def note(self, addon: str, permission: str, detail: str = "") -> None:
        detail = "".join(letter for letter in detail if letter.isprintable())[:MAX_DETAIL]
        key, now = (addon, permission, detail), self._clock()
        if abs(now - self._last.get(key, 0.0)) < 1:
            return
        if len(self._last) > 500:
            self._last.clear()
        self._last[key] = now
        with self._database.transaction():
            self._database.write(
                "INSERT INTO community_refused VALUES (?, ?, ?, 1, ?) ON CONFLICT (addon, permission, detail)"
                " DO UPDATE SET times = times + 1, at = excluded.at", addon, permission, detail, now,
            )  # fmt: skip
            self._database.write(
                "DELETE FROM community_refused WHERE addon = ? AND (permission, detail) NOT IN (SELECT permission, detail"
                " FROM community_refused WHERE addon = ? ORDER BY at DESC LIMIT ?)", addon, addon, MOST_REFUSED,
            )  # fmt: skip

    def all(self, addon: str) -> list[dict[str, Any]]:
        rows = self._database.read("SELECT * FROM community_refused WHERE addon = ? ORDER BY at DESC", addon)
        return [{"permission": row["permission"], "detail": row["detail"], "times": row["times"], "at": row["at"]} for row in rows]  # fmt: skip

    def crashed(self, addon: str) -> None:
        self._database.write(
            "INSERT INTO community_crashes VALUES (?, 1, ?) ON CONFLICT (addon) DO UPDATE SET times = times + 1, at = excluded.at",
            addon, self._clock(),
        )  # fmt: skip

    def crashes(self, addon: str) -> dict[str, Any]:
        rows = self._database.read("SELECT times, at FROM community_crashes WHERE addon = ?", addon)
        return {"times": rows[0]["times"], "at": rows[0]["at"]} if rows else {"times": 0, "at": 0}

    def forget(self, addon: str) -> None:
        self._database.write("DELETE FROM community_refused WHERE addon = ?", addon)
        self._database.write("DELETE FROM community_crashes WHERE addon = ?", addon)
