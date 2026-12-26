# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What somebody wants to see in the gallery, and the order of it."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePath

from veil.core.media_types import SUBTITLES, local_type

SHOWN = ("image", "video")  # Without sound, unless somebody asks for it.


SORTS = {
    "newest": "m.modified DESC, m.id DESC",
    "oldest": "m.modified, m.id",
    "name": "m.sort_name, m.id",
    "largest": "m.size DESC, m.id DESC",
    "sharpest": "m.width * m.height DESC, m.id DESC",
    "best": "IFNULL(r.stars, 0) DESC, m.modified DESC, m.id DESC",
    "random": "m.id",
}
SHAPES = {
    "wide": "m.width > m.height * 1.05",
    "tall": "m.height > m.width * 1.05",
    "square": "m.width > 0 AND m.width BETWEEN m.height * 0.95 AND m.height * 1.05",
}


@dataclass(frozen=True)
class Choice:
    """Which files to show. Everything that is left out does not matter."""

    search: str = ""
    kinds: Sequence[str] = SHOWN
    sort: str = "newest"
    folder: int | None = None  # One of the chosen folders, or WEB.
    inside: str = ""  # A place in this folder. Only for a chosen folder.
    deep: bool = True  # Also what is in the folders inside of it.
    album: int = 0
    tags: Sequence[str] = ()
    stars: int = 0
    saved: bool = False
    since: float = 0
    until: float = 0
    shape: str = ""
    edge: int = 0  # The longer side has at least so many points.
    web: bool = True  # Also what is only a link.

    @property
    def needs_sizes(self) -> bool:
        return self.shape in SHAPES or self.edge > 0 or self.sort == "sharpest"

    @property
    def is_search(self) -> bool:
        """Whether somebody looks for certain files. Then the folders inside belong to it as well."""
        return bool(
            self.search.strip() or self.tags or self.stars or self.saved or self.album or self.since or self.until
            or self.edge or self.shape in SHAPES
        )  # fmt: skip


def type_here(name: str) -> str | None:
    """Return the type of a file that the Gallery knows. Subtitles are never shown, only offered to videos."""
    ending = PurePath(name).suffix.lower()
    return f"subtitle/{ending[1:]}" if ending in SUBTITLES else local_type(name)
