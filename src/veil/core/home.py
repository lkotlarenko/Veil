# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How the homepage looks, what is on it, and the shape of everything. It is the same on every device.

Small summaries, called glances, come from Veil and its addons, and only those that somebody switched on are asked.
That happens when a homepage opens or something changes, never by itself.
"""

from __future__ import annotations

import json
import logging
import shutil
import threading
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol

from veil.core.contract import Addon
from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.glances import Glance, one_line
from veil.core.navigation import MAX_KNOWN, place_new

log = logging.getLogger("veil")

MIGRATIONS: tuple[Migration, ...] = (
    ("CREATE TABLE home (only INTEGER PRIMARY KEY CHECK (only = 1), choices TEXT NOT NULL)",),
)
CHOICES: dict[str, tuple[str, ...]] = {
    "layout": ("grid", "compact", "list", "minimal"),
    "greeting": ("question", "time", "own", "none"),
    "density": ("theme", "cozy", "balanced", "compact"),
    "corners": ("theme", "sharp", "rounded", "pill"),
    "pattern": ("none", "tint", "dots", "lines", "squares"),
    "sidebar": ("device", "names", "wide", "icons", "auto"),
}
TEXTS = {"title": 60, "subtitle": 140}
LISTS = ("order", "pinned")
USUAL: dict[str, Any] = {
    **{name: options[0] for name, options in CHOICES.items()}, **dict.fromkeys(TEXTS, ""), "grouped": True,
    "order": [], "pinned": [], "start": "", "widgets": [],
}  # fmt: skip
OWN = "veil"  # What Veil itself knows comes before a slash with this word.
NETWORK, TASKS = f"{OWN}/network", f"{OWN}/tasks"
GIGABYTE = 1000**3


class Tools(Protocol):
    """What the homepage needs to know about the addons."""

    @property
    def addons(self) -> Mapping[str, Addon]: ...

    def known(self) -> Sequence[str]: ...


class Home:
    """All methods may be called by any thread."""

    def __init__(self, database: Database, tools: Tools, data: Path, tasks: Callable[[], int]) -> None:
        self._database = database
        self._tools = tools
        self._data = data
        self._tasks = tasks
        self._lock = threading.Lock()

    def _choices(self) -> dict[str, Any]:
        rows = self._database.read("SELECT choices FROM home")
        saved = json.loads(rows[0]["choices"]) if rows else {}
        return {**USUAL, **(saved if isinstance(saved, dict) else {})}

    def public(self) -> dict[str, Any]:
        """Return the choices as the pages use them, without anything that does not exist any more."""
        choices = self._choices()
        known = self._tools.known()
        there = {widget["id"] for widget in self.widgets()}
        return {
            **{name: choices[name] for name in USUAL},
            "order": place_new(choices["order"], known),
            "pinned": [name for name in choices["pinned"] if name in known],
            "start": choices["start"] if choices["start"] in self._tools.addons else "",
            "widgets": [name for name in choices["widgets"] if name in there],
        }

    def widgets(self) -> list[dict[str, str]]:
        """Describe everything that can be on the homepage now."""
        found = [
            {"id": NETWORK, "name": "Network and storage", "icon": "wifi", "from": "Veil"},
            {"id": TASKS, "name": "Running tasks", "icon": "list-checks", "from": "Veil"},
        ]
        for addon in self._tools.addons.values():
            found += [
                {"id": f"{addon.id}/{widget.id}", "name": widget.name, "icon": addon.icon, "from": addon.name}
                for widget in addon.widgets
            ]
        return found

    def change(self, wanted: dict[str, Any]) -> None:
        """Change some of the choices."""
        changes: dict[str, Any] = {}
        known = set(self._tools.known())
        for name, value in wanted.items():
            if name in CHOICES:
                if value not in CHOICES[name]:
                    raise Problem("Choose one of the possibilities.")
            elif name in TEXTS:
                value = one_line(value) if isinstance(value, str) else None
                if value is None or len(value) > TEXTS[name]:
                    raise Problem(f"This text can have up to {TEXTS[name]} characters.")
            elif name == "grouped":
                if not isinstance(value, bool):
                    raise Problem("Choose on or off.")
            elif name == "start":
                if not isinstance(value, str) or (value and value not in known):
                    raise Problem("The addons have changed. Please try again.", status=409)
            elif name in LISTS or name == "widgets":
                value = _names(value, known if name in LISTS else {widget["id"] for widget in self.widgets()})
            else:
                raise Problem("Veil could not read this request.")
            changes[name] = value
        if not changes:
            raise Problem("There is nothing to change.")
        with self._lock, self._database.transaction():
            self._database.write(
                "INSERT INTO home (only, choices) VALUES (1, ?) ON CONFLICT (only) DO UPDATE SET choices = excluded.choices",
                json.dumps({**self._choices(), **changes}),
            )

    def reset(self) -> None:
        self._database.write("DELETE FROM home")

    # --- Glances ---

    def glances(self, online: bool) -> list[dict[str, Any]]:
        """Return what the chosen widgets show now. One that fails or has nothing to say is left out."""
        described = {widget["id"]: widget for widget in self.widgets()}
        found = []
        for name in self.public()["widgets"]:
            owner, _, own_name = name.partition("/")
            try:
                glance = (
                    self._own(name, online) if owner == OWN else self._tools.addons[owner].glance(own_name)
                )
            except Exception:
                # One addon with a fault may not take the homepage away.
                log.exception("A widget of %s failed", owner)
                continue
            if glance is not None:
                found.append({**described[name], **glance.public(), "addon": "" if owner == OWN else owner})
        return found

    def _own(self, name: str, online: bool) -> Glance:
        if name == NETWORK:
            disk = shutil.disk_usage(self._data)
            return Glance(
                "Open to your Wi-Fi" if online else "Only on this computer",
                f"{disk.free // GIGABYTE} GB free of {disk.total // GIGABYTE} GB",
                part=1 - disk.free / disk.total if disk.total else None, path="settings/security",
            )  # fmt: skip
        count = self._tasks()
        return Glance(str(count) if count else "Nothing", "task is running" if count == 1 else "tasks are running" if count else "is running")  # fmt: skip


def _names(value: object, known: set[str]) -> list[str]:
    if (
        not isinstance(value, list)
        or len(value) > MAX_KNOWN
        or not all(isinstance(item, str) for item in value)
    ):
        raise Problem("Veil could not read this request.")
    if len(set(value)) != len(value) or not known.issuperset(value):
        raise Problem("The addons have changed. Please try again.", status=409)
    return value
