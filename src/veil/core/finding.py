# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The search over everything. Each addon looks through its own things, and nobody else learns how."""

from __future__ import annotations

import logging
import re
import time
import unicodedata
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from veil.core.errors import Problem
from veil.core.glances import MAX_TEXT, one_line, shorten
from veil.core.i18n import t

log = logging.getLogger("veil")

MAX_QUERY, MAX_WORDS, MAX_WORD = 100, 8, 60
MAX_TITLE, MAX_PATH = 120, 1000
PER_ADDON = 6
PATIENCE = 2.0  # Seconds. After that, the addons that were not asked yet are left out.
_ICON = re.compile(r"[a-z0-9-]{1,40}")
_PLACE = re.compile(r"[\w~-][\w~.%-]*(/[\w~%-][\w~.%-]*)*", re.ASCII)


@dataclass(frozen=True)
class Shortcut:
    """A place in an addon that is always there, such as one of its tools. ``words`` are other names for it."""

    title: str
    path: str
    text: str = ""
    words: str = ""
    icon: str = ""


@dataclass(frozen=True)
class Found:
    """Something of an addon that fits a search. ``path`` is its place in the addon, which opens exactly this."""

    title: str
    path: str
    text: str = ""
    icon: str = ""


@dataclass(frozen=True)
class Query:
    """What somebody looks for. ``words`` have no capitals, and all of them have to be there."""

    text: str
    words: tuple[str, ...]
    limit: int = PER_ADDON

    @classmethod
    def of(cls, text: str) -> Query:
        text = one_line(text)
        words = text.casefold().split()[:MAX_WORDS]
        return cls(text, tuple(word[:MAX_WORD] for word in words))

    def fits(self, *texts: str) -> bool:
        """Whether all words are somewhere in these texts. Accents do not matter."""
        where = plain("\n".join(texts))
        return all(plain(word) in where for word in self.words)


class Finder(Protocol):
    """What the search needs to know about an addon."""

    @property
    def name(self) -> str: ...

    @property
    def icon(self) -> str: ...

    def find_items(self, query: Query) -> Sequence[Found]: ...


def plain(text: str) -> str:
    """Text without capitals and accents. The marks of Japanese syllables stay, because they make another letter."""
    split = unicodedata.normalize("NFKD", text.casefold())
    kept = (sign for sign in split if not unicodedata.combining(sign) or sign in "\u3099\u309a")
    return unicodedata.normalize("NFC", "".join(kept))


def best_first(found: Iterable[Found], query: Query) -> list[Found]:
    """Put names that begin with the first word in front, and then those that contain all words."""

    def rank(item: Found) -> int:
        title = plain(item.title)
        if query.words and title.startswith(plain(query.words[0])):
            return 0
        return 1 if query.fits(item.title) else 2

    return sorted(found, key=rank)


def _public(item: Found, usual: str) -> dict[str, str] | None:
    title = shorten(item.title, MAX_TITLE)
    if not title or len(item.path) > MAX_PATH or not _PLACE.fullmatch(item.path):
        return None
    icon = item.icon if _ICON.fullmatch(item.icon) else usual
    return {"title": title, "text": shorten(item.text, MAX_TEXT), "icon": icon, "path": item.path}


def find_everywhere(
    addons: Mapping[str, Finder], text: str, *, clock: Callable[[], float] = time.monotonic
) -> dict[str, Any]:
    """Ask every addon that is switched on. One that fails or takes too long never stops the others."""
    if len(text) > MAX_QUERY:
        raise Problem(t("Use up to {most} letters.", most=MAX_QUERY))
    query = Query.of(text)
    groups: list[dict[str, Any]] = []
    if not query.words:
        return {"groups": groups, "complete": True}
    end = clock() + PATIENCE
    complete = True
    for addon_id, addon in addons.items():
        if clock() > end:
            complete = False
            break
        try:
            found = list(addon.find_items(query))[: query.limit]
        except Exception as exc:
            # The text of the error could contain what somebody looked for.
            log.warning("%s could not search: %s", addon_id, type(exc).__name__)
            complete = False
            continue
        items = [item for entry in found if (item := _public(entry, addon.icon))]
        if items:
            groups.append({"addon": addon_id, "name": addon.name, "icon": addon.icon, "items": items})
    return {"groups": groups, "complete": complete}
