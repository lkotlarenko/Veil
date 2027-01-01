# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Addons that know where the files behind the links of some websites are, for whoever loads files."""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass

from veil.security.outbound import OutboundError, page_address

log = logging.getLogger("veil")

MAX_FOUND = 200
MAX_LINK = 4000


@dataclass(frozen=True)
class FoundFile:
    url: str
    name: str = ""


@dataclass(frozen=True)
class LinkSource:
    id: str
    name: str
    sites: tuple[str, ...]
    find: Callable[[str], Sequence[FoundFile]]

    def knows(self, host: str) -> bool:
        return any(host == site or (site.startswith("*.") and host.endswith(site[1:])) for site in self.sites)


class LinkFinders:
    """There is one for each person. What an addon finds is only a hint: whoever loads the file checks every address again."""

    def __init__(self) -> None:
        self._sources: dict[str, LinkSource] = {}

    def take(self, source: LinkSource) -> None:
        self._sources = {**self._sources, source.id: source}

    def arrange(self, addon_ids: Collection[str]) -> None:
        self._sources = {name: self._sources[name] for name in addon_ids if name in self._sources}

    def find(self, url: str) -> list[FoundFile]:
        """The files behind a link. Nothing if no addon knows the website, or if none of them could answer."""
        if not self._sources:
            return []
        try:
            host = page_address(url).host.lower().rstrip(".")
        except OutboundError:
            return []
        for source in self._sources.values():
            if not source.knows(host):
                continue
            try:
                found = [one for one in source.find(url)[:MAX_FOUND] if _is_page(one.url)]
            except Exception as exc:
                log.warning("%s could not look behind a link: %s", source.id, type(exc).__name__)
                continue
            if found:
                return found
        return []


def _is_page(url: str) -> bool:
    try:
        return len(url) <= MAX_LINK and bool(page_address(url))
    except OutboundError:
        return False
