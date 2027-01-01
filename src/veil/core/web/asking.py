# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Questions to search engines, and what they answer. Each engine has one of a few forms, and none of them is built in."""

from __future__ import annotations

import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from veil.core.errors import Problem
from veil.core.glances import one_line, shorten
from veil.core.i18n import N
from veil.core.web.links import clean_link, is_website, web_address

WEB, PICTURES, VIDEOS, NEWS, TECH, SCIENCE = "web", "pictures", "videos", "news", "tech", "science"
KINDS = (WEB, PICTURES, VIDEOS, NEWS, TECH, SCIENCE)
TIMES = ("day", "week", "month", "year")
OFF, MODERATE, STRICT = "off", "moderate", "strict"
SAFE = (OFF, MODERATE, STRICT)
MAX_WORDS, MAX_RESULTS = 400, 50
MAX_TITLE, MAX_TEXT = 300, 400
CHALLENGE = N("This search engine wants to see a person. Veil leaves it alone for a while.")
PAUSE = N("This search engine asks for a break. Veil leaves it alone for a while.")
NOTHING = N("Veil found no results in the answer of this search engine.")


class EngineProblem(Problem):
    """An engine gave no results. ``rest`` is for how many seconds nobody should ask it again."""

    status = 502

    def __init__(self, text: str, rest: float = 0) -> None:
        super().__init__(text)
        self.rest = rest


@dataclass(frozen=True)
class Question:
    words: str
    kind: str = WEB
    page: int = 1
    since: str = ""  # One of ``TIMES``, or any time.
    language: str = ""  # Such as "pt-BR", or nothing for the whole world.
    safe: str = MODERATE

    @classmethod
    def checked(cls, given: Mapping[str, Any]) -> Question:
        words, page = given.get("words"), given.get("page", 1)
        if not isinstance(words, str) or not (words := " ".join(words.split())):
            raise Problem("Enter something to search for.")
        if len(words) > MAX_WORDS:
            raise Problem("Use fewer words.")
        kind, since, language, safe = (str(given.get(name) or usual) for name, usual in (("kind", WEB), ("since", ""), ("language", ""), ("safe", MODERATE)))  # fmt: skip
        if kind not in KINDS or safe not in SAFE or since not in {"", *TIMES} or type(page) is not int or not 1 <= page <= 20:  # fmt: skip
            raise Problem("Veil does not know this kind of search.")
        if not language.replace("-", "").isalpha():
            language = ""
        return cls(words, kind, page, since, language[:10], safe)


@dataclass(frozen=True)
class Hit:
    """One result of one engine. All texts are plain, and all addresses begin with https://."""

    url: str
    title: str
    text: str = ""
    preview: str = ""  # The address of a small picture.
    picture: str = ""  # The address of the whole picture.
    width: int = 0
    height: int = 0
    moment: float = 0  # When it was published, as far as the engine says so.
    length: str = ""  # Of a video, such as 4:31.


class Engine(Protocol):
    """Somebody who can be asked. ``ask`` ends after ``patience`` seconds at the latest."""

    def ask(self, question: Question, patience: float) -> list[Hit]: ...


@dataclass(frozen=True)
class Known:
    """What Veil remembers about an engine. ``service`` is the id of a service, for those that need a key or run at home."""

    id: str
    name: str
    form: str
    kinds: tuple[str, ...]
    address: str = ""
    short: str = ""
    weight: float = 1.0
    on: bool = True
    service: str = ""
    where: str = "cloud"

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id, "name": self.name, "form": self.form, "kinds": list(self.kinds), "address": self.address, "short": self.short,
            "weight": self.weight, "on": self.on, "service": bool(self.service), "where": self.where,
        }  # fmt: skip


@dataclass
class Hits:
    """Collects results, and leaves out what cannot be one."""

    found: list[Hit] = field(default_factory=list)

    def add(self, url: object, title: object, text: object = "", **more: Any) -> None:
        address = clean_link(web_address(url))
        name = one_line(title)[:MAX_TITLE] if isinstance(title, str) else ""
        if not address or not is_website(address) or not name or len(self.found) >= MAX_RESULTS:
            return
        for part in ("preview", "picture"):
            more[part] = web_address(more.get(part))
        for part in ("width", "height"):
            size = more.get(part)
            more[part] = size if type(size) is int and 0 < size < 100_000 else 0
        more["length"] = str(more.get("length") or "")[:12]
        if more.get("moment", 0) > time.time() + 86_400:
            more["moment"] = 0
        self.found.append(Hit(address, name, shorten(one_line(text), MAX_TEXT) if isinstance(text, str) else "", **more))  # fmt: skip


def moment_of(value: object) -> float:
    """Read a date like 2026-03-31T10:00:00Z. 0 means that there is none."""
    if not isinstance(value, str) or len(value) > 40:
        return 0
    try:
        return max(0.0, datetime.fromisoformat(value).timestamp())
    except (ValueError, OverflowError, OSError):
        return 0
