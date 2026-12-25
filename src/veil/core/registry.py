# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Knows all addons of this Veil, and switches them on and off."""

from __future__ import annotations

import re
import threading
from collections.abc import Callable, Sequence
from dataclasses import asdict
from functools import partial
from pathlib import Path
from typing import Any

from veil.core.binaries import Binaries
from veil.core.calendar_feeds import CalendarFeeds, FeedSource
from veil.core.contract import SWITCHES, Addon, AddonContext, ContractError
from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.events import EventBus
from veil.core.household.common import ALONE, Seat
from veil.core.inputs import InputFiles, OfferedFile
from veil.core.jobs import SUCCEEDED, JobEngine
from veil.core.learning import Learning
from veil.core.notifications.center import Notifications
from veil.core.notifications.notes import Source
from veil.core.picker import FolderPicker
from veil.core.services.registry import Services
from veil.core.settings import Setting, Settings
from veil.core.shared import SharedFolders
from veil.core.transcription import Transcriber
from veil.security.outbound import OutboundClient
from veil.security.paths import FolderRights
from veil.security.secrets import SecretStore

_ROUTE = re.compile(r"[a-z0-9-]+(/[a-z0-9-]+)*(/\{[a-z]+\})?")


class AddonRegistry:
    """All addons of this Veil. Nothing else in the core or web layer knows them.

    ``addons`` holds those that are switched on. An addon that is off does not exist for the
    rest of Veil: nothing of it is started, but its settings and its data stay.
    """

    def __init__(self, addons: Sequence[type[Addon]], database: Database, secrets: SecretStore, jobs: JobEngine,
                 outbound: OutboundClient, picker: FolderPicker, binaries: Binaries, events: EventBus,
                 storage: Path, services: Services, notifications: Notifications, rights: FolderRights | None = None,
                 seat: Seat = ALONE) -> None:  # fmt: skip
        self.rights = rights or FolderRights()
        self.addons: dict[str, Addon] = {}
        self.binaries = binaries
        self.shared = SharedFolders(picker)
        self.inputs = InputFiles(jobs.folder.parent / "uploads")
        self.inputs.find_result = self._find_result
        self.learning = Learning()
        self.calendar_feeds = CalendarFeeds()
        self.transcriber = Transcriber(binaries)
        # Called after an addon appeared or disappeared, and before the old one ends.
        self.on_change: Callable[[], None] = lambda: None
        self._jobs = jobs
        self._services = services
        self._notifications = notifications
        self._is_owner = seat.is_owner
        self._known = {addon.id: addon for addon in addons}
        self._lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._switches = Settings(
            database, secrets, SWITCHES, [Setting(addon.id, "switch", addon.name, default=True) for addon in addons]
        )  # fmt: skip
        self._make: Callable[[type[Addon]], AddonContext] = lambda addon: AddonContext(
            addon, database, secrets, jobs, outbound, picker, self.shared, self.inputs, self.learning, binaries, events, storage, services, notifications, self.transcriber, self.calendar_feeds, self.rights, seat
        )  # fmt: skip
        for addon in addons:
            if self._switches.get(addon.id):
                self._start(addon)

    def _find_result(self, job_id: str) -> OfferedFile | None:
        """The finished file of a task, so that another addon can go on with it."""
        job = self._jobs.get(job_id)
        if job is None or job.state != SUCCEEDED or not job.file:
            return None
        path = job.folder / job.file
        return OfferedFile(path, job.file) if path.is_file() else None

    def add(self, addon: type[Addon]) -> None:
        """Add an addon while Veil runs. It replaces nothing: whoever wants that removes the old one first."""
        addon.check()
        with self._lock:
            if addon.id in self._known:
                raise ContractError("Two addons have the same id.")
            self._known = {**self._known, addon.id: addon}
            self._switches.schema[addon.id] = Setting(addon.id, "switch", addon.name, default=True)
            if self._switches.get(addon.id):
                try:
                    self._start(addon)
                except Exception:
                    self._forget(addon.id)
                    raise
        self.on_change()

    def remove(self, addon_id: str) -> None:
        """Stop an addon and forget it. What it saved stays until somebody deletes it."""
        with self._lock:
            old = self.addons.get(addon_id)
            self._forget(addon_id)
            self.on_change()
            self._jobs.withdraw(addon_id)
            if old:
                old.close()

    def _forget(self, addon_id: str) -> None:
        self._known = {name: addon for name, addon in self._known.items() if name != addon_id}
        self._switches.schema.pop(addon_id, None)
        self._jobs.withdraw(addon_id)
        self._services.forget_use(addon_id)
        self._arrange(self.addons)

    def _start(self, addon: type[Addon]) -> None:
        context = self._make(addon)
        instance = addon(context)
        seen = set()
        for route in instance.routes:
            if not _ROUTE.fullmatch(route.path) or (route.method, route.path) in seen:
                raise ContractError(f"{addon.id} has an invalid route: {route.path}")
            seen.add((route.method, route.path))
        self._jobs.register(addon.id, instance.job_handlers)
        if addon.offers_files:
            self.inputs.offer(addon.id, addon.name, instance, addon.offered_kinds)
        if addon.keeps_files:
            self.inputs.take(addon.id, addon.name, instance)
        if addon.keeps_cards:
            self.learning.take(addon.id, addon.name, instance)
        if addon.calendar_feeds:
            self.calendar_feeds.take(
                FeedSource(addon.id, addon.name, addon.icon, addon.calendar_feeds, instance.dated_items)
            )
        if addon.notifies:
            self._notifications.take(
                Source(addon.id, addon.name, addon.icon, addon.notifies, due=instance.reminder_due, act=instance.note_action,
                       plan=instance.plan_reminders)
            )  # fmt: skip
        for setting in addon.settings_schema:
            if setting.kind == "service":
                context.settings.checks[setting.name] = self._services.check
                self._services.tell_use(addon.id, addon.name, partial(_services_of, instance, setting.name))
            if setting.shared:
                owner = {"id": addon.id, "name": addon.name}
                shows = type(instance).files_added is not Addon.files_added
                self.shared.offer(
                    owner, partial(context.folders_to_fill, setting.name), instance.files_added, shows
                )
        self._arrange({**self.addons, addon.id: instance})

    def _arrange(self, addons: dict[str, Addon]) -> None:
        """Show exactly these addons, in the usual order. Others may be reading the old list."""
        self.addons = {name: addons[name] for name in self._known if name in addons}
        self.inputs.arrange(list(self.addons))
        self.learning.arrange(list(self.addons))
        self.shared.arrange(list(self.addons))
        self.calendar_feeds.arrange(list(self.addons))
        self._notifications.arrange(list(self.addons))

    def switch(self, addon_id: str, enabled: bool) -> None:
        """Switch an addon on or off, now and for later starts."""
        with self._lock:
            if addon_id not in self._known:
                raise Problem("This addon does not exist any more.", status=404)
            if enabled == (addon_id in self.addons):
                return
            if enabled:
                try:
                    self._start(self._known[addon_id])
                except Exception:
                    self._jobs.withdraw(addon_id)
                    self._arrange(self.addons)
                    raise
                self._switches.set(addon_id, True)
                self.on_change()
                return
            self._switches.set(addon_id, False)
            old = self.addons[addon_id]
            self._arrange({name: addon for name, addon in self.addons.items() if name != addon_id})
            self.on_change()
            self._jobs.withdraw(addon_id)
            old.close()

    def folders_changed(self) -> None:
        """The owner opened folders for this person, or took some away."""
        for addon in self.addons.values():
            for setting in addon.settings_schema:
                if setting.kind == "folders":
                    for changed in addon.context.settings.on_change:
                        changed(setting.name)

    def known(self) -> list[str]:
        """The ids of all addons in the usual order, also of those that are off."""
        return list(self._known)

    def overview(self) -> list[dict[str, Any]]:
        """Describe all addons for the settings, also those that are off."""
        return [
            {"id": addon.id, "name": addon.name, "description": addon.description, "icon": addon.icon,
             "category": addon.category, "enabled": addon.id in self.addons, "by_others": addon.frame is not None, "tips": list(addon.tips)}
            for addon in self._known.values()
        ]  # fmt: skip

    @staticmethod
    def migrations(addons: Sequence[type[Addon]]) -> dict[str, Sequence[Migration]]:
        """Check all addons and return their database changes."""
        for addon in addons:
            addon.check()
        if len({addon.id for addon in addons}) != len(addons):
            raise ContractError("Two addons have the same id.")
        return {f"tool/{addon.id}": addon.migrations for addon in addons}

    def programs(self) -> list[dict[str, Any]]:
        """Describe the other programs and which addons use them."""
        needed: dict[str, list[str]] = {}
        for addon in self.addons.values():
            for program in addon.capabilities.required_binaries:
                needed.setdefault(program, []).append(addon.name)
        return self.binaries.public(needed)

    def state_of(self, memory: dict[str, Any], addon_id: str) -> Any:
        """Return what an addon remembers about one browser. ``memory`` belongs to the session."""
        addon = self.addons.get(addon_id)
        if addon is None:
            raise Problem("This addon is switched off.", status=404)
        with self._state_lock:
            owner, state = memory.get(addon_id, (None, None))
            if owner is not addon:  # The addon was switched off in between, or this is the first time.
                state = addon.new_state()
                memory[addon_id] = addon, state
        return state

    def _offered(self, addon: Addon) -> list[Setting]:
        """The settings that this person can change. Folders of this computer and services are up to the owner."""
        if self._is_owner:
            return list(addon.settings_schema)
        hidden = {setting.name for setting in addon.settings_schema if setting.kind in {"folders", "service"}}
        return [setting for setting in addon.settings_schema if not {setting.name, setting.needs} & hidden]

    def public(self) -> list[dict[str, Any]]:
        return [
            {
                "id": addon.id, "name": addon.name, "short_name": addon.short_name, "description": addon.description, "icon": addon.icon,
                "category": addon.category, "has_page": bool(addon.frame) or (addon.ui() / "index.js").is_file(),
                "frame": addon.frame and {"token": addon.frame.token, "entry": addon.frame.entry, "has_style": addon.frame.has_style, "author": addon.author, "version": addon.version, "pad_actions": list(addon.frame.pad_actions)},
                "badge": addon.badge,
                "has_style": (addon.ui() / "style.css").is_file(),
                "accepts": addon.accepts and {"action": addon.accepts.action, "actions": dict(addon.accepts.actions), "kinds": addon.accepts.kinds, "endings": addon.accepts.endings},
                "links": _links_of(addon),
                "shortcuts": [asdict(shortcut) for shortcut in addon.shortcuts],
                "programs": self.binaries.packages_of(addon.capabilities.required_binaries),
                "settings": [setting.public() for setting in self._offered(addon)],
                "values": addon.context.settings.public(),
            }
            for addon in self.addons.values()
        ]  # fmt: skip

    def close(self) -> None:
        for addon in self.addons.values():
            addon.close()


def _links_of(addon: Addon) -> dict[str, str] | None:
    """What the addon does with an address, if it does that at the moment."""
    links = addon.accepts_links
    if links is None or (links.needs and not addon.context.settings.get(links.needs)):
        return None
    return {"action": links.action}


def _services_of(addon: Addon, name: str) -> set[str]:
    return {addon.context.settings.get(name), *addon.services_in_use()} - {""}
