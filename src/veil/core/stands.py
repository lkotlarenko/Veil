# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The place of each addon that is switched on. The addon itself is only there while somebody needs it.

Everybody else in Veil holds on to a ``Stand`` instead of the addon. Whatever a stand passes on wakes the addon first, and keeps
it awake until the answer is there.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Any

from veil.core.condition import own_memory
from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.i18n import N
from veil.core.lifecycle import COLD, PAUSE, RESTING, RETRY, WARM, Rhythm

if TYPE_CHECKING:
    from veil.core.agent.tools import ToolAnswer
    from veil.core.calendar_feeds import DatedItem
    from veil.core.contract import Addon, AddonContext
    from veil.core.described import Described
    from veil.core.figures import Details, Figures
    from veil.core.finding import Found, Query
    from veil.core.glances import Glance
    from veil.core.inputs import FilePage, OfferedFile, OfferedFolder, Seen
    from veil.core.job import Job
    from veil.core.learning import KeptCards, StudyCard
    from veil.core.link_finders import FoundFile
    from veil.core.notifications.notes import Note, Reminder
    from veil.core.sounds import KeptSound, SoundFacts, SoundPlace

log = logging.getLogger("veil")
MIGRATIONS: tuple[Migration, ...] = (
    # ``at`` is when the addon has to do something by itself. The rest is how it is used, see ``Rhythm``.
    ("CREATE TABLE stands (addon TEXT PRIMARY KEY, at REAL, asked INTEGER NOT NULL DEFAULT 0, gap REAL NOT NULL DEFAULT 0,"
     " strain INTEGER NOT NULL DEFAULT 0, wakes INTEGER NOT NULL DEFAULT 0, used REAL NOT NULL DEFAULT 0, pinned INTEGER NOT NULL DEFAULT 0) WITHOUT ROWID",),
)  # fmt: skip
CLOSING_TIME = 10.0  # How long to wait for an addon that is just going to rest.
SWITCHED_OFF = N("This addon is switched off.")


def forget_times(database: Database) -> None:
    """What was planned belongs to other data, such as that from before a restore. All addons have to say it again."""
    database.write("UPDATE stands SET at = NULL, asked = 0")


class Alarms:
    """When addons do something by themselves, such as deleting what is too old. It is written down, so that nobody has to be awake for it."""

    def __init__(self, database: Database, changed: Callable[[float], None]) -> None:
        self._database = database
        self._changed = changed
        rows = database.read("SELECT addon, at, asked FROM stands")
        # Kept in memory as well, because the next moment is asked for very often.
        self._times: dict[str, float | None] = {row["addon"]: row["at"] for row in rows if row["asked"]}

    def knows(self, addon_id: str) -> bool:
        """Whether this addon ever said when it wants to be woken."""
        return addon_id in self._times

    def of(self, addon_id: str) -> float | None:
        return self._times.get(addon_id)

    def next(self, addons: Collection[str]) -> float | None:
        """The first moment at which one of these addons has to wake up."""
        return min((at for name in addons if (at := self._times.get(name)) is not None), default=None)

    def set(self, addon_id: str, at: float | None) -> None:
        if addon_id in self._times and self._times[addon_id] == at:
            return
        self._database.write(
            "INSERT INTO stands (addon, at, asked) VALUES (?, ?, 1) ON CONFLICT (addon) DO UPDATE SET at = excluded.at, asked = 1",
            addon_id, at,
        )  # fmt: skip
        self._times = {**self._times, addon_id: at}
        if at is not None:
            self._changed(at)


class Stand:
    """``begin`` makes the addon and ``busy`` says whether something of it still runs in the background."""

    def __init__(self, about: type[Described], context: AddonContext, database: Database, *,
                 begin: Callable[[Stand, type[Addon]], Addon], end: Callable[[Stand], None], busy: Callable[[str], bool],
                 usual: Callable[[], float], woken: Callable[[float], None],
                 clock: Callable[[], float] = time.time, steady: Callable[[], float] = time.monotonic) -> None:  # fmt: skip
        self.about = about
        self.context = context
        self.wakes = 0  # How often it woke up since Veil started.
        self._database = database
        self._begin, self._end, self._busy, self._usual, self._woken = begin, end, busy, usual, woken
        self._clock, self._steady = clock, steady
        self._guard = threading.Lock()  # Only for a moment, and nothing else is called while it is held.
        self._addon: Addon | None = None
        self._users = 0
        self._used = 0.0  # By the steady clock.
        self._rested: float | None = None
        self._kept: Any = None
        self.derived: Any = None  # What the web layer made out of the addon. It never outlives it.
        self._leaving: threading.Event | None = None
        self._closed = False
        self.rhythm = Rhythm()
        self.weight = (
            0  # By how many bytes the memory of Veil grew when it was opened, as far as that can be told.
        )
        self.pinned = False  # Whether it stays awake once it is.
        for row in database.read("SELECT gap, strain, wakes, pinned FROM stands WHERE addon = ?", about.id):
            self.pinned = bool(row["pinned"])
            self.rhythm = Rhythm(max(0.0, row["gap"]), max(0, min(row["strain"], 4)), row["wakes"])

    # What the pages and the search need to know without waking it.
    @property
    def id(self) -> str:
        return self.about.id

    @property
    def name(self) -> str:
        return self.about.name

    @property
    def icon(self) -> str:
        return self.about.icon

    @property
    def state(self) -> str:
        if self._addon is not None:
            return WARM
        return COLD if self._rested is None else RESTING

    @property
    def present(self) -> Addon | None:
        """The addon, if it is awake. This wakes nothing."""
        return self._addon

    # --- Waking up ---

    def wake(self) -> Addon:
        """Return the addon, and load it before if necessary."""
        while True:
            with self._guard:
                self._touch()
                if self._addon is not None:
                    return self._addon
                leaving = self._leaving
            if leaving is not None:
                leaving.wait(CLOSING_TIME)
            kind = self.about.load()  # Before any lock is held, because this can take a moment.
            # Addons use the database while they start, so their lock has to be this one. Two locks could wait for each other.
            with self._database.lock:
                if self._closed:
                    raise Problem(SWITCHED_OFF, status=404)
                if self._addon is None:
                    self._start(kind)

    def _start(self, kind: type[Addon]) -> None:
        usual, now, before = self._usual(), self._steady(), own_memory()
        addon = self._begin(self, kind)
        if before is not None and (after := own_memory()) is not None:
            # Later on, much of what it needs is still there. The largest of these numbers is closest to the truth.
            self.weight = max(self.weight, after - before)
        kept, self._kept = self._kept, None
        if kept is not None:
            addon.carry_on(kept)
        if self._rested is not None and usual:
            self.rhythm.woken_after(now - self._rested, usual)
        self.wakes += 1
        self.rhythm.wakes += 1
        with self._guard:
            self._addon, self._used, self._leaving = addon, self._steady(), None
        if usual and not self.pinned:
            self._woken(self._clock() + self.rhythm.patience(usual))

    def _touch(self) -> None:
        now = self._steady()
        if self._used:
            self.rhythm.used_after(now - self._used)
        self._used = now

    @contextmanager
    def using(self) -> Iterator[Addon]:
        """Keep the addon awake for as long as this lasts."""
        addon = self.enter()
        try:
            yield addon
        finally:
            self.leave()

    def enter(self) -> Addon:
        """Like ``using``, for work that ends somewhere else. ``leave`` has to follow exactly once."""
        while True:
            self.wake()
            with self._guard:
                if self._addon is not None:
                    self._users += 1
                    return self._addon

    def enter_now(self) -> Addon | None:
        """Like ``enter``, but only if the addon is awake. This never waits."""
        with self._guard:
            if self._addon is not None:
                self._touch()
                self._users += 1
            return self._addon

    def leave(self) -> None:
        with self._guard:
            self._users -= 1
            self._used = self._steady()
            free = self._users == 0 and self._addon is not None and not self.pinned
        if free and (usual := self._usual()):
            self._woken(self._clock() + self.rhythm.patience(usual))

    def pin(self, pinned: bool) -> None:
        """Keep the addon awake from now on, or let it rest again when nobody uses it."""
        self._database.write(
            "INSERT INTO stands (addon, pinned) VALUES (?, ?) ON CONFLICT (addon) DO UPDATE SET pinned = excluded.pinned",
            self.id, pinned,
        )  # fmt: skip
        self.pinned = pinned
        if pinned:
            self.wake()
        elif usual := self._usual():
            self._woken(self._clock() + self.rhythm.patience(usual))

    # --- Going to rest ---

    def rest_time(self, usual: float) -> float | None:
        """When it may rest, by the clock on the wall."""
        if self._addon is None or self._users or self.pinned or not usual:
            return None
        return self._clock() + self._used + self.rhythm.patience(usual) - self._steady()

    def rest(self) -> bool:
        """Let go of the addon, if nobody uses it. Return whether that was possible."""
        with self._database.lock:
            with self._guard:
                addon, used = self._addon, self._users > 0
            if addon is None:
                return False
            if used or self._busy(self.id) or not addon.may_rest():
                with self._guard:
                    self._used = self._steady()  # Ask again later.
                return False
            kept = addon.carry_over()
            with self._guard:
                if self._users:
                    return False
                leaving = self._leaving = threading.Event()
                self._addon, self._rested, self._kept = None, self._steady(), kept
                self.derived = None
            self._write_down()
        try:
            self._end(self)
            addon.close()
        finally:
            leaving.set()
        return True

    def _write_down(self) -> None:
        rhythm = self.rhythm
        self._database.write(
            "INSERT INTO stands (addon, gap, strain, wakes, used) VALUES (?, ?, ?, ?, ?) ON CONFLICT (addon) DO UPDATE"
            " SET gap = excluded.gap, strain = excluded.strain, wakes = excluded.wakes, used = excluded.used",
            self.id, rhythm.gap, rhythm.strain, rhythm.wakes, self._clock(),
        )  # fmt: skip

    def close(self) -> None:
        """The addon was switched off, or Veil ends."""
        with self._database.lock, self._guard:
            self._closed = True
            addon, self._addon, self.derived = self._addon, None, None
        if addon is not None:
            addon.close()

    # --- What others ask an addon for ---

    def find_files(self, search: str, kinds: Sequence[str], start: int, limit: int) -> FilePage:
        with self.using() as addon:
            return addon.find_files(search, kinds, start, limit)

    def locate_file(self, item_id: str) -> OfferedFile | None:
        with self.using() as addon:
            return addon.locate_file(item_id)

    def add_beside(self, item_id: str, ending: str, data: bytes) -> str:
        with self.using() as addon:
            return addon.add_beside(item_id, ending, data)

    def offered_folders(self) -> Sequence[OfferedFolder]:
        with self.using() as addon:
            return addon.offered_folders()

    def offered_folder(self, folder_id: str) -> OfferedFolder | None:
        with self.using() as addon:
            return addon.offered_folder(folder_id)

    def files_below(self, folder_id: str, kinds: Sequence[str], deep: bool, limit: int) -> FilePage:
        with self.using() as addon:
            return addon.files_below(folder_id, kinds, deep, limit)

    def swap_file(self, item_id: str, made: Path, ending: str, seen: Seen) -> str:
        with self.using() as addon:
            return addon.swap_file(item_id, made, ending, seen)

    def keep_file(self, name: str, path: Path) -> str:
        with self.using() as addon:
            return addon.keep_file(name, path)

    def keep_to_share(self, name: str, path: Path) -> str:
        with self.using() as addon:
            return addon.keep_to_share(name, path)

    def keep_cards(self, source: str, deck: str, cards: Sequence[StudyCard]) -> KeptCards:
        with self.using() as addon:
            return addon.keep_cards(source, deck, cards)

    def files_added(self, folder: Path, files: Sequence[Path]) -> None:
        with self.using() as addon:
            addon.files_added(folder, files)

    def page_of_file(self, folder: Path, file: Path) -> str:
        with self.using() as addon:
            return addon.page_of_file(folder, file)

    def find_items(self, query: Query) -> Sequence[Found]:
        if not self.about.can_search:
            return ()
        with self.using() as addon:
            return addon.find_items(query)

    def use_tool(self, job: Job, name: str, arguments: Mapping[str, Any]) -> ToolAnswer:
        with self.using() as addon:
            return addon.use_tool(job, name, arguments)

    def find_links(self, url: str) -> Sequence[FoundFile]:
        with self.using() as addon:
            return addon.find_links(url)

    def sound_library(self) -> dict[str, Any]:
        with self.using() as addon:
            return addon.sound_library()

    def check_sound_place(self, place: SoundPlace) -> None:
        with self.using() as addon:
            addon.check_sound_place(place)

    def keep_sound(self, path: Path, facts: SoundFacts, place: SoundPlace) -> KeptSound:
        with self.using() as addon:
            return addon.keep_sound(path, facts, place)

    def sound_loader(self) -> dict[str, Any]:
        with self.using() as addon:
            return addon.sound_loader()

    def look_for_sounds(self, url: str) -> dict[str, Any]:
        with self.using() as addon:
            return addon.look_for_sounds(url)

    def load_sounds(self, order: Mapping[str, Any]) -> dict[str, Any]:
        with self.using() as addon:
            return addon.load_sounds(order)

    def glance(self, name: str) -> Glance | None:
        with self.using() as addon:
            return addon.glance(name)

    def figures(self) -> Figures | None:
        with self.using() as addon:
            return addon.figures()

    def dated_items(self, feed: str, first: date, last: date) -> Sequence[DatedItem]:
        with self.using() as addon:
            return addon.dated_items(feed, first, last)

    def measured(self, measure: str, first: date, last: date) -> Mapping[date, float]:
        with self.using() as addon:
            return addon.measured(measure, first, last)

    def insight(self, first: date, last: date) -> Details | None:
        with self.using() as addon:
            return addon.insight(first, last)

    def plan_reminders(self, now: float) -> None:
        with self.using() as addon:
            addon.plan_reminders(now)

    def reminder_due(self, reminder: Reminder) -> Note | None:
        with self.using() as addon:
            return addon.reminder_due(reminder)

    def note_action(self, key: str, action: str) -> None:
        with self.using() as addon:
            addon.note_action(key, action)

    def services_in_use(self) -> Collection[str]:
        with self.using() as addon:
            return addon.services_in_use()


class Addons(Mapping[str, "Addon"]):
    """All addons that are switched on, by their id. Taking one out wakes it. Use ``Stand`` for anything that can do without."""

    def __init__(self, stands: Callable[[], Mapping[str, Stand]]) -> None:
        self._stands = stands

    def __getitem__(self, addon_id: str) -> Addon:
        return self._stands()[addon_id].wake()

    def __contains__(self, addon_id: object) -> bool:
        return addon_id in self._stands()

    def __iter__(self) -> Iterator[str]:
        return iter(self._stands())

    def __len__(self) -> int:
        return len(self._stands())


def ring(stand: Stand, alarms: Alarms, clock: Callable[[], float]) -> None:
    """Let an addon do what it wanted to do now. It says itself when it wants to be woken again."""
    before = alarms.of(stand.id)
    try:
        with stand.using() as addon:
            addon.time_has_come()
    except Exception as exc:
        log.warning("%s could not do what it woke up for: %s", stand.id, type(exc).__name__)
    after = alarms.of(stand.id)
    if after is not None and (after == before or after <= clock()):
        alarms.set(stand.id, clock() + (RETRY if after == before else PAUSE))
