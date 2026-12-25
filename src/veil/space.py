# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Everything that belongs to one person. Each profile has a space, and no space knows another one.

A space has an own folder with an own database, and own objects for everything that runs: tasks, events, uploads, small
pictures, reminders and all addons. So nothing in Veil has to compare who asks for something with whom it belongs to.
What somebody else has does not exist in this space. What belongs to the computer is in ``Application``.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from veil.core import home, jobs, navigation, settings, themes
from veil.core.backup import center as backup
from veil.core.backup.contents import Contents
from veil.core.backup.swap import TRYING, Swap
from veil.core.binaries import Binaries
from veil.core.calendar_feeds import FeedSource
from veil.core.community import library as community
from veil.core.community.guests import Guests
from veil.core.contract import Addon
from veil.core.database import Database, Migration, fit
from veil.core.events import EventBus
from veil.core.folders import Folders
from veil.core.home import Home
from veil.core.household import people
from veil.core.household.common import Seat
from veil.core.household.copies import Copies
from veil.core.household.people import Profile
from veil.core.jobs import JobEngine, Lanes
from veil.core.media.playback import Playback
from veil.core.navigation import Navigation
from veil.core.notifications import store as notes
from veil.core.notifications import tasks
from veil.core.notifications.center import VEIL, Notifications
from veil.core.notifications.host import HostNotes
from veil.core.notifications.notes import Source
from veil.core.picker import FolderPicker
from veil.core.registry import AddonRegistry
from veil.core.services import registry as services
from veil.core.services.registry import Services
from veil.core.subtitles import Subtitles
from veil.core.themes import Themes
from veil.security import secrets
from veil.security.outbound import OutboundClient
from veil.security.paths import FolderRights
from veil.security.secrets import KeyKeeper, SecretStore


def steps(addons: Sequence[type[Addon]]) -> dict[str, Sequence[Migration]]:
    """Return everything that has to be in the database of a person."""
    return {
        "secrets": secrets.MIGRATIONS,
        "settings": settings.MIGRATIONS,
        "jobs": jobs.MIGRATIONS,
        "themes": themes.MIGRATIONS,
        "navigation": navigation.MIGRATIONS,
        "home": home.MIGRATIONS,
        "services": services.MIGRATIONS,
        "community": community.MIGRATIONS,
        "backup": backup.MIGRATIONS,
        "notifications": notes.MIGRATIONS,
        # Only the number: an older version must notice that the database of the computer is newer than it knows.
        "household": tuple(() for _ in people.MIGRATIONS),
        **AddonRegistry.migrations(addons),
    }


class Space:
    """The space of one profile. ``furnish`` completes it with what it needs from the computer."""

    addons: AddonRegistry
    backups: backup.Backups
    guests: Guests
    navigation: Navigation
    home: Home
    subtitles: Subtitles
    playback: Playback

    def __init__(
        self, profile: Profile | None, folders: Folders, addons: Sequence[type[Addon]], *,
        keepers: Callable[[Path], list[KeyKeeper]], lanes: Lanes, rights: FolderRights, messages: HostNotes,
        restored: bool = False,
    ) -> None:  # fmt: skip
        """Open the data. ``profile`` is only missing for the owner until the database of the computer is open.

        ``restored`` says that the owner put data from a backup in place here, and is just trying it.
        """
        self._profile = profile
        self.folders = folders.create()
        self.rights = rights
        self.event_streams = 0
        self.closed = False
        self._classes = addons
        self.steps = steps(addons)
        # A backup changes places with the present data before anything is opened.
        self.swap = Swap(folders.data)
        restoring = self.swap.apply() == TRYING or restored
        if profile is not None:
            fit(folders.data / "veil.db", self.steps)
        self.database = Database(folders.data / "veil.db")
        try:
            self.database.migrate(self.steps)
            if restoring:
                for addon in addons:
                    addon.restored(self.database, folders.files / addon.id)
            self.secrets = SecretStore(self.database, keepers(folders.data))
            self.themes = Themes(self.database)
            self.events = EventBus()
            self.jobs = JobEngine(self.database, self.events, folders.cache / "jobs", lanes=lanes)
            self.picker = FolderPicker()
            self.notifications = Notifications(self.database, self.secrets, self.events, messages)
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
    ) -> None:
        """Start the addons and everything around them. If that fails, whoever called this closes the database.

        ``everybody`` is what only the owner has: a way to put the whole household into a backup.
        """
        folders, owner = self.folders, self.rights.chooses
        sender = self.notifications.take(
            Source(VEIL, "Veil", "house", (backup.TOPIC, tasks.TOPIC), usual=True, page=False, kind="veil")
        )
        self.jobs.on_end.append(tasks.TaskNews(sender, self._place_of))
        contents = self.contents(folders.data)
        self.backups = backup.Backups(
            self.database, self.secrets, self.jobs, services, self.events, contents, self.steps, self.swap, sender,
            everybody,
        )  # fmt: skip
        self.addons = AddonRegistry(
            self._classes, self.database, self.secrets, self.jobs, outbound, self.picker, binaries, self.events,
            folders.files, services, self.notifications, self.rights, seat,
        )  # fmt: skip
        self.addons.calendar_feeds.take(
            FeedSource(VEIL, "Veil", "house", (backup.FEED,), self.backups.dated_items, page=False, kind="veil")
        )  # fmt: skip
        self.navigation = Navigation(self.database, self.addons.known)
        self.home = Home(self.database, self.addons, folders.data, self.jobs.active, computer=owner)
        self.guests = Guests(self.database, self.secrets, self.jobs, self.addons, folders.files)
        contents.copiers["community/databases"] = self.guests.places.databases.copy_file
        self.subtitles = Subtitles(self.addons.inputs)
        self.playback = Playback(self.addons.inputs, folders.cache / "frames")

    def _place_of(self, worker: str) -> tuple[str, str]:
        """The name of whoever runs a job, and where its page is."""
        if addon := self.addons.addons.get(worker):
            return addon.name, addon.id
        return ("Backups", "settings/backup") if worker == backup.OWNER else ("Veil", "settings/program")

    def answers(self) -> bool:
        """Whether the data can be used. It is asked once after a restore."""
        return bool(self.database.read("PRAGMA quick_check(1)")[0][0] == "ok")

    def start(self) -> None:
        self.guests.clean_up()
        self.jobs.start()
        self.backups.start()
        self.notifications.start()

    def close(self) -> None:
        self.closed = True
        self.events.close()
        self.backups.close()
        self.jobs.close()
        self.notifications.close()
        self.addons.close()
        self.playback.close()
        self.guests.close()
        self.database.close()
