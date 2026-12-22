# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""One browser's current search on one source."""

from __future__ import annotations

import secrets
import threading
import time
from collections.abc import Mapping
from typing import Any

from veil.addons.booru.client import SourceClient
from veil.addons.booru.definition import LISTING_PAGE_SIZE, SourceError
from veil.core.errors import Problem
from veil.core.paging import Feed

PREFETCH_THRESHOLD = 5
WINDOW_PAGES = 2
RETRY_COOLDOWN = 12.0
MAX_SEARCH_PAGES = 10000


class BooruSearch:
    """Loads result pages when the user gets close to the end.

    ``queue`` holds everything that was found, ``feed`` what the user wants to
    see. Only descriptions are stored here, never pictures.
    """

    def __init__(self, clients: Mapping[str, SourceClient]) -> None:
        self._clients = clients
        self.lock = threading.RLock()
        self.tags: list[str] = []
        self.avoid_tags: set[str] = set()
        self.queue: list[dict[str, Any]] = []
        self.feed = Feed()
        self._known: set[str] = set()
        self.last_pid: int | None = None
        self.last_pid_exact = False
        self.pending_pids: list[int] = []
        self.retry_pids: list[int] = []
        self.visited_pids: set[int] = set()
        self._forward_frontier = 0
        self.generation = 0
        self.loading = False
        self.error: str | None = None
        self.exhausted = False
        self.random_mode = False
        self.remote_source = ""
        self._worker_running = False
        self._retry_at = 0.0
        self._center_pid = 0

    def _client(self) -> SourceClient:
        client = self._clients.get(self.remote_source)
        if client is None:
            raise SourceError("The source was removed.")
        return client

    def _uses_api(self) -> bool:
        client = self._clients.get(self.remote_source)
        return client is not None and client.definition.api_supported

    def _remote_busy(self) -> bool:
        client = self._clients.get(self.remote_source)
        return client is not None and client.is_busy()

    def _remote_page_size(self) -> int:
        client = self._clients.get(self.remote_source)
        return client.page_size if client is not None else LISTING_PAGE_SIZE

    def _estimated_total(self) -> int | None:
        if self.last_pid is None and not self.visited_pids:
            return None
        return max(0, self.last_pid or 0, *self.visited_pids) + self._remote_page_size()

    def _is_wanted(self, item: dict[str, Any]) -> bool:
        return not self.avoid_tags.intersection(item.get("tags", []))

    def _show(self, items: list[dict[str, Any]]) -> None:
        """Replace the results. Pages that read the old feed start again."""
        self.queue = items
        self._known = {str(item.get("id")) for item in items}
        self.feed = Feed(item for item in items if self._is_wanted(item))

    def status(self) -> dict[str, Any]:
        with self.lock:
            return {
                "source": self.remote_source,
                "tags": list(self.tags),
                "avoid_tags": sorted(self.avoid_tags),
                "count": len(self.feed.items),
                "loading": self.loading,
                "error": self.error,
                "generation": self.generation,
                "exhausted": self.exhausted,
                "estimated_total": self._estimated_total(),
                "random_mode": self.random_mode,
                "external_busy": self._remote_busy(),
            }

    def reset(self, source_id: str | None = None) -> int:
        with self.lock:
            self.generation += 1
            self.tags = []
            self.avoid_tags = set()
            self._show([])
            self.last_pid = None
            self.last_pid_exact = False
            self.pending_pids = []
            self.retry_pids = []
            self.visited_pids = set()
            self._forward_frontier = 0
            self.loading = False
            self.error = None
            self.exhausted = False
            self.random_mode = False
            if source_id is not None:
                self.remote_source = str(source_id).strip().lower()
            self._worker_running = False
            self._retry_at = 0.0
            self._center_pid = 0
            return self.generation

    def _install_page(
        self,
        generation: int,
        pid: int,
        items: list[dict[str, Any]],
        last_pid: int | None,
        last_pid_exact: bool = False,
    ) -> bool:
        with self.lock:
            # A network request can outlive reset()/a newer search generation.
            # Never allow an old response to mutate the new session.
            if generation != self.generation:
                return False
            if last_pid is not None:
                self.last_pid = max(0, int(last_pid))
                self.last_pid_exact = self.last_pid_exact or bool(last_pid_exact)
            for item in items:
                key = str(item.get("id") or "")
                url = str(item.get("url") or "")
                if not key or not url or key in self._known:
                    continue
                tagged = dict(item)
                tagged["page_pid"] = pid
                self.queue.append(tagged)
                self._known.add(key)
                if self._is_wanted(tagged):
                    self.feed.items.append(tagged)
            self.visited_pids.add(pid)
            self.pending_pids = [p for p in self.pending_pids if p not in self.visited_pids]
            # HTML "last page" links are only hints: themes can expose a stale or
            # incomplete navigation window. DAPI sources, however, provide an
            # authoritative count, so their exact final PID is a safe hard stop.
            if self.last_pid_exact and self.last_pid is not None and self._uses_api():
                self.exhausted = not self.pending_pids and any(p >= self.last_pid for p in self.visited_pids)
            else:
                self.exhausted = False
            return True

    def _schedule_forward_pages(self, count: int = WINDOW_PAGES) -> None:
        """Queue a small, explicit forward lookahead without performing network I/O."""
        step = self._remote_page_size()
        with self.lock:
            if self.exhausted:
                return
            existing = set(self.pending_pids) | set(self.retry_pids) | set(self.visited_pids)
            frontier = max(self._forward_frontier, self._center_pid, max(existing, default=self._center_pid))
            target = max(1, min(int(count), WINDOW_PAGES))
            additions: list[int] = []
            while len(additions) < target:
                candidate = frontier + step
                frontier = candidate
                if candidate in existing:
                    continue
                # HTML last_pid is a soft estimate, never a hard scheduling boundary.
                # Continue in exact page-size increments until the source returns an
                # actual terminal response. DAPI sources stop naturally at their exact
                # count because their last_pid is authoritative.
                additions.append(candidate)
                existing.add(candidate)
            self.pending_pids.extend(additions)
            self._forward_frontier = max(self._forward_frontier, frontier)

    def _fetch(self, generation: int, pid: int) -> bool:
        with self.lock:
            if generation != self.generation:
                return False
            tags = list(self.tags)
            step = max(1, self._remote_page_size())
        try:
            items, last_pid, empty, last_pid_exact = self._client().fetch_listing(tags, pid)
        except SourceError as exc:
            with self.lock:
                if generation == self.generation:
                    self._retry_at = max(self._retry_at, time.monotonic() + RETRY_COOLDOWN)
                    self.pending_pids = [p for p in self.pending_pids if p != pid]
                    if pid not in self.retry_pids:
                        self.retry_pids.append(pid)
                    if not self.queue:
                        self.error = str(exc)
            return False
        if not self._install_page(generation, pid, items, last_pid, last_pid_exact):
            return False
        with self.lock:
            if generation != self.generation:
                return False
            if empty and not self.last_pid_exact and pid > 0:
                self.last_pid = max(0, pid - step)
                self.last_pid_exact = True
                self.exhausted = True
                self.pending_pids.clear()
                self.retry_pids.clear()
                self.error = None
        return True

    def _start_worker(self, generation: int) -> None:
        """Drain only the pages explicitly requested by the current client edge."""
        with self.lock:
            if generation != self.generation or self._worker_running:
                return
            if not self.pending_pids and not self.retry_pids:
                return
            self._worker_running = True
            self.loading = True
        threading.Thread(
            target=self._fill_worker, args=(generation,), daemon=True, name=f"fill-{generation}"
        ).start()

    def _fill_worker(self, generation: int) -> None:
        """Fetch only the bounded work batch already queued for this generation."""
        try:
            while True:
                with self.lock:
                    if generation != self.generation:
                        return
                    if len(self.visited_pids) > MAX_SEARCH_PAGES:
                        self.error = "This search has too many results. Add another tag."
                        break
                    pid = None
                    if self.pending_pids:
                        pid = self.pending_pids.pop(0)
                    elif self.retry_pids and time.monotonic() >= self._retry_at:
                        pid = self.retry_pids.pop(0)
                if pid is None:
                    break
                self._fetch(generation, pid)
                time.sleep(0)
        finally:
            with self.lock:
                if generation == self.generation:
                    self.loading = False
                    self._worker_running = False
                    self.pending_pids = [p for p in self.pending_pids if p not in self.visited_pids]
                    self.retry_pids = [p for p in self.retry_pids if p not in self.visited_pids]
                    # Exhaustion is set only by _fetch() after an actual terminal
                    # response. Merely draining the current demand batch is not EOF.

    def _request_more_pages(self, generation: int, count: int = WINDOW_PAGES) -> None:
        """Schedule and start one bounded forward-prefetch batch."""
        with self.lock:
            if generation != self.generation or self.exhausted or self._worker_running:
                return
            if time.monotonic() < self._retry_at:
                return
        self._schedule_forward_pages(count)
        self._start_worker(generation)

    def start_search(self, source_id: str, tags: list[str], avoid: list[str], random_mode: bool) -> None:
        source_id = str(source_id or "").strip().lower()
        if source_id not in self._clients:
            raise Problem("This source does not exist. Choose another one.")
        generation = self.reset(source_id)
        with self.lock:
            self.tags = list(tags)
            self.avoid_tags = set(avoid)
            self.random_mode = bool(random_mode)
            self.loading = True

        # Page 0 is authoritative for the paginator range. It is also the first
        # real result page in normal mode, so ordinary searches cost one request.
        if not self._fetch(generation, 0):
            with self.lock:
                self.loading = False
            return

        if self.random_mode:
            with self.lock:
                page_size = max(1, self._remote_page_size())
                if self.last_pid_exact and self.last_pid is not None:
                    max_page = max(0, int(self.last_pid) // page_size)
                    center = secrets.SystemRandom().randint(0, max_page) * page_size if max_page else 0
                else:
                    center = secrets.SystemRandom().randint(0, WINDOW_PAGES * 4) * page_size
                self._center_pid = 0
            if center != 0:
                random_ok = self._fetch(generation, center)
                with self.lock:
                    random_items = [x for x in self.queue if int(x.get("page_pid", -1)) == center]
                    fallback_items = [x for x in self.queue if int(x.get("page_pid", -1)) == 0]
                    if random_ok and random_items:
                        self._show(random_items)
                        self._center_pid = center
                        self.error = None
                    else:
                        self._show(fallback_items)
                        self._center_pid = 0
                        self.error = None if fallback_items else self.error
        else:
            with self.lock:
                self._center_pid = 0

        with self.lock:
            self._forward_frontier = max(self._forward_frontier, self._center_pid)
            self.loading = False
            self.error = None if self.queue else self.error
            self.exhausted = bool(
                self.last_pid_exact and self.last_pid is not None and self.last_pid in self.visited_pids
            )

    def update_avoid(self, tags: list[str]) -> None:
        with self.lock:
            if set(tags) != self.avoid_tags:
                self.avoid_tags = set(tags)
                self._show(self.queue)

    def maybe_fill(self, position: int) -> None:
        """Load more if the user is close to the last result."""
        with self.lock:
            if not self.remote_source or self.exhausted or self._worker_running:
                return
            remaining = len(self.feed.items) - 1 - position
            if time.monotonic() < self._retry_at or (self.feed.items and remaining > PREFETCH_THRESHOLD):
                return
            generation = self.generation
        self._request_more_pages(generation, WINDOW_PAGES)
