# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Everything that belongs to one person. Each profile has a space, and no space knows another one.

A space has an own folder with an own database, and own objects for everything that runs: tasks, events, uploads, small
pictures, reminders and all addons. So nothing in Veil has to compare who asks for something with whom it belongs to.
What somebody else has does not exist in this space. What belongs to the computer is in ``Application``.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Sequence
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING

from veil.core import folder_book, home, jobs, navigation, settings, sharing, stands, statistics, themes
from veil.core.backup import center as backup
from veil.core.backup.contents import Contents
from veil.core.backup.swap import TRYING, Swap
from veil.core.binaries import Binaries
from veil.core.calendar_feeds import FeedSource
from veil.core.captions import store as captions
from veil.core.community import tables as community
from veil.core.community.guests import Guests
from veil.core.database import Database, Migration, fit
from veil.core.described import Described
from veil.core.events import EventBus
from veil.core.folder_book import FolderBook
from veil.core.folders import Folders
from veil.core.home import Home
from veil.core.household import people
from veil.core.household.common import Seat
from veil.core.household.copies import Copies
from veil.core.household.people import Profile
from veil.core.i18n import AUTOMATIC, ENGLISH, N, languages, speaking, t
from veil.core.jobs import JobEngine, Lanes
from veil.core.lifecycle import Lifecycle, Rhythm
from veil.core.navigation import Navigation
from veil.core.notifications import store as notes
from veil.core.notifications import tasks
from veil.core.notifications.center import VEIL, Notifications, Sender
from veil.core.notifications.host import HostNotes
from veil.core.notifications.notes import Source
from veil.core.picker import FolderPicker
from veil.core.registry import AddonRegistry
from veil.core.services import registry as services
from veil.core.services.registry import Services
from veil.core.settings import Setting
from veil.core.themes import Themes
from veil.core.web import tables as web_search
from veil.security import secrets
from veil.security.outbound import OutboundClient
from veil.security.paths import FolderRights
from veil.security.secrets import KeyKeeper, SecretStore

if TYPE_CHECKING:
    from veil.core.dictation import Dictation
    from veil.core.language.center import LocalModels
    from veil.core.media.playback import Playback
    from veil.core.stands import Stand
    from veil.core.subtitles import Subtitles
    from veil.core.tts import Mouth, Speech


log = logging.getLogger("veil")

# What Veil knows about a person. ``heard`` is the language in which their page was open the last time.
PERSON = (
    Setting("language", "choice", N("Language"), default=AUTOMATIC, choices=(AUTOMATIC, *languages())),
    Setting("preload", "switch", N("Preload my most used tools"), default=False),
    Setting("heard", "choice", "", default=ENGLISH, choices=tuple(languages())),
    Setting("voice", "text", N("Voice"), default=""),  # Empty: the best one for the language.
    Setting("voice_speed", "number", N("Speaking speed"), default=100, minimum=70, maximum=160),
)


def steps(addons: Sequence[type[Described]]) -> dict[str, Sequence[Migration]]:
    """Return everything that has to be in the database of a person."""
    return {
        "secrets": secrets.MIGRATIONS,
        "settings": settings.MIGRATIONS,
        "jobs": jobs.MIGRATIONS,
        "themes": themes.MIGRATIONS,
        "navigation": navigation.MIGRATIONS,
        "home": home.MIGRATIONS,
        "folder_book": folder_book.MIGRATIONS,
        "services": services.MIGRATIONS,
        "community": community.MIGRATIONS,
        "backup": backup.MIGRATIONS,
        "notifications": notes.MIGRATIONS,
        "stands": stands.MIGRATIONS,
        "statistics": statistics.MIGRATIONS,
        "captions": captions.MIGRATIONS,
        "web_search": web_search.MIGRATIONS,
        # Only the number: an older version must notice that the database of the computer is newer than it knows.
        "household": tuple(() for _ in people.MIGRATIONS),
        **AddonRegistry.migrations(addons),
    }


class Space:
    """The space of one profile. ``furnish`` completes it with what it needs from the computer."""

    addons: AddonRegistry
    backups: backup.Backups
    guests: Guests
    sender: Sender
    navigation: Navigation
    home: Home
    statistics: statistics.Statistics

    def __init__(
        self, profile: Profile | None, folders: Folders, addons: Sequence[type[Described]], *,
        keepers: Callable[[Path], list[KeyKeeper]], lanes: Lanes, rights: FolderRights, messages: HostNotes,
        lifecycle: Lifecycle, restored: bool = False, careful: bool = False,
    ) -> None:  # fmt: skip
        """Open the data. ``profile`` is only missing for the owner until the database of the computer is open.

        ``restored`` says that the owner put data from a backup in place here, and is just trying it.
        """
        self._profile = profile
        self.folders = folders.create()
        self.rights = rights
        self.lifecycle = lifecycle
        self.careful = careful  # See ``CrashBook``.
        self.event_streams = 0
        self.closed = False
        self._guard = threading.Lock()  # For the three below. Nothing else is called while it is held.
        self._users = 0
        self._used = time.monotonic()
        self._leaving = False
        self._heard = ""
        self._classes = addons
        self.steps = steps(addons)
        # A backup changes places with the present data before anything is opened.
        self.swap = Swap(folders.data)
        restoring = self.restoring = self.swap.apply() == TRYING or restored
        if profile is not None:
            fit(folders.data / "veil.db", self.steps)
        self.database = Database(folders.data / "veil.db")
        try:
            self.database.migrate(self.steps)
            if restoring:
                for addon in addons:
                    addon.restored(self.database, folders.files / addon.id)
                stands.forget_times(self.database)
            self.secrets = SecretStore(self.database, keepers(folders.data))
            self.person = settings.Settings(self.database, self.secrets, "person", PERSON)
            self.themes = Themes(self.database)
            self.events = EventBus()
            self.jobs = JobEngine(self.database, self.events, folders.cache / "jobs", lanes=lanes)
            self.jobs.voice = self.voice
            self.folder_book = FolderBook(self.database)
            self.picker = FolderPicker(self.folder_book.name)
            self.notifications = Notifications(self.database, self.secrets, self.events, messages)
            self.notifications.voice = self.voice
            # A game or a recording is not disturbed by anything that can wait.
            self.notifications.busy = lambda: lanes.governor.look().busy
            if restoring:
                self.notifications.forget_plans()
        except BaseException:
            self.database.close()
            raise

    @property
    def profile(self) -> Profile:
        assert self._profile is not None  # noqa: S101 - set before anybody can use Veil
        return self._profile

    @profile.setter
    def profile(self, value: Profile) -> None:
        self._profile = value

    @property
    def is_owner(self) -> bool:
        return self.profile.is_owner

    def voice(self) -> str:
        """The language in which Veil talks to this person when no page asks, such as in a reminder."""
        chosen: str = self.person.get("language")
        return self.person.get("heard") if chosen == AUTOMATIC else chosen

    def chosen_language(self) -> str:
        """The language that this person chose, or nothing for the one of the browser and the computer."""
        chosen: str = self.person.get("language")
        return "" if chosen == AUTOMATIC else chosen

    def hear(self, language: str) -> None:
        """A page of this person is open in this language."""
        if language != self._heard:
            self._heard = language
            if self.person.get("heard") != language:
                self.person.set("heard", language)

    def contents(self, data: Path) -> Contents:
        """Describe what belongs to a person whose data is in this folder."""
        return Contents(self._classes, data, data / self.folders.files.relative_to(self.folders.data))

    def furnish(
        self,
        outbound: OutboundClient,
        binaries: Binaries,
        services: Services,
        seat: Seat,
        everybody: Copies | None = None,
        local_models: Callable[[], LocalModels] | None = None,
        mouth: Callable[[], Mouth] | None = None,
    ) -> None:
        """Start the addons and everything around them. If that fails, whoever called this closes the database.

        ``everybody`` is what only the owner has: a way to put the whole household into a backup. ``local_models`` are the same for all.
        """
        folders, owner = self.folders, self.rights.chooses
        self._mouth, self._services = mouth, services
        sender = self.sender = self.notifications.take(
            Source(
                VEIL,
                "Veil",
                "house",
                (backup.TOPIC, tasks.TOPIC, sharing.TOPIC),
                usual=True,
                page=False,
                kind="veil",
            )
        )
        self.jobs.on_end.append(tasks.TaskNews(sender, self._place_of, self.notifications.hides))
        contents = self.contents(folders.data)
        self.backups = backup.Backups(
            self.database, self.secrets, self.jobs, services, self.events, contents, self.steps, self.swap, sender,
            everybody,
        )  # fmt: skip
        self.addons = AddonRegistry(
            self._classes, self.database, self.secrets, self.jobs, outbound, self.picker, binaries, self.events,
            folders.files, services, self.notifications, self.rights, seat, self.lifecycle, local_models=local_models,
        )  # fmt: skip
        self.addons.shared.main = self.folder_book.main
        self.addons.calendar_feeds.take(
            FeedSource(VEIL, "Veil", "house", (backup.FEED,), self.backups.dated_items, page=False, kind="veil")
        )  # fmt: skip
        self.navigation = Navigation(self.database, self.addons.known, aside=self.addons.aside)
        self.statistics = statistics.Statistics(self.database, folders, lambda: self.addons.stands)
        self.jobs.on_end.append(self.statistics.job_ended)
        self.addons.measures.count = self.statistics.happened
        self.home = Home(self.database, self.addons, folders.data, self.jobs.active, computer=owner)
        self.guests = Guests(self.database, self.secrets, self.jobs, self.addons, folders.files)
        contents.copiers["community/databases"] = lambda *file: self.guests.places.databases.copy_file(*file)

    @cached_property
    def subtitles(self) -> Subtitles:
        from veil.core.subtitles import Subtitles

        return Subtitles(self.addons.inputs, self.addons.captions.subtitles_of)

    @cached_property
    def dictation(self) -> Dictation:
        from veil.core.dictation import Dictation

        return Dictation(self.jobs, self.addons.transcriber)

    @cached_property
    def speech(self) -> Speech:
        from veil.core.tts import Speech

        assert self._mouth is not None  # noqa: S101 - whoever furnishes a space for pages names it.
        return Speech(self.jobs, self._mouth(), self._services)

    @cached_property
    def playback(self) -> Playback:
        from veil.core.media.playback import Playback

        return Playback(self.addons.inputs, self.folders.cache / "frames")

    def _place_of(self, worker: str) -> tuple[str, str]:
        """The name of whoever runs a job, and where its page is."""
        if stand := self.addons.find(worker):
            return stand.name, stand.id
        if worker == sharing.OWNER:
            return t("Shared with you"), "shared"
        return (t("Backups"), "settings/backup") if worker == backup.OWNER else ("Veil", "settings/general")

    def get_ready(self) -> list[str]:
        """Wake the tools that this person opens most, if they want that, while the page still loads. Return which ones they are."""
        if self.careful or not self.person.get("preload"):
            return []
        favourites = self.statistics.favourites()
        cold = [self.addons.stands[name] for name in favourites if self.addons.stands[name].present is None]
        if cold and not self.jobs.governor.look().busy:
            threading.Thread(target=self._wake, args=(cold,), daemon=True, name="ready").start()
        return favourites

    def _wake(self, stands: Sequence[Stand]) -> None:
        for stand in stands:
            try:
                stand.wake()
            except Exception as exc:  # Whoever opens it sees what is wrong.
                log.warning("%s could not get ready: %s", stand.id, type(exc).__name__)
                return

    def answers(self) -> bool:
        """Whether the data can be used. It is asked once after a restore."""
        return bool(self.database.read("PRAGMA quick_check(1)")[0][0] == "ok")

    def start(self) -> None:
        self.guests.clean_up()
        if self.careful:
            # Only what somebody asks for. Reminders still come, because medicine cannot wait for a repair.
            self.jobs.start(wait=True)
            self.notifications.start()
            return
        self.jobs.start()
        self.backups.start()
        self.addons.look_ahead()
        self.notifications.start()
        self.lifecycle.join(self)

    # --- Rest, see ``Lifecycle``. The space of the owner stays open, but its addons rest. ---

    def hold(self) -> bool:
        """Keep the space open, until ``release``. Return whether it is still open."""
        with self._guard:
            if self._leaving or self.closed:
                return False
            self._users += 1
            return True

    def release(self) -> None:
        with self._guard:
            self._users -= 1
            self._used = time.monotonic()

    def next_time(self, usual: float) -> float | None:
        return self.addons.next_time(usual)

    def work(self, usual: float, *, everything: bool = False) -> int:
        with speaking(self.voice()):
            return self.addons.work(usual, everything=everything)

    def relax(self) -> None:
        self.database.relax()

    def rest_time(self, rhythm: Rhythm, usual: float) -> float | None:
        """When all of this may be closed, if nobody comes until then."""
        if self._users or not usual:
            return None
        times = [time.time() + self._used + rhythm.patience(usual) - time.monotonic()]
        for stand in self.addons.awake:
            if (at := stand.rest_time(usual)) is None:
                return None
            times.append(at + 1.0)  # Its addons go first.
        return max(times)

    def leave(self) -> bool:
        """Let nobody in any more, if nobody is there and nothing goes on. ``close`` has to follow."""
        busy = bool(self.addons.awake) or self.jobs.is_busy()
        with self._guard:
            if busy or self._users:
                self._used = time.monotonic()  # Ask again later.
                return False
            self._leaving = True
            return True

    def next_moment(self) -> float | None:
        """When something happens here by itself, so that the space has to be open."""
        times = (
            self.addons.alarms.next(self.addons.stands), self.notifications.next_time(), self.jobs.next_time(),
            self.backups.alarm.at,
        )  # fmt: skip
        return min((at for at in times if at is not None), default=None)

    def close(self) -> None:
        self.lifecycle.leave(self)
        self.closed = True
        self.events.close()
        self.backups.close()
        self.jobs.close()
        self.notifications.close()
        self.addons.close()
        if "playback" in self.__dict__:
            self.playback.close()
        self.guests.close()
        self.database.close()
