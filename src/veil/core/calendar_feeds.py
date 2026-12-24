# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dates that one part of Veil has and a calendar shows, without either knowing the other.

A part of Veil lists its ``Feed``s and answers which dates they have between two days. Whoever shows them can only read. Every date
leads back to the place where it can be changed. Nothing is kept or asked in advance: the dates are worked out when somebody looks.

All times are those of the clock on the wall where this computer is.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from veil.core.errors import Problem
from veil.core.glances import shorten

log = logging.getLogger("veil")

MAX_ITEMS = 2000  # Of one feed at once.
MAX_DAYS = 400
MAX_TITLE, MAX_TEXT, MAX_PATH = 120, 200, 200
_ID = re.compile(r"[a-z][a-z0-9-]{0,30}")
_ICON = re.compile(r"[a-z0-9-]{1,40}")
_TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d")
_PLACE = re.compile(r"([\w-][\w.~-]*(/[\w-][\w.~-]*)*)?", re.ASCII)


class FeedError(TypeError):
    """A part of Veil describes its dates in a wrong way. This is a programming mistake."""


@dataclass(frozen=True)
class Feed:
    """Dates that belong together, such as when something is due. People choose in the calendar whether they see them."""

    id: str
    label: str
    help: str = ""


@dataclass(frozen=True)
class DatedItem:
    """Something on one day. Without ``time``, it belongs to the whole day. ``path`` opens it in the addon it comes from."""

    title: str
    day: date
    time: str = ""  # Such as 08:30.
    until: str = ""  # On the same day.
    text: str = ""
    path: str = ""
    icon: str = ""
    done: bool = False


@dataclass(frozen=True)
class FeedSource:
    """A part of Veil that has dates. ``items`` gets the id of a feed, the first and the last day."""

    id: str
    name: str
    icon: str
    feeds: tuple[Feed, ...]
    items: Callable[[str, date, date], Sequence[DatedItem]]
    page: bool = True  # Whether paths are inside of the page of an addon.
    kind: Literal["veil", "addon"] = "addon"

    def href(self, path: str) -> str:
        return f"{self.id}/{path}".rstrip("/") if self.page else path


def check_feeds(feeds: Sequence[Feed]) -> None:
    if len({feed.id for feed in feeds}) != len(feeds):
        raise FeedError("Two feeds have the same id.")
    for feed in feeds:
        if not _ID.fullmatch(feed.id) or not feed.label:
            raise FeedError(f"The feed {feed.id!r} is not declared correctly.")


def _public(item: DatedItem, source: FeedSource) -> dict[str, Any] | None:
    title = shorten(item.title, MAX_TITLE)
    if not title or len(item.path) > MAX_PATH or not _PLACE.fullmatch(item.path):
        return None
    time = item.time if _TIME.fullmatch(item.time) else ""
    until = item.until if time and _TIME.fullmatch(item.until) and item.until > time else ""
    return {
        "title": title, "day": item.day.isoformat(), "time": time, "until": until, "text": shorten(item.text, MAX_TEXT),
        "href": source.href(item.path), "icon": item.icon if _ICON.fullmatch(item.icon) else source.icon, "done": item.done,
    }  # fmt: skip


class CalendarFeeds:
    """Knows who has dates. Addons that are switched off have none."""

    def __init__(self) -> None:
        self._sources: dict[str, FeedSource] = {}

    def take(self, source: FeedSource) -> None:
        check_feeds(source.feeds)
        self._sources = {**self._sources, source.id: source}

    def arrange(self, addon_ids: Collection[str]) -> None:
        """Keep only these addons, in this order. What Veil itself knows stays, and comes last."""
        own = {name: source for name, source in self._sources.items() if source.kind == "veil"}
        self._sources = {name: self._sources[name] for name in addon_ids if name in self._sources} | own

    def offered(self) -> list[dict[str, Any]]:
        """Everything that a calendar could show."""
        return [
            {"source": source.id, "feed": feed.id, "name": source.name, "icon": source.icon, "label": feed.label, "help": feed.help}
            for source in self._sources.values() for feed in source.feeds
        ]  # fmt: skip

    def read(self, source_id: str, feed_id: str, first: date, last: date) -> dict[str, Any]:
        """The dates of one feed, in order. ``failed`` tells that a part of Veil could not answer, which stops nobody else."""
        if not 0 <= (last - first).days < MAX_DAYS:
            raise Problem("Choose a shorter time.")
        source = self._sources.get(source_id)
        if source is None or feed_id not in {feed.id for feed in source.feeds}:
            return {"items": [], "more": False, "failed": False}
        try:
            found = [item for item in source.items(feed_id, first, last) if first <= item.day <= last]
        except Exception as exc:
            # The text of the error could contain something private.
            log.warning("%s could not tell its dates: %s", source_id, type(exc).__name__)
            return {"items": [], "more": False, "failed": True}
        found.sort(key=lambda item: (item.day, item.time, item.title))
        shown = [public for item in found[:MAX_ITEMS] if (public := _public(item, source))]
        return {"items": shown, "more": len(found) > MAX_ITEMS, "failed": False}
