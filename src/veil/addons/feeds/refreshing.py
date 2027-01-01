# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Looking for new articles: when somebody asks, and at the times that they chose. In between, nothing happens at all."""

from __future__ import annotations

import time
from collections.abc import Callable, Collection
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import urlsplit

from veil.addons.feeds.about import FRESH
from veil.addons.feeds.asking import Asked, Asker, AskProblem
from veil.addons.feeds.store import Store
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N, many, t
from veil.core.job import UNFINISHED, Job
from veil.core.notifications.notes import Note

EVERY: dict[str, float] = {N("Only when I ask"): 0, N("Every 30 minutes"): 1800, N("Every hour"): 3600, N("Every 3 hours"): 3 * 3600, N("Once a day"): 24 * 3600}  # fmt: skip
ALIKE = (
    300.0  # Feeds whose turn comes within so many seconds go together, so that Veil wakes up once for all.
)
POLITE = 60.0  # Nobody is asked more often than this, whoever presses the button.
AT_ONCE = 4
LONGEST = 24 * 3600.0
NEVER = 32503680000.0  # The year 3000, for a feed that is gone for good.


class Refresher:
    def __init__(self, context: AddonContext, store: Store, asker: Asker, clock: Callable[[], float] = time.time) -> None:  # fmt: skip
        self._context = context
        self._store = store
        self._asker = asker
        self._clock = clock
        self._job = ""

    @property
    def every(self) -> float:
        return EVERY.get(self._context.settings.get("every"), 0)

    # --- When ---

    def plan(self) -> None:
        """Say when Veil has to wake up next. Without a wish, never."""
        every = self.every
        rows = self._context.database.read("SELECT MIN(next) AS next FROM feeds_feeds")
        if not every or rows[0]["next"] is None or rows[0]["next"] >= NEVER:
            self._context.wake_at(None)
        else:
            self._context.wake_at(max(rows[0]["next"], self._clock() + 1))

    def times_changed(self) -> None:
        """Somebody chose other times. They count from the last look at each feed."""
        if self.every:
            self._context.database.write("UPDATE feeds_feeds SET next = checked + ? WHERE failures = 0 AND next < ?", self.every, NEVER)  # fmt: skip
        self.plan()

    def time_has_come(self) -> None:
        if not self.every:
            self._context.wake_at(None)
            return
        now = self._clock()
        due = [row["id"] for row in self._context.database.read("SELECT id FROM feeds_feeds WHERE next <= ?", now + ALIKE)]  # fmt: skip
        if due and not self.running():
            # Until this work is done, the next moment is a fallback in case Veil ends before.
            self._context.wake_at(now + self.every)
            self._start(due, by_itself=True)
        elif not due:
            self.plan()

    def _following(self, failures: int = 0, wait: float = 0, rest: float = 0) -> float:
        every = self.every or 3600.0
        return self._clock() + min(LONGEST, max(every * 2.0 ** min(failures, 6), wait, rest))

    # --- Work ---

    def running(self) -> Job | None:
        job = self._context.job(self._job) if self._job else None
        return job if job is not None and job.state in UNFINISHED else None

    def start(self, feeds: Collection[int] = ()) -> Job:
        """Somebody waits for new articles, of all feeds or of some."""
        job = self.running()
        if job is not None:
            return self._context.hurry(job)
        return self._start(list(feeds), by_itself=False)

    def _start(self, feeds: list[int], *, by_itself: bool) -> Job:
        job = self._context.submit("refresh", {"feeds": feeds, "by_itself": by_itself}, title=t("Looking for new articles"), background=by_itself)  # fmt: skip
        self._job = job.id
        return job

    def run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        wanted = set(params["feeds"])
        now = self._clock()
        rows = [row for row in self._context.database.read("SELECT * FROM feeds_feeds ORDER BY checked")
                if (not wanted or row["id"] in wanted) and not (0 <= now - row["checked"] < POLITE)]  # fmt: skip
        # One website after another is asked at the same time, but never the same one twice at once.
        hosts: dict[str, list[Any]] = {}
        for row in rows:
            hosts.setdefault(urlsplit(row["address"]).hostname or "", []).append(row)
        fresh, failed, done = 0, list[str](), 0

        def ask(group: list[Any]) -> tuple[int, list[str]]:
            found, problems = 0, []
            for row in group:
                job.check()
                try:
                    found += self.refresh(row, job)
                except Problem:
                    job.check()
                    problems.append(row["own_title"] or row["title"])
            return found, problems

        try:
            with ThreadPoolExecutor(AT_ONCE, thread_name_prefix="feeds") as pool:
                for group, (found, problems) in zip(
                    hosts.values(), pool.map(ask, hosts.values()), strict=True
                ):
                    done += len(group)
                    fresh += found
                    failed += problems
                    job.progress(
                        done=done, total=len(rows), current=group[-1]["own_title"] or group[-1]["title"]
                    )
        finally:
            self.plan()
            self._context.tell_pages()
        if params["by_itself"] and fresh:
            self._context.notify(Note(FRESH, t("New articles"), many(fresh, "One new article is there.", "{n} new articles are there."), path="unread", key=FRESH))  # fmt: skip
        if failed and len(failed) == len(rows) > 1:
            raise Problem("No feed could be reached. Check the internet connection.")
        text = (
            many(fresh, "One new article.", "{n} new articles.") if fresh else t("There are no new articles.")
        )
        return {"text": text, "fresh": fresh, "failed": failed[:10]}

    def refresh(self, row: Any, job: Job | None = None) -> int:
        """Look at one feed, and write down how it went."""
        try:
            asked = self._asker.feed(row["address"], row["etag"], row["modified"], job)
        except AskProblem as exc:
            following = NEVER if exc.gone else self._following(row["failures"] + 1, exc.wait)
            self._store.failed(row["id"], str(exc), following)
            raise
        return self.take(row["id"], asked)

    def take(self, number: int, asked: Asked) -> int:
        following = self._following(rest=asked.rest)
        if asked.feed is None:
            self._store.unchanged(number, following)
            return 0
        return self._store.take(number, asked.feed, asked.etag, asked.modified, following)
