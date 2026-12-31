# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What all adapters have in common."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, ClassVar

from veil.addons.booru.definition import SourceDefinition

# From harmless to explicit. "" is a post without a rating.
RATINGS = ("safe", "sensitive", "questionable", "explicit")
# What the user can choose. Except for everything, posts without a rating are hidden too.
RATING_FILTERS: dict[str, frozenset[str] | None] = {
    "Everything": None,
    "Hide explicit posts": frozenset(RATINGS[:3]),
    "Only safe posts": frozenset(RATINGS[:1]),
}
_RATING_NAMES = {"s": "safe", "g": "safe", "general": "safe", "q": "questionable", "e": "explicit"}


def rating_from(value: object) -> str:
    """Return one of RATINGS, or an empty text for everything unknown."""
    name = str(value or "").strip().lower()
    name = _RATING_NAMES.get(name, name)
    return name if name in RATINGS else ""


@dataclass(slots=True)
class Post:
    """One picture or video, the same for all kinds of sites."""

    post_id: str
    post_url: str
    thumb_url: str
    url: str
    tags: list[str]
    source: str
    url_candidates: list[str]
    mime: str | None = None
    file_size: int | None = None
    width: int | None = None
    height: int | None = None
    rating: str = ""

    def as_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": self.post_id,
            "post_url": self.post_url,
            "thumb_url": self.thumb_url,
            "url": self.url,
            "tags": list(self.tags),
            "source": self.source,
        }
        if len(self.url_candidates) > 1:
            payload["url_candidates"] = list(self.url_candidates)
        for name in ("mime", "rating"):
            if value := getattr(self, name):
                payload[name] = value
        if self.file_size is not None and self.file_size >= 0:
            payload["file_size"] = self.file_size
        for name in ("width", "height"):
            if (value := getattr(self, name)) is not None and value > 0:
                payload[name] = value
        return payload


@dataclass(frozen=True, slots=True)
class Page:
    """One page of results."""

    posts: list[dict[str, Any]] = field(default_factory=list)
    last: int | None = None  # The offset of the last page, as far as the site tells.
    exact: bool = False  # ``last`` is certain and not only a hint.
    empty: bool = False  # The site said that there is nothing.
    step: int | None = None  # How many posts the site puts on a page, if this page shows it.


class Adapter(ABC):
    """One kind of site. An adapter only builds addresses and reads answers."""

    accept: ClassVar[str]
    page_size: ClassVar[int] = 20

    def __init__(self, source: SourceDefinition) -> None:
        self.source = source

    @abstractmethod
    def address(self, tags: list[str], offset: int, credentials: tuple[str, str] | None = None) -> str:
        """Return where the results from ``offset`` on are. ``credentials`` are a user id or login name, and a key."""

    @abstractmethod
    def read(self, body: bytes) -> Page:
        """Return the posts of an answer, or raise a SourceError."""
