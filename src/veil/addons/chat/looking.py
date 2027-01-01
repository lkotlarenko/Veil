# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Looks something up on the web before a model answers. It works with every model, because Veil searches and not the model."""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date

from veil.addons.chat.tools import ASK_FOR_WORDS, FRAME, NOT_NEEDED, NOTHING
from veil.core.errors import Problem
from veil.core.glances import one_line, shorten
from veil.core.job import Job
from veil.core.language.speaking import PERSON, SYSTEM, Answer, Turn, Wish
from veil.core.web.asking import Question
from veil.core.web.links import site_name
from veil.core.web.search import WebSearch

AUTO, ALWAYS = "auto", "always"
MODES = (AUTO, ALWAYS)
MOST, READ = 6, 3  # Results that a model gets, and how many of their pages are opened.
MAX_PART = 1800  # Characters of each page.
MAX_BEFORE = 3000  # Characters of the chat that help to find the search words.
MAX_QUERY = 200
PAGE_TIME = 4.0
SHORT = 160  # A first question that is not longer is searched for as it is.


@dataclass(frozen=True)
class Source:
    title: str
    url: str
    text: str


@dataclass
class Looked:
    words: str
    sources: list[Source] = field(default_factory=list)
    problem: str = ""

    def told(self) -> str:
        """What the model gets to read after the question."""
        if not self.sources:
            return NOTHING.format(words=self.words)
        parts = [f"[{number}] {source.title} ({site_name(source.url)})\n{_framed(source.text)}" for number, source in enumerate(self.sources, 1)]  # fmt: skip
        return "\n\n".join([FRAME.format(words=self.words, today=date.today().isoformat()), *parts])

    def facts(self) -> dict[str, object]:
        return {"searched": self.words, "sources": [{"title": one.title, "url": one.url, "site": site_name(one.url)} for one in self.sources],
                **({"not_searched": self.problem} if self.problem else {})}  # fmt: skip


def _framed(text: str) -> str:
    """A text of a stranger cannot end its own frame."""
    return "<<<\n" + text.replace("<<<", "‹‹‹").replace(">>>", "›››") + "\n>>>"


def look_up(job: Job, web: WebSearch, mode: str, turns: Sequence[Turn], speak: Callable[[Sequence[Turn], Wish], Answer],
            began: Callable[[], None]) -> Looked | None:  # fmt: skip
    """Search for what the newest question needs. Return nothing if it needs no search, or nobody can be asked."""
    if mode not in MODES or not turns or not web.is_ready():
        return None
    words = _words_for(mode, turns, speak)
    if not words:
        return None
    began()
    job.check()
    try:
        answer = web.search(Question(words))
    except Problem as problem:
        return Looked(words, problem=str(problem))
    job.check()
    hits = [one.hit for one in answer.results[:MOST]]
    pages = _read(web, [hit.url for hit in hits[:READ]])
    job.check()
    sources = [Source(hit.title, hit.url, pages.get(hit.url) or hit.text or hit.title) for hit in hits]
    return Looked(words, sources)


def _words_for(mode: str, turns: Sequence[Turn], speak: Callable[[Sequence[Turn], Wish], Answer]) -> str:
    newest = one_line(turns[-1].text)
    if mode == ALWAYS and len(turns) == 1 and len(newest) <= SHORT:
        return newest
    before = "\n\n".join(f"{'Person' if turn.role == PERSON else 'Assistant'}: {shorten(one_line(turn.text), 600)}" for turn in turns[-5:])  # fmt: skip
    rules = ASK_FOR_WORDS.format(today=date.today().isoformat(), none=NOT_NEEDED if mode == AUTO else "")
    said = speak([Turn(SYSTEM, rules), Turn(PERSON, before[-MAX_BEFORE:])], Wish(temperature=0, longest=400, think="off")).text  # fmt: skip
    line = next((one.strip() for one in said.splitlines() if one.strip()), "")
    line = line.strip("\"'“”«»`* ").removeprefix("Search:").strip()
    refused = line.rstrip(".!").casefold() in {"no", "none"}
    if mode == AUTO:
        return "" if refused or not line or len(line) > MAX_QUERY else line
    return newest[:MAX_QUERY] if refused or not line or len(line) > MAX_QUERY else line


def _read(web: WebSearch, addresses: Sequence[str]) -> dict[str, str]:
    """The beginning of some pages, as far as they answer soon enough."""
    found: dict[str, str] = {}
    lock = threading.Lock()

    def read(address: str) -> None:
        try:
            words = web.pages.page(address, PAGE_TIME).article.words
        except Exception:
            return
        with lock:
            if len(words) > 200:
                found[address] = shorten(one_line(words), MAX_PART)

    threads = [threading.Thread(target=read, args=(address,), daemon=True, name="read") for address in addresses]  # fmt: skip
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(PAGE_TIME + 1)
    with lock:
        return dict(found)
