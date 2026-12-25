# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the people of a household share inside of Veil, such as a Drop for everybody.

Everything else belongs to one person. An addon that has something for all of them says so with ``Together``. The owner
decides whether it exists. It has an own folder with an own database, so it never touches what anybody has alone. While
it is switched off, nothing of it is open.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, TypeVar

from veil.core.database import Database, Migration, fit
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.lifecycle import RETRY
from veil.core.settings import Setting, Settings
from veil.security.files import private_folder
from veil.security.secrets import SecretStore

if TYPE_CHECKING:
    from veil.core.described import Described

log = logging.getLogger("veil")
SWITCH = "on"


@dataclass(frozen=True)
class Together:
    """What an addon keeps for the whole household. ``settings`` belong to the owner."""

    name: str
    description: str
    migrations: Sequence[Migration]
    begin: Callable[[Common], Part]  # Makes the one object that looks after the shared data.
    settings: Sequence[Setting] = ()


class Part(Protocol):
    """What an addon does with the shared data. There is one for all people."""

    def time_has_come(self) -> None:
        """The moment is there that ``Common.wake_at`` asked for."""

    def may_rest(self) -> bool:
        """Whether nothing goes on that would be lost."""

    def close(self) -> None: ...


P = TypeVar("P", bound=Part)


class Common:
    """The shared data of one addon."""

    def __init__(
        self, addon_id: str, together: Together, folder: Path, settings: Settings, tell: Callable[[], None],
        wake_at: Callable[[float | None], None],
    ) -> None:  # fmt: skip
        self.settings = settings
        self.wake_at = wake_at
        self._begin = together.begin
        self.tell = tell
        path, steps = private_folder(folder) / "shared.db", {addon_id: together.migrations}
        self.files = private_folder(folder / "files")
        fit(path, steps)
        self.database = Database(path)
        try:
            self.database.migrate(steps)
        except BaseException:
            self.database.close()
            raise
        self._lock = threading.Lock()
        self._part: Part | None = None

    def part(self, kind: type[P]) -> P:
        """Return the one object that looks after the shared data. The first person who comes along makes it."""
        found = self.keeper
        assert isinstance(found, kind)  # noqa: S101 - an addon has only one
        return found

    @property
    def keeper(self) -> Part:
        with self._lock:
            if self._part is None:
                self._part = self._begin(self)
            return self._part

    def may_rest(self) -> bool:
        return self._part is None or self._part.may_rest()

    def close(self) -> None:
        with self._lock:
            if self._part is not None:
                self._part.close()
            self.database.close()


class Commons:
    """Opens the shared data of all addons that the owner switched on."""

    def __init__(self, folder: Path, database: Database, store: SecretStore, addons: Sequence[type[Described]],
                 tell: Callable[[str], None], changed: Callable[[float], None] = lambda at: None) -> None:  # fmt: skip
        self._folder = folder
        self._database = database
        self._changed = changed
        self._times: dict[str, float] = {
            row["addon"]: row["at"] for row in database.read("SELECT addon, at FROM common_times")
        }
        self._tell = tell
        self._addons = {addon.id: addon.together for addon in addons if addon.together is not None}
        switch = Setting(SWITCH, "switch", t("For everybody"), default=False)
        self._settings = {
            name: Settings(database, store, f"household/{name}", (switch, *together.settings))
            for name, together in self._addons.items()
        }
        self._open: dict[str, Common] = {}
        self._lock = threading.RLock()
        self._closed = False

    def find(self, addon_id: str) -> Common | None:
        """Return the shared data of an addon, or nothing while it is switched off."""
        with self._lock:
            settings = self._settings.get(addon_id)
            if settings is None or self._closed or not settings.get(SWITCH):
                return None
            if addon_id not in self._open:
                self._open[addon_id] = Common(
                    addon_id, self._addons[addon_id], self._folder / addon_id, settings, lambda: self._tell(addon_id),
                    lambda at: self._wake_at(addon_id, at),
                )  # fmt: skip
            return self._open[addon_id]

    # --- Rest and waking up ---

    def _wake_at(self, addon_id: str, at: float | None) -> None:
        """Look after the shared data at this moment, even if nobody opens it until then."""
        with self._database.lock:
            if self._times.get(addon_id) == at:
                return
            if at is None:
                self._database.write("DELETE FROM common_times WHERE addon = ?", addon_id)
                self._times = {name: time for name, time in self._times.items() if name != addon_id}
                return
            self._database.write("INSERT OR REPLACE INTO common_times VALUES (?, ?)", addon_id, at)
            self._times = {**self._times, addon_id: at}
        self._changed(at)

    def next_time(self) -> float | None:
        return min(self._times.values(), default=None)

    def work(self, now: float) -> None:
        for addon_id, at in self._times.items():
            if at <= now:
                common = self.find(addon_id)
                if common is None:  # The owner switched it off.
                    self._wake_at(addon_id, None)
                    continue
                common.keeper.time_has_come()
                if self._times.get(addon_id) == at:
                    self._wake_at(addon_id, now + RETRY)

    def rest(self, in_use: Callable[[str], bool]) -> int:
        """Close what no addon uses that is awake. Whoever wakes up now has to wait, and opens it again."""
        with self._lock:
            idle = [name for name, common in self._open.items() if not in_use(name) and common.may_rest()]
            for name in idle:
                self._open.pop(name).close()
            return len(idle)

    def public(self) -> list[dict[str, Any]]:
        return [
            {"addon": name, "name": together.name, "description": together.description,
             "settings": [setting.public() for setting in self._settings[name].schema.values() if setting.name != SWITCH],
             "values": self._settings[name].public()}
            for name, together in self._addons.items()
        ]  # fmt: skip

    def change(self, addon_id: str, values: object) -> None:
        """Switch something on or off, or change how it works. What people put in stays while it is off."""
        with self._lock:
            settings = self._settings.get(addon_id)
            if settings is None or not isinstance(values, dict):
                raise Problem("Unknown setting.")
            for name, value in values.items():
                settings.set_from_page(str(name), value)
            if not settings.get(SWITCH) and (old := self._open.pop(addon_id, None)):
                old.close()
        self._tell(addon_id)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            for common in self._open.values():
                common.close()
            self._open.clear()


@dataclass(frozen=True)
class Seat:
    """The place of one person in the household, as far as addons know it."""

    commons: Commons | None
    id: Callable[[], str]
    is_owner: bool
    name_of: Callable[[str], str]


ALONE = Seat(None, lambda: "", is_owner=True, name_of=lambda profile_id: "")
