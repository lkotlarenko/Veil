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

from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.glances import Glance, one_line
from veil.core.i18n import many, number_text, t
from veil.core.navigation import MAX_KNOWN, place_new
from veil.core.stands import Stand

log = logging.getLogger("veil")

MIGRATIONS: tuple[Migration, ...] = (
    ("CREATE TABLE home (only INTEGER PRIMARY KEY CHECK (only = 1), choices TEXT NOT NULL)",),
)
CHOICES: dict[str, tuple[str, ...]] = {
    "layout": ("grid", "compact", "list", "minimal"),
    "greeting": ("question", "name", "time", "own", "none"),
    "density": ("theme", "cozy", "balanced", "compact"),
    "corners": ("theme", "sharp", "rounded", "pill"),
    "pattern": ("none", "tint", "dots", "lines", "squares"),
    "sidebar": ("device", "names", "wide", "icons", "auto"),
    "bar_side": ("left", "right", "bottom"),
    "bar_hide": ("never", "auto"),
    "surfaces": ("theme", "raised", "bordered", "flat"),
    "motion": ("system", "full", "subtle", "less"),
    "clock": ("language", "h12", "h23"),
    "week": ("language", "monday", "sunday"),
}
TEXTS = {"title": 60, "subtitle": 140}
LISTS = ("order", "pinned")
SWITCHES = ("grouped", "descriptions", "bar_names", "bar_lines", "bar_signs")
USUAL: dict[str, Any] = {
    **{name: options[0] for name, options in CHOICES.items()}, **dict.fromkeys(TEXTS, ""), **dict.fromkeys(SWITCHES, True),
    "order": [], "pinned": [], "start": "", "widgets": [],
}  # fmt: skip
OWN = "veil"  # What Veil itself knows comes before a slash with this word.
NETWORK, TASKS, COMPUTER = f"{OWN}/network", f"{OWN}/tasks", f"{OWN}/computer"
GIGABYTE = 1000**3


class Tools(Protocol):
    """What the homepage needs to know about the addons."""

    @property
    def stands(self) -> Mapping[str, Stand]: ...

    def known(self) -> Sequence[str]: ...


class Home:
    """All methods may be called by any thread."""

    def __init__(self, database: Database, tools: Tools, data: Path, tasks: Callable[[], int],
                 *, computer: bool = True) -> None:  # fmt: skip
        """``computer`` tells whether this person sees how the computer is doing."""
        self._database = database
        self._tools = tools
        self._data = data
        self._computer = computer
        self._tasks = tasks
        self._lock = threading.Lock()

    def _choices(self) -> dict[str, Any]:
        rows = self._database.read("SELECT choices FROM home")
        try:
            saved = json.loads(rows[0]["choices"]) if rows else {}
        except (ValueError, RecursionError):
            saved = {}
        # They may come from a backup that somebody else made, so they are not trusted either.
        kept = saved.items() if isinstance(saved, dict) else ()
        return {**USUAL, **{name: value for name, value in kept if _problem(name, value) is None}}

    def public(self) -> dict[str, Any]:
        """Return the choices as the pages use them, without anything that does not exist any more."""
        choices = self._choices()
        known = self._tools.known()
        there = {widget["id"] for widget in self.widgets()}
        return {
            **{name: choices[name] for name in USUAL},
            "order": place_new(choices["order"], known),
            "pinned": [name for name in choices["pinned"] if name in known],
            "start": choices["start"] if choices["start"] in self._tools.stands else "",
            "widgets": [name for name in choices["widgets"] if name in there],
        }

    def widgets(self) -> list[dict[str, str]]:
        """Describe everything that can be on the homepage now."""
        found = [
            {"id": NETWORK, "name": t("Network and storage"), "icon": "wifi", "from": "Veil"},
            {"id": TASKS, "name": t("Running tasks"), "icon": "list-checks", "from": "Veil"},
        ]
        if self._computer:
            found.insert(1, {"id": COMPUTER, "name": t("Server info"), "icon": "gauge", "from": "Veil"})
        else:
            del found[0]
        for addon in (stand.about for stand in self._tools.stands.values()):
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
            if name in TEXTS and isinstance(value, str):
                value = one_line(value)
            if problem := _problem(name, value):
                raise Problem(problem)
            if name in LISTS or name == "widgets":
                there = known if name in LISTS else {widget["id"] for widget in self.widgets()}
                gone = len(set(value)) != len(value) or not there.issuperset(value)
            else:
                gone = name == "start" and bool(value) and value not in known
            if gone:
                raise Problem("The addons have changed. Please try again.", status=409)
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

    def glances(self, online: bool, only: str = "") -> list[dict[str, Any]]:
        """Return what the chosen widgets show now, or one of them. One that fails or has nothing to say is left out."""
        described = {widget["id"]: widget for widget in self.widgets()}
        found = []
        for name in self.public()["widgets"]:
            if only and name != only:
                continue
            owner, _, own_name = name.partition("/")
            try:
                glance = (
                    self._own(name, online) if owner == OWN else self._tools.stands[owner].glance(own_name)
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
                t("Open to your Wi-Fi") if online else t("Only on this computer"),
                t("{free} GB free of {total} GB", free=disk.free // GIGABYTE, total=disk.total // GIGABYTE),
                part=1 - disk.free / disk.total if disk.total else None, path="settings/security",
            )  # fmt: skip
        if name == COMPUTER:  # The page measures, and only while somebody looks at it.
            return Glance("–", path="settings/health")
        count = self._tasks()
        return Glance(number_text(count) if count else t("Nothing"), many(count, "task is running", "tasks are running") if count else t("is running"))  # fmt: skip


def _problem(name: str, value: object) -> str | None:
    """Say what is wrong with the form of a choice. Whether an addon is still there is another question."""
    if name in CHOICES:
        return None if value in CHOICES[name] else t("Choose one of the possibilities.")
    if name in TEXTS:
        fits = isinstance(value, str) and len(value) <= TEXTS[name] and value == one_line(value)
        return None if fits else t("This text can have up to {texts} characters.", texts=TEXTS[name])
    if name in SWITCHES:
        return None if isinstance(value, bool) else t("Choose on or off.")
    if name == "start":
        fits = isinstance(value, str)
    else:
        fits = (
            (name in LISTS or name == "widgets") and isinstance(value, list) and len(value) <= MAX_KNOWN
            and all(isinstance(item, str) for item in value)
        )  # fmt: skip
    return None if fits else "Veil could not read this request."
