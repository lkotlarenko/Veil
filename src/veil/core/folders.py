# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Where Veil keeps its files on each system."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from veil.security.files import private_folder


@dataclass(frozen=True)
class Folders:
    """All folders are private to the user.

    ``data`` must be kept: database, certificates and backups. ``cache`` can be
    deleted at any time. ``before`` is where 0.10.0 kept the password.
    """

    data: Path
    cache: Path
    logs: Path
    before: Path

    @property
    def files(self) -> Path:
        """Files that addons keep, which can be large.

        Only an installer replaces the launcher. The one of 0.16.0 copies the whole data folder
        before an update, except for a few folders such as this one, and also deletes these if
        the user removes Veil with all data. So the files must stay inside one of them.
        """
        return self.data / "backups" / "files"

    @property
    def addons(self) -> Path:
        """Addons by other people. They lie here for the same reason as ``files``."""
        return self.data / "backups" / "addons"

    @property
    def models(self) -> Path:
        """Language models that the owner found elsewhere. They are large, and never part of a backup."""
        return self.data / "backups" / "models"

    @property
    def household(self) -> Path:
        """What belongs to the computer or to other people than the owner. It lies here for the same reason as ``files``.

        The database of the owner stays where it always was, so that older versions still find it after an update that did
        not work.
        """
        return self.data / "backups" / "household"

    def of_member(self, profile_id: str) -> Folders:
        """The folders of one member. Nobody else's files are in them."""
        data, cache = self.household / "profiles" / profile_id, self.cache / "profiles" / profile_id
        return Folders(data, cache, self.logs, data)

    @classmethod
    def for_user(cls, override: str = "") -> Folders:
        """Return the usual folders of this system. ``override`` or VEIL_DATA_DIR replaces them all."""
        override = override or os.environ.get("VEIL_DATA_DIR", "")
        if override:
            base = Path(override).expanduser().resolve()
            return cls(base, base / "cache", base / "logs", base)
        home = Path.home()
        if sys.platform == "win32":
            base = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local") / "Veil"
            return cls(base / "data", base / "cache", base / "logs", base)
        if sys.platform == "darwin":
            library = home / "Library"
            data = library / "Application Support" / "Veil"
            return cls(data, library / "Caches" / "Veil", library / "Logs" / "Veil", data)

        def xdg(variable: str, default: str) -> Path:
            value = Path(os.environ.get(variable, ""))
            return (value if value.is_absolute() else home / default) / "veil"

        return cls(
            xdg("XDG_DATA_HOME", ".local/share"),
            xdg("XDG_CACHE_HOME", ".cache"),
            xdg("XDG_STATE_HOME", ".local/state"),
            xdg("XDG_CONFIG_HOME", ".config"),
        )

    def create(self) -> Folders:
        for folder in (self.data, self.cache, self.logs):
            private_folder(folder)
        return self
