# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which files somebody has already, so that nothing is loaded twice."""

from __future__ import annotations

import stat
from dataclasses import dataclass
from pathlib import Path

from veil.addons.fetch.store import NewItem


@dataclass
class Known:
    """Tells which files somebody has already. The same link, or the same name with the same size, is the same file."""

    links: set[str]
    folder: Path | None
    names: set[tuple[str, int]]

    def take(self, item: NewItem) -> bool:
        """Whether the file is new. From then on, it is known, too."""
        key = (item.name.casefold(), item.size)
        if item.url in self.links or (item.size >= 0 and key in self.names) or self._there(item):
            return False
        self.links.add(item.url)
        self.names.add(key)
        return True

    def _there(self, item: NewItem) -> bool:
        if self.folder is None:
            return False
        try:
            found = (self.folder / item.name).lstat()
        except (OSError, ValueError):
            return False
        return stat.S_ISREG(found.st_mode) and item.size in {-1, found.st_size}
