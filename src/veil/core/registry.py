# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Knows all addons of this Veil, switches them on and off, and wakes them when somebody needs them."""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable, Collection, Sequence
from dataclasses import asdict
from datetime import datetime
from functools import cached_property, partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

from veil.core.agent.servers import ServerTools
from veil.core.agent.tools import ToolBox, ToolSource
from veil.core.binaries import Binaries
from veil.core.calendar_feeds import CalendarFeeds, FeedSource
from veil.core.contract import Addon, AddonContext
from veil.core.database import Database, Migration
from veil.core.described import SWITCHES, ContractError, Described
from veil.core.errors import Problem
from veil.core.events import EventBus
from veil.core.household.common import ALONE, Seat
from veil.core.inputs import InputFiles, OfferedFile
from veil.core.job import SUCCEEDED
from veil.core.jobs import JobEngine
from veil.core.learning import Learning
from veil.core.lifecycle import Lifecycle
from veil.core.link_finders import LinkFinders, LinkSource
from veil.core.measures import Measures, MeasureSource
from veil.core.notifications.center import Notifications
from veil.core.notifications.notes import Source
from veil.core.picker import FolderPicker
from veil.core.services.registry import Services
from veil.core.settings import Setting, Settings
from veil.core.shared import SharedFolders
from veil.core.sounds import Sounds
from veil.core.stands import SWITCHED_OFF, Addons, Alarms, Stand, ring
from veil.security.outbound import OutboundClient
from veil.security.paths import FolderRights
from veil.security.secrets import SecretStore

if TYPE_CHECKING:
    from veil.core.community.workshop import Workshop
    from veil.core.language.center import Language, LocalModels
    from veil.core.web.search import WebSearch

_ROUTE = re.compile(r"[a-z0-9-]+(/[a-z0-9-]+)*(/\{[a-z]+\})?")


class AddonRegistry:
    """All addons of this Veil. Nothing else in the core or web layer knows them.

    ``stands`` holds those that are switched on. An addon that is off does not exist for the
    rest of Veil: nothing of it is started, but its settings and its data stay. An addon that is on is
    only loaded when somebody uses it, and goes to rest again, see ``core/stands.py``.
    """

    def __init__(self, addons: Sequence[type[Described]], database: Database, secrets: SecretStore, jobs: JobEngine,
                 outbound: OutboundClient, picker: FolderPicker, binaries: Binaries, events: EventBus,
                 storage: Path, services: Services, notifications: Notifications, rights: FolderRights | None = None,
                 seat: Seat = ALONE, lifecycle: Lifecycle | None = None, clock: Callable[[], float] = time.time,
                 local_models: Callable[[], LocalModels] | None = None) -> None:  # fmt: skip
        from veil.core.captions.center import Captions
        from veil.core.transcription import Transcriber

        self.rights = rights or FolderRights()
        self.stands: dict[str, Stand] = {}
        # Addons that somebody is just writing. They can be opened like all others, but the rest of Veil does not know them.
        self.drafts: dict[str, Stand] = {}
        self.addons = Addons(lambda: self.stands)
        self.binaries = binaries
        self.shared = SharedFolders(picker)
        self.inputs = InputFiles(jobs.folder.parent / "uploads")
        self.inputs.find_result = self._find_result
        self.learning = Learning()
        self.tools = ToolBox()
        self.tools.own = self._own_tools
        self._servers = ServerTools(services)
        self.calendar_feeds = CalendarFeeds()
        self.measures = Measures()
        self.link_finders = LinkFinders()
        self.sounds = Sounds()
        self.transcriber = Transcriber(binaries)
        self.captions = Captions(database, secrets, binaries, services)
        # Set by the application, which knows the household.
        self.workshop: Callable[[], Workshop] = _no_workshop
        # Called after an addon appeared or disappeared, and before the old one ends.
        self.on_change: Callable[[], None] = lambda: None
        self._database = database
        self._jobs = jobs
        self._services = services
        self._outbound = outbound
        self._notifications = notifications
        self._is_owner = seat.is_owner
        self._lifecycle = lifecycle or Lifecycle(lambda: 0.0)
        self._clock = clock
        self.alarms = Alarms(database, self._lifecycle.look)
        self._local_models = local_models
        self._known = {addon.id: addon for addon in addons}
        self._lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._switches = Settings(
            database, secrets, SWITCHES, [Setting(addon.id, "switch", addon.name, default=True) for addon in addons]
        )  # fmt: skip
        self._make: Callable[[type[Described]], AddonContext] = lambda addon: AddonContext(
            addon, database, secrets, jobs, outbound, picker, self.shared, self.inputs, self.learning, binaries, events, storage, services, notifications, self.transcriber, self.captions, self.calendar_feeds, self.measures, self.rights, seat, self.alarms, self._language, self.tools, self.link_finders, self.sounds, lambda: self.workshop(), lambda: self.web
        )  # fmt: skip
        jobs.wake = self._wake_for_jobs
        for addon in addons:
            if self._switches.get(addon.id):
                self._place(addon)

    @cached_property
    def web(self) -> WebSearch:
        from veil.core.web.search import WebSearch

        return WebSearch(self._database, self._outbound, self._services)

    def _language(self) -> Language:
        from veil.core.language.center import Language

        if self._local_models is None:
            raise Problem("Language models are not available here.")
        return Language(self._local_models(), self._services, owner=self._is_owner)

    def _own_tools(self) -> list[ToolSource]:
        """What a model can do with Veil itself. It is only loaded when somebody needs it."""
        from veil.core.agent.guide import VeilGuide
        from veil.core.agent.own import OwnTools

        own = OwnTools(lambda: {name: stand for name, stand in self.stands.items() if not stand.about.private}, self.inputs, self._outbound,
                       self._jobs.folder.parent / "agent", lambda: datetime.fromtimestamp(self._clock()), lambda: self.web)  # fmt: skip
        guide = VeilGuide(lambda: [stand.about for stand in self.stands.values()],
                          lambda: [addon for name, addon in self._known.items() if name not in self.stands and not addon.frame], owner=self._is_owner)  # fmt: skip
        return [guide.source(), *own.sources(), *self._servers.sources()]

    def _find_result(self, job_id: str) -> OfferedFile | None:
        """The finished file of a task, so that another addon can go on with it."""
        job = self._jobs.get(job_id)
        if job is None or job.state != SUCCEEDED or not job.file:
            return None
        path = job.folder / job.file
        return OfferedFile(path, job.file) if path.is_file() else None

    def _wake_for_jobs(self, addon_id: str) -> None:
        """Work of this addon waits, so it has to say how it is done."""
        if stand := self.find(addon_id):
            stand.wake()

    def find(self, addon_id: str) -> Stand | None:
        """Whoever answers at the addresses of this addon, also a draft."""
        return self.stands.get(addon_id) or self.drafts.get(addon_id)

    def try_out(self, addon: type[Described]) -> None:
        """Let somebody open an addon that they are writing. Nothing of it shows up anywhere else."""
        addon.check()
        self.end_draft(addon.id)
        with self._lock:
            stand = self._stand(addon)
            if addon.notifies:
                self._tell_notes(addon, stand, page=False)
            self.drafts = {**self.drafts, addon.id: stand}
        self.on_change()

    def end_draft(self, addon_id: str) -> None:
        with self._lock:
            old = self.drafts.get(addon_id)
            if old is None:
                return
            self.drafts = {name: stand for name, stand in self.drafts.items() if name != addon_id}
            self._notifications.arrange([*self.stands, *self.drafts])
            self.on_change()
            self._jobs.withdraw(addon_id)
            old.close()

    def add(self, addon: type[Described]) -> None:
        """Add an addon while Veil runs. It replaces nothing: whoever wants that removes the old one first."""
        addon.check()
        with self._lock:
            if addon.id in self._known:
                raise ContractError("Two addons have the same id.")
            self._known = {**self._known, addon.id: addon}
            self._switches.schema[addon.id] = Setting(addon.id, "switch", addon.name, default=True)
            if self._switches.get(addon.id):
                self._place(addon)
        self.on_change()

    def remove(self, addon_id: str) -> None:
        """Stop an addon and forget it. What it saved stays until somebody deletes it."""
        with self._lock:
            old = self.stands.get(addon_id)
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
        self._arrange(self.stands)

    def _begin(self, stand: Stand, addon: type[Addon]) -> Addon:
        """Make an addon that somebody needs now."""
        try:
            instance = self._make_one(stand, addon)
        except BaseException:
            self._reset(stand)
            raise
        self._jobs.register(addon.id, instance.job_handlers)
        return instance

    @staticmethod
    def _make_one(stand: Stand, addon: type[Addon]) -> Addon:
        instance = addon(stand.context)
        seen = set()
        for route in instance.routes:
            if not _ROUTE.fullmatch(route.path) or (route.method, route.path) in seen:
                raise ContractError(f"{addon.id} has an invalid route: {route.path}")
            seen.add((route.method, route.path))
        return instance

    def _end(self, stand: Stand) -> None:
        """Forget what the addon registered when it began."""
        self._jobs.unregister(stand.id)
        self._reset(stand)

    def _reset(self, stand: Stand) -> None:
        """Whoever listens to the settings is gone, but what they check stays."""
        settings = stand.context.settings
        settings.on_change.clear()
        settings.checks.clear()
        for setting in stand.about.settings_schema:
            if setting.kind == "service":
                settings.checks[setting.name] = self._services.check

    def _stand(self, addon: type[Described]) -> Stand:
        stand = Stand(
            addon, self._make(addon), self._database, begin=self._begin, end=self._end, busy=self._jobs.is_busy,
            usual=lambda: self._lifecycle.usual, woken=self._lifecycle.look, clock=self._clock,
        )  # fmt: skip
        self._reset(stand)
        return stand

    def _tell_notes(self, addon: type[Described], stand: Stand, *, page: bool = True) -> None:
        self._notifications.take(
            Source(addon.id, addon.name, addon.icon, addon.notifies, due=stand.reminder_due, act=stand.note_action,
                   plan=stand.plan_reminders, page=page)
        )  # fmt: skip

    def _place(self, addon: type[Described]) -> Stand:
        """Make room for an addon. It is not loaded for this."""
        stand = self._stand(addon)
        context = stand.context
        if addon.offers_files:
            self.inputs.offer(addon.id, addon.name, stand, addon.offered_kinds)
        if addon.keeps_files:
            self.inputs.take(addon.id, addon.name, stand, addon.kept_kinds)
        if addon.keeps_cards:
            self.learning.take(addon.id, addon.name, stand)
        if addon.agent_tools:
            self.tools.take(
                ToolSource(
                    addon.id,
                    addon.name,
                    addon.icon,
                    (),
                    stand.use_tool,
                    addon.private,
                    off=addon.frame is not None,  # Somebody has to want the tools of other people.
                    look=addon.agent_tools,
                )
            )
        if addon.finds_links:
            self.link_finders.take(LinkSource(addon.id, addon.name, addon.finds_links, stand.find_links))
        if addon.keeps_sounds:
            self.sounds.take_library(addon.id, addon.name, stand)
        if addon.loads_sounds:
            self.sounds.take_loader(addon.id, addon.name, stand)
        if addon.calendar_feeds:
            self.calendar_feeds.take(
                FeedSource(addon.id, addon.name, addon.icon, addon.calendar_feeds, stand.dated_items)
            )
        if addon.measures:
            self.measures.take(
                MeasureSource(
                    addon.id, addon.name, addon.icon, addon.measures, stand.measured, sensitive=addon.private
                )
            )
        if addon.notifies:
            self._tell_notes(addon, stand)
        for setting in addon.settings_schema:
            if setting.kind == "service":
                self._services.tell_use(addon.id, addon.name, partial(_services_of, stand, setting.name))
            if setting.shared:
                owner = {"id": addon.id, "name": addon.name}
                self.shared.offer(
                    owner,
                    partial(context.folders_to_fill, setting.name),
                    stand.files_added,
                    addon.shows_new_files,
                    tuple(addon.offered_kinds) if addon.offers_files else (),
                    stand.page_of_file,
                )
        self._arrange({**self.stands, addon.id: stand})
        return stand

    def _arrange(self, stands: dict[str, Stand]) -> None:
        """Show exactly these addons, in the usual order. Others may be reading the old list."""
        self.stands = {name: stands[name] for name in self._known if name in stands}
        self.inputs.arrange(list(self.stands))
        self.learning.arrange(list(self.stands))
        self.tools.arrange(list(self.stands))
        self.shared.arrange(list(self.stands))
        self.calendar_feeds.arrange(list(self.stands))
        self.measures.arrange(list(self.stands))
        self.link_finders.arrange(list(self.stands))
        self.sounds.arrange(list(self.stands))
        self._notifications.arrange([*self.stands, *self.drafts])

    def switch(self, addon_id: str, enabled: bool) -> None:
        """Switch an addon on or off, now and for later starts."""
        with self._lock:
            if addon_id not in self._known:
                raise Problem("This addon no longer exists.", status=404)
            if enabled == (addon_id in self.stands):
                return
            if enabled:
                try:
                    # At once, so that somebody hears about it if that fails.
                    self._place(self._known[addon_id]).wake()
                except Exception:
                    self._jobs.withdraw(addon_id)
                    self._arrange({name: stand for name, stand in self.stands.items() if name != addon_id})
                    raise
                self._switches.set(addon_id, True)
                self.on_change()
                return
            self._switches.set(addon_id, False)
            old = self.stands[addon_id]
            self._arrange({name: stand for name, stand in self.stands.items() if name != addon_id})
            self.on_change()
            self._jobs.withdraw(addon_id)
            old.close()

    def folders_changed(self) -> None:
        """The owner opened folders for this person, or took some away."""
        # An addon that is not awake looks at its folders when it wakes up.
        for stand in self.stands.values():
            for setting in stand.about.settings_schema:
                if setting.kind == "folders":
                    for changed in list(stand.context.settings.on_change):
                        changed(setting.name)

    def known(self) -> list[str]:
        """The ids of all addons in the usual order, also of those that are off."""
        return list(self._known)

    def aside(self) -> list[str]:
        """The ids of those that few people need."""
        return [name for name, addon in self._known.items() if addon.aside]

    def overview(self) -> list[dict[str, Any]]:
        """Describe all addons for the settings, also those that are off."""
        return [
            {"id": addon.id, "name": addon.name, "description": addon.description, "icon": addon.icon,
             "category": addon.category, "enabled": addon.id in self.stands, "by_others": addon.frame is not None, "tips": list(addon.tips)}
            for addon in self._known.values()
        ]  # fmt: skip

    @staticmethod
    def migrations(addons: Sequence[type[Described]]) -> dict[str, Sequence[Migration]]:
        """Check all addons and return their database changes."""
        for addon in addons:
            addon.check()
        if len({addon.id for addon in addons}) != len(addons):
            raise ContractError("Two addons have the same id.")
        return {f"tool/{addon.id}": addon.migrations for addon in addons}

    def programs(self) -> list[dict[str, Any]]:
        """Describe the other programs and which addons use them."""
        needed: dict[str, list[str]] = {}
        for addon in (stand.about for stand in self.stands.values()):
            for program in addon.capabilities.required_binaries:
                needed.setdefault(program, []).append(addon.name)
        return self.binaries.public(needed)

    def state_of(self, memory: dict[str, Any], addon_id: str) -> Any:
        """Return what an addon remembers about one browser. ``memory`` belongs to the session."""
        stand = self.find(addon_id)
        if stand is None:
            raise Problem(SWITCHED_OFF, status=404)
        with stand.using() as addon, self._state_lock:
            owner, wakes, state = memory.get(addon_id, (None, 0, None))
            if owner is not stand:  # The addon was switched off in between, or this is the first time.
                state = addon.new_state()
            elif wakes != stand.wakes:  # It rested in between.
                state = addon.same_state(state)
            memory[addon_id] = stand, stand.wakes, state
        return state

    def _offered(self, addon: type[Described]) -> list[Setting]:
        """The settings that this person can change. Folders of this computer and services are up to the owner."""
        if self._is_owner:
            return list(addon.settings_schema)
        hidden = {setting.name for setting in addon.settings_schema if setting.kind in {"folders", "service"}}
        return [setting for setting in addon.settings_schema if not {setting.name, setting.needs} & hidden]

    def public(self, stands: Collection[Stand] | None = None) -> list[dict[str, Any]]:
        """Describe addons for the page: those that are on, or these."""
        return [
            {
                "id": addon.id, "name": addon.name, "short_name": addon.short_name, "words": addon.words, "description": addon.description, "icon": addon.icon,
                "category": addon.category, "has_page": bool(addon.frame) or (addon.ui() / "index.js").is_file(),
                "frame": addon.frame and {"token": addon.frame.token, "entry": addon.frame.entry, "has_style": addon.frame.has_style, "author": addon.author, "version": addon.version, "pad_actions": list(addon.frame.pad_actions), "listens": addon.frame.listens, "needs": self.binaries.packages_of(addon.frame.needs)},
                "badge": addon.sign(),
                "has_style": (addon.ui() / "style.css").is_file(),
                "aside": addon.aside, "lends": addon.lends, "shares": bool(addon.shares), "accepts": addon.accepts and {"action": addon.accepts.action, "actions": dict(addon.accepts.actions), "kinds": addon.accepts.kinds, "endings": addon.accepts.endings},
                "links": _links_of(addon, settings),
                "shortcuts": [asdict(shortcut) for shortcut in addon.shortcuts],
                "programs": self.binaries.packages_of(addon.capabilities.required_binaries),
                "settings": [setting.public() for setting in self._offered(addon)],
                "values": settings.public(), "settings_part": addon.settings_part,
            }
            for addon, settings in ((stand.about, stand.context.settings) for stand in (self.stands.values() if stands is None else stands))
        ]  # fmt: skip

    # --- Rest and waking up, see ``Lifecycle`` ---

    def look_ahead(self) -> None:
        """Wake the addons that do things by themselves, but never said when. That is so after an update from an older version."""
        for stand in list(self.stands.values()):
            if stand.about.own_times and not stand.about.frame and not self.alarms.knows(stand.id):
                stand.wake()

    def next_time(self, usual: float) -> float | None:
        times = [at for stand in self._all() if (at := stand.rest_time(usual)) is not None]
        if (alarm := self.alarms.next([*self.stands, *self.drafts])) is not None:
            times.append(alarm)
        return min(times, default=None)

    def _all(self) -> list[Stand]:
        return [*self.stands.values(), *self.drafts.values()]

    @property
    def awake(self) -> list[Stand]:
        return [stand for stand in self._all() if stand.present is not None]

    def rests(self, usual: float) -> list[dict[str, Any]]:
        """Describe for the owner which addons are awake, and when they may rest."""
        now, found = self._clock(), []
        for stand in self.stands.values():
            at = stand.rest_time(usual)
            found.append({
                "id": stand.id, "name": stand.name, "icon": stand.icon, "state": stand.state, "pinned": stand.pinned, "wakes": stand.wakes, "weight": stand.weight,
                "patience": round(stand.rhythm.patience(usual)) if usual else 0, "rests_in": None if at is None else max(0, round(at - now)),
            })  # fmt: skip
        return found

    def work(self, usual: float, *, everything: bool = False) -> int:
        """Wake whoever has to do something now, and let those rest that nobody uses any more. Return how many do that."""
        rested, now = 0, self._clock()
        for stand in self._all():
            if (at := self.alarms.of(stand.id)) is not None and at <= now:
                ring(stand, self.alarms, self._clock)
            at = stand.rest_time(usual)
            if (everything and not stand.pinned) or (at is not None and at <= now):
                rested += stand.rest()
        return rested

    def close(self) -> None:
        for stand in self._all():
            stand.close()


def _no_workshop() -> Workshop:
    raise Problem("Addons cannot be made here.")


def _links_of(addon: type[Described], settings: Settings) -> dict[str, str] | None:
    """What the addon does with an address, if it does that at the moment."""
    links = addon.accepts_links
    if links is None or (links.needs and not settings.get(links.needs)):
        return None
    return {"action": links.action, "what": links.what}


def _services_of(stand: Stand, name: str) -> set[str]:
    return {stand.context.settings.get(name), *stand.services_in_use()} - {""}
