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
from typing import TYPE_CHECKING, Any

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
    from veil.core.community.workshop import House, Workshop

log = logging.getLogger("veil")

MAX_CRASHES = 5  # In a row.
PATIENCE = 10.0  # Seconds for an addon that is being switched off while Veil closes.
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
        self._workshop: Workshop | None = None
        # Its own lock: work that ends counts here while somebody with another one waits for its end.
        self._crash_lock = threading.Lock()
        self._ending: list[threading.Thread] = []  # They switch off addons that only crash.
        self._closed = False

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
        with self._crash_lock:
            if self._closed:
                return
            if crashed:
                self.places.refused.crashed(addon_id)
            self._crashes[addon_id] = self._crashes[addon_id] + 1 if crashed else 0
            if self._crashes[addon_id] != MAX_CRASHES:
                return
            end = self.end_draft if addon_id in self._registry.drafts else self.on_crash
            # Ending the addon waits for its work, and this is called by its work.
            thread = threading.Thread(target=end, args=(addon_id,), daemon=True)
            self._ending = [item for item in self._ending if item.is_alive()] + [thread]
            thread.start()

    # --- Drafts, see ``Workshop`` ---

    def try_out(self, addon_id: str, package: Package, mark: str) -> None:
        """Start an addon that this person is just writing. ``mark`` says which tables it has."""
        from veil.core.community.guest import make

        self._database.write("INSERT OR REPLACE INTO community_kept VALUES (?, ?, ?)", addon_id, "", mark)
        with self._crash_lock:
            self._crashes.pop(addon_id, None)
        self._registry.try_out(make(package, self._runner, self.places, self._ran))

    def draft_of(self, addon_id: str) -> str:
        """The mark of the last draft, if it left anything."""
        rows = self._database.read("SELECT source FROM community_kept WHERE id = ?", addon_id)
        return str(rows[0]["source"]) if rows else ""

    def equip(self, house: Callable[[], House]) -> None:
        """Let this person write addons. Nothing of it is loaded before somebody does."""

        def workshop() -> Workshop:
            from veil.core.community.workshop import Workshop

            if self._workshop is None:
                self._workshop = Workshop(house(), self, self._jobs.folder.parent / "workshop")
            return self._workshop

        self._registry.workshop = workshop

    def describe_draft(self, addon_id: str) -> dict[str, Any]:
        stand = self._registry.drafts.get(addon_id)
        if stand is None:
            raise Problem("The preview has ended. Start it again.", status=404)
        return self._registry.public([stand])[0]

    def end_draft(self, addon_id: str) -> None:
        self._registry.end_draft(addon_id)
        self._jobs.forget(addon_id)

    # --- What the copies saved ---

    def claim(self, item: Installed) -> None:
        """Remember to whom the saved data belongs. After a restore it could be that of another author."""
        kept = self._database.read("SELECT source FROM community_kept WHERE id = ?", item.id)
        if kept and kept[0]["source"] != item.source:
            self.forget(item.id)
        self._database.write("INSERT OR REPLACE INTO community_kept VALUES (?, ?, ?)", item.id, item.package.manifest.name, item.source)  # fmt: skip

    def kept(self) -> dict[str, tuple[str, str]]:
        """The names and sources of all addons that saved something here."""
        rows = self._database.read(
            "SELECT * FROM community_kept WHERE id NOT LIKE 'x--%' ORDER BY name COLLATE NOCASE"
        )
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
        for row in self._database.read("SELECT id FROM community_kept WHERE id LIKE 'x--%'"):
            self.forget(row["id"])  # Nobody tries a draft from before.
        if self._folder.is_dir():
            self.places.library.clean_up()

    def close(self) -> None:
        with self._crash_lock:
            self._closed, ending = True, self._ending
        for thread in ending:  # They still need the database.
            thread.join(PATIENCE)
        if "places" in self.__dict__:
            self.places.databases.close()
