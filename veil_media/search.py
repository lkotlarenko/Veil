# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The state of one browser's current search."""

from __future__ import annotations

import secrets
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Any

from veil_media import __version__
from veil_media.local_media import iter_media
from veil_media.source import LISTING_PAGE_SIZE, SourceClient, SourceError

PREFETCH_THRESHOLD = 5
WINDOW_PAGES = 2
RETRY_COOLDOWN = 12.0
MAX_SEARCH_PAGES = 10000
LOCAL_BATCH_SIZE = 128


class SearchState:
    """One in-memory search session.

    Pages are indexed around the current page in a stable order. The server
    stores metadata only; image bytes stay in the browser.
    """

    def __init__(self, clients: Mapping[str, SourceClient], local_root: Callable[[], Path | None]) -> None:
        self._clients = clients
        self._find_local_root = local_root
        self.lock = threading.RLock()
        self.tags: list[str] = []
        self.avoid_tags: set[str] = set()
        self.queue: list[dict[str, Any]] = []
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
        self.local_mode = False
        self.remote_source = ""
        self.local_index: dict[str, str] = {}
        self.local_tokens_by_relative: dict[str, str] = {}
        self.local_catalog: list[dict[str, Any]] = []
        self.local_query = ""
        self.local_total: int | None = None
        self.local_has_more = False
        self.local_root: Path | None = None
        self.local_scanner: Iterator[dict[str, Any]] | None = None
        self._local_worker_running = False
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
        if self.local_mode:
            return self.local_total if self.local_total is not None else len(self._visible())
        if self.last_pid is None and not self.visited_pids:
            return None
        return max(0, self.last_pid or 0, *self.visited_pids) + self._remote_page_size()

    def _visible(self) -> list[dict[str, Any]]:
        avoid = self.avoid_tags
        query = self.local_query.casefold().strip() if self.local_mode else ""
        result = []
        for x in self.queue:
            if avoid.intersection(x.get("tags", [])):
                continue
            if query:
                relative = (
                    str(x.get("relative", x.get("name", ""))).replace("\\", "/").casefold().lstrip("./")
                )
                normalized_query = query.replace("\\", "/").casefold().lstrip("./")
                if normalized_query.endswith("/"):
                    if not relative.startswith(normalized_query):
                        continue
                elif normalized_query not in relative:
                    continue
            result.append(x)
        return result

    def snapshot(self, position: int = -1) -> dict[str, Any]:
        with self.lock:
            visible = self._visible()
            pos = max(-1, min(int(position), len(visible) - 1)) if visible else -1
            items = [dict(x) for x in visible]
            return {
                "version": __version__,
                "source": "local" if self.local_mode else self.remote_source,
                "tags": list(self.tags),
                "avoid_tags": sorted(self.avoid_tags),
                "items": items,
                "position": pos,
                "current": items[pos] if 0 <= pos < len(items) else None,
                "loading": self.loading,
                "indexing": bool(self.loading),
                "error": self.error,
                "generation": self.generation,
                "exhausted": self.exhausted,
                "local_has_more": bool(self.local_mode and self.local_has_more),
                "loaded_candidates": len(self._visible()),
                "estimated_total": self._estimated_total(),
                "pending_pages": len(self.pending_pids),
                "visited_pages": len(self.visited_pids),
                "center_pid": self._center_pid,
                "random_mode": self.random_mode,
                "external_busy": not self.local_mode and self._remote_busy(),
            }

    def reset(self, source_id: str | None = None) -> int:
        with self.lock:
            self.generation += 1
            self.tags = []
            self.avoid_tags = set()
            self.queue = []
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
            self.local_mode = False
            if source_id is not None:
                self.remote_source = str(source_id).strip().lower()
            self.local_index = {}
            self.local_tokens_by_relative = {}
            self.local_catalog = []
            self.local_query = ""
            self.local_total = None
            self.local_has_more = False
            self.local_root = None
            self.local_scanner = None
            self._local_worker_running = False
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
            known = {str(x.get("id")) for x in self.queue}
            for item in items:
                key = str(item.get("id") or "")
                url = str(item.get("url") or "")
                if not key or not url or key in known:
                    continue
                tagged = dict(item)
                tagged["page_pid"] = pid
                self.queue.append(tagged)
                known.add(key)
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
            if self.local_mode or self.exhausted:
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
                        self.error = f"Source request failed: {exc}"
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
            if generation != self.generation or self.local_mode or self._worker_running:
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
                        self.error = "Source advertised an unexpectedly large pagination range."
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
            if generation != self.generation or self.local_mode or self.exhausted or self._worker_running:
                return
            if time.monotonic() < self._retry_at:
                return
        self._schedule_forward_pages(count)
        self._start_worker(generation)

    def start_search(
        self, source_id: str, tags: list[str], avoid: list[str], random_mode: bool
    ) -> dict[str, Any]:
        source_id = str(source_id or "").strip().lower()
        if source_id not in self._clients:
            raise ValueError("Unknown source.")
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
            return self.snapshot()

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
                        self.queue = random_items
                        self._center_pid = center
                        self.error = None
                    else:
                        self.queue = fallback_items
                        self._center_pid = 0
                        self.error = None if fallback_items else self.error
        else:
            with self.lock:
                self._center_pid = 0
        self.local_session = ""
        self.local_session_expires = 0.0
        self._password_failures = (0, 0.0)

        with self.lock:
            self._forward_frontier = max(self._forward_frontier, self._center_pid)
            self.loading = False
            self.error = None if self.queue else self.error
            self.exhausted = bool(
                self.last_pid_exact and self.last_pid is not None and self.last_pid in self.visited_pids
            )
        return self.snapshot()

    def _append_local_batch(self, generation: int, batch_size: int = 120) -> bool:
        with self.lock:
            if generation != self.generation or not self.local_mode or self.local_scanner is None:
                return False
            scanner = self.local_scanner
        done = False
        cleaned: list[dict[str, Any]] = []
        try:
            for _ in range(batch_size):
                try:
                    item = next(scanner)
                except StopIteration:
                    done = True
                    break
                rel = item.get("relative")
                if not isinstance(rel, str) or not rel:
                    continue
                token = self.local_token(rel)
                out = dict(item)
                out["_local_token"] = token
                cleaned.append(out)
        except Exception:
            with self.lock:
                if generation == self.generation:
                    self.error = "The local folder could not be read."
                    self.local_scanner = None
                    self.exhausted = True
                    self.loading = False
            return False
        with self.lock:
            if generation != self.generation:
                return False
            self.local_catalog.extend(cleaned)
            # Queue and catalog are both generation-scoped Local metadata. Extend the
            # existing queue instead of copying the entire catalog for every batch.
            self.queue.extend(cleaned)
            if done:
                self.local_scanner = None
                self.local_has_more = False
                self.local_total = len(self._visible())
            else:
                self.local_has_more = True
                self.local_total = None
            self.exhausted = done
            self.loading = bool(self._local_worker_running)
            return bool(cleaned) or done

    def _start_local_worker(self, generation: int) -> None:
        with self.lock:
            if (
                generation != self.generation
                or not self.local_mode
                or self.local_scanner is None
                or self._local_worker_running
            ):
                return
            self._local_worker_running = True
            self.loading = True
        threading.Thread(
            target=self._local_fill_worker, args=(generation,), daemon=True, name=f"local-fill-{generation}"
        ).start()

    def _local_fill_worker(self, generation: int) -> None:
        """Consume exactly one bounded Local batch, then yield to the next demand tick."""
        try:
            self._append_local_batch(generation, LOCAL_BATCH_SIZE)
        finally:
            with self.lock:
                if generation == self.generation:
                    self._local_worker_running = False
                    self.loading = False
                    self.local_has_more = self.local_scanner is not None
                    if self.local_scanner is None:
                        self.local_total = len(self._visible())

    def start_local(self, avoid: list[str], query: str = "") -> dict[str, Any]:
        generation = self.reset()
        root = self._find_local_root()
        with self.lock:
            self.tags = ["local"]
            self.avoid_tags = set()
            self.local_mode = True
            self.local_query = str(query or "").strip()
            self.loading = False
            self.exhausted = False
            self.local_root = root
        if root is None:
            with self.lock:
                self.error = (
                    "Local mode is disabled because local_path in sources.json is missing or invalid."
                )
                self.exhausted = True
            return self.snapshot()
        with self.lock:
            self.local_index = {}
            self.local_tokens_by_relative = {}
            self.local_catalog = []
            self.local_total = None
            self.local_has_more = True
            self.local_scanner = iter_media(root)
        self._append_local_batch(generation, 120)
        with self.lock:
            if generation == self.generation:
                self.error = (
                    None
                    if self.queue or not self.exhausted
                    else "No supported media files found in the configured local directory."
                )
        if self.local_query:
            self._start_local_worker(generation)
        return self.snapshot()

    def set_local_query(self, query: str) -> dict[str, Any]:
        with self.lock:
            if not self.local_mode:
                raise ValueError("Local mode is not active.")
            self.local_query = str(query or "").strip()
            self.avoid_tags = set()
            visible = self._visible()
            self.local_total = len(visible) if self.local_scanner is None else None
            self.error = (
                None
                if visible or self.local_scanner is not None
                else (
                    "No matching local media files."
                    if self.local_catalog
                    else "No supported media files found in the configured local directory."
                )
            )
            if self.local_scanner is not None and not self._local_worker_running:
                generation = self.generation
            else:
                generation = None
        if generation is not None:
            self._start_local_worker(generation)
        return self.snapshot(0 if visible else -1)

    def random_local(self) -> dict[str, Any]:
        with self.lock:
            if not self.local_mode:
                raise ValueError("Local mode is not active.")
            pool = list(self.local_catalog)
            if not pool:
                return self.snapshot(-1)
            choice = secrets.choice(pool)
            self.local_query = ""
            self.queue = pool
            visible = self._visible()
            try:
                pos = visible.index(choice)
            except ValueError:
                pos = 0
            return self.snapshot(pos)

    def update_avoid(self, tags: list[str]) -> None:
        with self.lock:
            self.avoid_tags = set(tags)

    def maybe_fill(self, position: int) -> None:
        with self.lock:
            if self.local_mode:
                if self.exhausted or self._local_worker_running or self.local_scanner is None:
                    return
                visible = self._visible()
                remaining = len(visible) - 1 - int(position)
                # Filename search must continue scanning while there may still be matches.
                # Ordinary Local browsing only asks for another small batch near the edge.
                if not self.local_query and visible and remaining > PREFETCH_THRESHOLD:
                    return
                generation = self.generation
            else:
                if self.exhausted or self._worker_running or time.monotonic() < self._retry_at:
                    return
                visible = self._visible()
                remaining = len(visible) - 1 - int(position)
                if visible and remaining > PREFETCH_THRESHOLD:
                    return
                generation = self.generation
        if self.local_mode:
            self._start_local_worker(generation)
        else:
            self._request_more_pages(generation, WINDOW_PAGES)

    def local_file(self, token: str) -> str | None:
        """Return the relative path behind a token that this session received."""
        with self.lock:
            return self.local_index.get(token) if self.local_mode else None

    def local_token(self, relative: str) -> str:
        """Return a random name for a file, so that clients never send paths."""
        with self.lock:
            token = self.local_tokens_by_relative.get(relative)
            if token is None:
                token = secrets.token_urlsafe(18)
                self.local_index[token] = relative
                self.local_tokens_by_relative[relative] = token
            return token
