# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The addons by other people as one person has them: running copies, and everything that they saved for this person.

The owner installs an addon once for the whole household. Each person gets an own copy of it, with an own database, own
files and an own secret address for its page, so an addon never learns that there is somebody else.
"""

from __future__ import annotations

import logging
import threading
from collections import Counter
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING

from veil.core.community.tables import OWNER
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.jobs import JobEngine
from veil.core.registry import AddonRegistry
from veil.core.settings import Settings
from veil.security.secrets import SecretStore

if TYPE_CHECKING:
    from veil.core.community.extras import Places
    from veil.core.community.packages import Package
    from veil.core.community.runner import Runner

log = logging.getLogger("veil")

MAX_CRASHES = 5  # In a row.
DAMAGED = N("Its files were changed or are missing. Install it again.")


@dataclass(frozen=True)
class Installed:
    id: str  # With the prefix.
    source: str
    sha256: str
    trouble: str
    package: Package


class Guests:
    """``on_crash`` hears about an addon that only crashes for this person. Its copy has ended then."""

    def __init__(self, database: Database, secret_store: SecretStore, jobs: JobEngine, registry: AddonRegistry,
                 storage: Path) -> None:  # fmt: skip
        self._database = database
        self._secrets = secret_store
        self._jobs = jobs
        self._registry = registry
        self._folder = storage / OWNER
        self.on_crash: Callable[[str], None] = self.stop
        self._crashes: Counter[str] = Counter()
        # Its own lock: work that ends counts here while somebody with another one waits for its end.
        self._crash_lock = threading.Lock()

    @cached_property
    def places(self) -> Places:
        """Where the copies keep things. Without any addon by other people, nobody needs this."""
        from veil.core.community.extras import Places, Shown
        from veil.core.community.rights import Refused
        from veil.core.community.services import Data
        from veil.core.community.shelf import Databases, Library
        from veil.core.community.told import TellTables

        return Places(Data(self._database), Databases(self._folder), Library(self._database, self._folder), Shown(self._database), TellTables(self._database), Refused(self._database))  # fmt: skip

    @cached_property
    def _runner(self) -> Runner:
        from veil.core.community.runner import Runner

        return Runner()

    # --- Running copies ---

    def start(self, item: Installed, taken: Sequence[str], revoked: Collection[str] = ()) -> str:
        """Start the copy of this person. Return an empty text, or why that did not work."""
        from veil.core.community.guest import make
        from veil.core.community.sources import check_stranger

        self.claim(item)
        try:
            if not item.package.is_complete():
                raise Problem(DAMAGED)
            check_stranger(item.package.manifest, taken)  # Veil may have an addon of this name now.
            self._registry.add(make(item.package, self._runner, self.places, self._ran, revoked))
        except Exception as exc:
            if not isinstance(exc, Problem):
                log.exception("The addon %s could not be started", item.id)
            return str(exc) if isinstance(exc, Problem) else t("It could not be started.")
        with self._crash_lock:
            self._crashes.pop(item.id, None)
        return ""

    def stop(self, addon_id: str) -> None:
        self._registry.remove(addon_id)

    def _ran(self, addon_id: str, crashed: bool) -> None:
        """Count crashes in a row, and end an addon that only crashes."""
        if crashed:
            self.places.refused.crashed(addon_id)
        with self._crash_lock:
            self._crashes[addon_id] = self._crashes[addon_id] + 1 if crashed else 0
            blocked = self._crashes[addon_id] == MAX_CRASHES
        if blocked:
            # Ending the addon waits for its work, and this is called by its work.
            threading.Thread(target=self.on_crash, args=(addon_id,), daemon=True).start()

    # --- What the copies saved ---

    def claim(self, item: Installed) -> None:
        """Remember to whom the saved data belongs. After a restore it could be that of another author."""
        kept = self._database.read("SELECT source FROM community_kept WHERE id = ?", item.id)
        if kept and kept[0]["source"] != item.source:
            self.forget(item.id)
        self._database.write("INSERT OR REPLACE INTO community_kept VALUES (?, ?, ?)", item.id, item.package.manifest.name, item.source)  # fmt: skip

    def kept(self) -> dict[str, tuple[str, str]]:
        """The names and sources of all addons that saved something here."""
        rows = self._database.read("SELECT * FROM community_kept ORDER BY name COLLATE NOCASE")
        return {row["id"]: (row["name"], row["source"]) for row in rows}

    def leave(self, addon_id: str, *, keep_data: bool) -> None:
        """The addon was removed from this computer."""
        self.stop(addon_id)
        self._jobs.forget(addon_id)
        if not keep_data:
            self.forget(addon_id)

    def state(self, addon_id: str) -> str:
        """Whether the copy of this person is awake, resting, switched off by them, or not there at all. This wakes nothing."""
        stand = self._registry.stands.get(addon_id)
        if stand is None:
            return "off" if addon_id in self._registry.known() else "stopped"
        return "awake" if stand.present is not None else "resting"

    def forget(self, addon_id: str) -> None:
        """Delete everything that an addon saved for this person."""
        with self._database.transaction():
            self.places.data.forget(addon_id)
            Settings(self._database, self._secrets, addon_id, ()).forget()
            self._secrets.forget(f"tool/{addon_id}/")
            self._database.write("DELETE FROM settings WHERE owner = 'addons' AND name = ?", addon_id)
            self._database.write("DELETE FROM community_kept WHERE id = ?", addon_id)
        self.places.forget(addon_id)

    @property
    def cache(self) -> Path:
        return self._jobs.folder.parent

    def clean_up(self) -> None:
        if self._folder.is_dir():
            self.places.library.clean_up()

    def close(self) -> None:
        if "places" in self.__dict__:
            self.places.databases.close()
