#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Veil Media: small self-hosted media browser server.

The Python process brokers search metadata, allow-listed remote media, batch
downloads, and password-protected read-only Local filesystem access.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import secrets
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import webbrowser
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from email.utils import formatdate
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from veil_media import __version__ as VERSION
from veil_media.batch_download import BatchManager
from veil_media.local_media import iter_media, resolve_relative
from veil_media.source import (
    LISTING_PAGE_SIZE,
    SourceError,
    SourceRegistry,
    backup_source_config,
    discover_booru_source,
    ensure_source_config,
    load_source_config,
    normalize_search_tags,
    write_source_config,
)

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
SOURCE_CONFIG_FILE = ROOT / "sources.json"
SOURCE_CONFIG_EXAMPLE = ROOT / "sources.example.json"
SOURCE_REGISTRY = SourceRegistry(min_interval=0.65)
SOURCE_CLIENTS = SOURCE_REGISTRY.clients
BATCHES = BatchManager(SOURCE_CLIENTS)
BACKGROUND_PAGE_BATCH = 2
PREFETCH_THRESHOLD = 5
WINDOW_PAGES = 2
RETRY_COOLDOWN = 12.0
MAX_SEARCH_PAGES = 10000
MAX_BODY = 64 * 1024
LOCAL_PASSWORD_MAX = 512
LOCAL_SESSION_TTL = 1800.0
LOCAL_BATCH_SIZE = 128
LOCAL_COOKIE = "veil_local"
CLIENT_COOKIE = "veil_client"
CLIENT_TTL = 7200.0
MEMORY_WATCHDOG_INTERVAL = 600.0
MEMORY_WATCHDOG_RSS_LIMIT = 100 * 1024 * 1024
MEMORY_CACHE_EVICT_FRACTION = 0.5

_SOURCE_ADD_JOBS: dict[str, dict[str, Any]] = {}
_SOURCE_ADD_JOBS_LOCK = threading.RLock()
_SOURCE_ADD_JOB_TTL = 900.0
_SOURCE_ADD_MAX = 8
_SOURCE_ADD_WORKERS = 3


def _new_source_add_job(owner_client: str, urls: list[str]) -> str:
    token = secrets.token_urlsafe(18)
    now = time.monotonic()
    with _SOURCE_ADD_JOBS_LOCK:
        stale = [
            key
            for key, job in _SOURCE_ADD_JOBS.items()
            if now - float(job.get("updated", now)) > _SOURCE_ADD_JOB_TTL
        ]
        for key in stale:
            _SOURCE_ADD_JOBS.pop(key, None)
        active = [job for job in _SOURCE_ADD_JOBS.values() if not job.get("done")]
        if len(active) >= _SOURCE_ADD_MAX:
            raise ValueError("Too many source additions are already in progress. Try again shortly.")
        _SOURCE_ADD_JOBS[token] = {
            "owner": owner_client,
            "urls": list(urls),
            "results": [{"url": url, "status": "queued", "message": "Waiting to validate…"} for url in urls],
            "added": 0,
            "done": False,
            "updated": now,
            "started": now,
        }
    threading.Thread(
        target=_run_source_add_job, args=(token,), name=f"booru-add-{token[:8]}", daemon=True
    ).start()
    return token


def _source_add_job_update(token: str, index: int, **changes: Any) -> None:
    with _SOURCE_ADD_JOBS_LOCK:
        job = _SOURCE_ADD_JOBS.get(token)
        if not job:
            return
        job["results"][index].update(changes)
        job["updated"] = time.monotonic()


def _source_add_job_snapshot(token: str, owner_client: str) -> dict[str, Any] | None:
    with _SOURCE_ADD_JOBS_LOCK:
        job = _SOURCE_ADD_JOBS.get(token)
        if not job or job.get("owner") != owner_client:
            return None
        done = bool(job.get("done"))
        results = [dict(item) for item in job.get("results", [])]
        completed = sum(1 for item in results if item.get("status") in {"valid", "failed", "skipped"})
        return {
            "ok": True,
            "job_id": token,
            "done": done,
            "completed": completed,
            "total": len(results),
            "added": int(job.get("added", 0)),
            "results": results,
            "sources": SOURCE_REGISTRY.public_sources(),
        }


def _run_source_add_job(token: str) -> None:
    with _SOURCE_ADD_JOBS_LOCK:
        job = _SOURCE_ADD_JOBS.get(token)
        if not job:
            return
        urls = list(job["urls"])

    def process(index: int, raw_url: str) -> None:
        _source_add_job_update(token, index, status="validating", message="Checking listing…")
        try:

            def progress(message: str) -> None:
                _source_add_job_update(token, index, status="validating", message=message)

            candidate = discover_booru_source(raw_url, progress=progress)
            key = candidate["key"]
            with _SOURCE_CONFIG_MUTATION_LOCK:
                existing = SOURCE_REGISTRY.definitions
                base_key = key
                suffix = 2
                while key in existing:
                    key = f"{base_key[: max(1, 32 - len(str(suffix)) - 1)]}-{suffix}"
                    suffix += 1
                alias = candidate["alias"]
                used_aliases = {
                    token.casefold() for definition in existing.values() for token in definition.aliases
                }
                if alias.casefold() in used_aliases:
                    base_alias = alias
                    suffix = 2
                    while alias.casefold() in used_aliases:
                        alias = f"{base_alias[: max(1, 77 - len(str(suffix)) - 1)]} {suffix}"
                        suffix += 1
                entry = {
                    "alias": alias[:80],
                    "source_url": candidate["source_url"],
                    "source_img_path": candidate["source_img_path"],
                }

                def add_one(
                    raw: dict[str, Any], key: str = key, entry: dict[str, str] = entry
                ) -> dict[str, Any]:
                    if key in raw:
                        raise ValueError("Source id collision while saving source")
                    raw[key] = entry
                    return raw

                apply_source_config_change(add_one)
            with _SOURCE_ADD_JOBS_LOCK:
                if token in _SOURCE_ADD_JOBS:
                    _SOURCE_ADD_JOBS[token]["added"] += 1
            _source_add_job_update(
                token, index, status="valid", id=key, alias=alias[:80], message=f"Added as {key}"
            )
        except (ValueError, OSError) as exc:
            _source_add_job_update(token, index, status="failed", message=str(exc))
        except Exception as exc:
            _source_add_job_update(
                token, index, status="failed", message=f"Unexpected validation error: {exc}"
            )

    try:
        workers = min(_SOURCE_ADD_WORKERS, len(urls)) or 1
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="booru-add") as executor:
            futures = [executor.submit(process, index, raw_url) for index, raw_url in enumerate(urls)]
            for future in as_completed(futures):
                try:
                    future.result()
                except Exception:
                    traceback.print_exc()
    finally:
        with _SOURCE_ADD_JOBS_LOCK:
            job = _SOURCE_ADD_JOBS.get(token)
            if job:
                job["done"] = True
                job["updated"] = time.monotonic()


def safe_tags(raw: str) -> list[str]:
    return normalize_search_tags(raw)


def mime_for(path: Path) -> str:
    return mimetypes.guess_type(path.name)[0] or "application/octet-stream"


_LOCAL_CONFIG_CACHE = None
_LOCAL_CONFIG_MTIME = None
_LOCAL_CONFIG_LOCK = threading.Lock()
_SOURCE_CONFIG_MUTATION_LOCK = threading.RLock()


def read_config_value(value: str | None) -> Path | None:
    """Validate an absolute Local directory value."""
    if not value or "\x00" in value:
        return None
    candidate = Path(value).expanduser()
    if not candidate.is_absolute():
        return None
    try:
        root = candidate.resolve(strict=True)
    except OSError:
        return None
    return root if root.is_dir() else None


def read_local_settings() -> dict[str, Any]:
    """Read Local settings from sources.json and migrate legacy files once."""
    global _LOCAL_CONFIG_CACHE, _LOCAL_CONFIG_MTIME
    try:
        mtime = SOURCE_CONFIG_FILE.stat().st_mtime_ns
    except OSError:
        return {}
    with _LOCAL_CONFIG_LOCK:
        if mtime == _LOCAL_CONFIG_MTIME and isinstance(_LOCAL_CONFIG_CACHE, dict):
            return dict(_LOCAL_CONFIG_CACHE)
        raw: dict[str, Any] = {}
        local: dict[str, Any] = {}
        try:
            raw = load_source_config(SOURCE_CONFIG_FILE)
            local = raw.get("local", {}) if isinstance(raw, dict) else {}
            if not isinstance(local, dict):
                local = {}
        except (OSError, ValueError, TypeError):
            local = {}
        changed = False
        legacy_path = ROOT / "local.path"
        legacy_password = ROOT / "local.password"
        if (
            not str(local.get("local_path", "")).strip()
            and legacy_path.is_file()
            and not legacy_path.is_symlink()
        ):
            try:
                value = next(
                    (
                        line.strip()
                        for line in legacy_path.read_text(encoding="utf-8").splitlines()
                        if line.strip()
                    ),
                    "",
                )
            except OSError:
                value = ""
            if value:
                local["local_path"] = value
                changed = True
        if (
            not str(local.get("local_password", ""))
            and legacy_password.is_file()
            and not legacy_password.is_symlink()
        ):
            try:
                value = legacy_password.read_text(encoding="utf-8").splitlines()[0].strip()
            except (OSError, IndexError):
                value = ""
            if value:
                local["local_password"] = value
                changed = True
        if changed and isinstance(raw, dict):
            raw["local"] = local
            tmp = SOURCE_CONFIG_FILE.with_suffix(".json.tmp")
            try:
                tmp.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                tmp.replace(SOURCE_CONFIG_FILE)
                mtime = SOURCE_CONFIG_FILE.stat().st_mtime_ns
                for legacy_file in (legacy_path, legacy_password):
                    try:
                        legacy_file.unlink()
                    except OSError:
                        pass
            except OSError:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
        has_sensitive_source_credentials = bool(str(local.get("local_password", "")))
        if isinstance(raw, dict):
            for source_config in raw.values():
                if isinstance(source_config, dict) and str(source_config.get("api_key", "")).strip():
                    has_sensitive_source_credentials = True
                    break
        if has_sensitive_source_credentials:
            try:
                SOURCE_CONFIG_FILE.chmod(0o600)
            except OSError:
                pass
        _LOCAL_CONFIG_CACHE = {
            "alias": str(local.get("alias", "Local Files")).strip() or "Local Files",
            "local_path": str(local.get("local_path", "")).strip(),
            "local_password": str(local.get("local_password", "")),
        }
        _LOCAL_CONFIG_MTIME = mtime
        return dict(_LOCAL_CONFIG_CACHE)


def read_local_root() -> Path | None:
    """Return configured Local root directory, if valid."""
    return read_config_value(read_local_settings().get("local_path"))


def local_enabled() -> bool:
    """Return whether Local has both a valid root and a non-empty password."""
    settings = read_local_settings()
    return bool(settings.get("local_password")) and read_config_value(settings.get("local_path")) is not None


def read_local_password() -> str:
    """Return configured Local password."""
    return str(read_local_settings().get("local_password", ""))


def read_local_source_alias() -> str:
    """Return Local display alias."""
    return str(read_local_settings().get("alias", "Local Files"))


class SearchState:
    """One in-memory search session.

    Pages are indexed around the current page in a stable order. The server
    stores metadata only; image bytes stay in the browser.
    """

    def __init__(self) -> None:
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
        self.local_session = ""
        self.local_session_expires = 0.0
        self._password_failures: tuple[int, float] = (0, 0.0)

    def _uses_api(self) -> bool:
        client = SOURCE_CLIENTS.get(self.remote_source)
        return client is not None and client.definition.api_supported

    def _remote_busy(self) -> bool:
        client = SOURCE_CLIENTS.get(self.remote_source)
        return client is not None and client.is_busy()

    def _remote_page_size(self) -> int:
        client = SOURCE_CLIENTS.get(self.remote_source)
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
                "version": VERSION,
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
                "local_configured": local_enabled(),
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
        step = SOURCE_REGISTRY.client(self.remote_source).page_size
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
            step = max(1, SOURCE_REGISTRY.client(self.remote_source).page_size)
        try:
            items, last_pid, empty, last_pid_exact = SOURCE_REGISTRY.client(self.remote_source).fetch_listing(
                tags, pid
            )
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
        if source_id not in SOURCE_CLIENTS:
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
                page_size = max(1, SOURCE_REGISTRY.client(self.remote_source).page_size)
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
            token_map = self.local_index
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
                token = self.local_tokens_by_relative.get(rel, "")
                if not token:
                    token = secrets.token_urlsafe(18)
                    while token in token_map:
                        token = secrets.token_urlsafe(18)
                    token_map[token] = rel
                    self.local_tokens_by_relative[rel] = token
                out = dict(item)
                out["_local_token"] = token
                cleaned.append(out)
        except Exception as exc:
            with self.lock:
                if generation == self.generation:
                    self.error = f"Local index failed: {exc}"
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
        root = read_local_root()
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
                self.error = "Local mode is disabled because local_path or local_password in sources.json is missing or invalid."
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

    def allow_password_attempt(self) -> bool:
        with self.lock:
            count, until = self._password_failures
            now = time.monotonic()
            if until and now < until and count >= 5:
                return False
            if until and now >= until:
                self._password_failures = (0, 0.0)
            return True

    def record_password_failure(self) -> None:
        with self.lock:
            count, until = self._password_failures
            now = time.monotonic()
            if until and now >= until:
                count = 0
            count += 1
            self._password_failures = (count, now + 30.0)

    def clear_password_failures(self) -> None:
        with self.lock:
            self._password_failures = (0, 0.0)

    def create_local_session(self) -> str:
        token = secrets.token_urlsafe(32)
        with self.lock:
            self.local_session = token
            self.local_session_expires = time.monotonic() + LOCAL_SESSION_TTL
        return token

    def has_local_session(self, token: str) -> bool:
        with self.lock:
            if not token or not self.local_session:
                return False
            if time.monotonic() >= self.local_session_expires:
                self.local_session = ""
                self.local_session_expires = 0.0
                return False
            if not secrets.compare_digest(token, self.local_session):
                return False
            self.local_session_expires = time.monotonic() + LOCAL_SESSION_TTL
            return True

    def end_local_session(self, token: str = "") -> None:
        with self.lock:
            if not token or (self.local_session and secrets.compare_digest(token, self.local_session)):
                self.local_session = ""
                self.local_session_expires = 0.0

    def local_relative_for_token(self, file_token: str, session_token: str) -> str | None:
        with self.lock:
            if not self.local_mode or not self.local_session or not file_token or not session_token:
                return None
            if time.monotonic() >= self.local_session_expires or not secrets.compare_digest(
                session_token, self.local_session
            ):
                return None
            self.local_session_expires = time.monotonic() + LOCAL_SESSION_TTL
            return self.local_index.get(file_token)


AUTH_TOKEN = secrets.token_urlsafe(32)
_CLIENTS: dict[str, tuple[float, SearchState]] = {}
_CLIENTS_LOCK = threading.RLock()
_MEMORY_WATCHDOG_STOP = threading.Event()
_MEMORY_WATCHDOG_THREAD = None


def _prune_expired_clients() -> int:
    """Drop idle client search states that have exceeded the client TTL."""
    now = time.monotonic()
    removed = 0
    with _CLIENTS_LOCK:
        for token, (seen, _) in list(_CLIENTS.items()):
            if now - seen > CLIENT_TTL:
                _CLIENTS.pop(token, None)
                removed += 1
    return removed


def _current_process_rss_bytes() -> int | None:
    """Return current resident memory without adding a third-party dependency."""
    statm = Path("/proc/self/statm")
    if statm.is_file():
        try:
            resident_pages = int(statm.read_text(encoding="ascii").split()[1])
            return resident_pages * int(os.sysconf("SC_PAGE_SIZE"))
        except (OSError, IndexError, ValueError, TypeError):
            pass
    try:
        import resource

        rss = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        if sys.platform == "darwin":
            return rss
        return rss * 1024
    except (ImportError, OSError, AttributeError, ValueError):
        return None


def _memory_watchdog_tick() -> None:
    """Perform a bounded cache cleanup only when current process RSS exceeds the guardrail."""
    rss = _current_process_rss_bytes()
    if rss is None or rss <= MEMORY_WATCHDOG_RSS_LIMIT:
        return
    evicted = SOURCE_REGISTRY.evict_oldest_cache_fraction(MEMORY_CACHE_EVICT_FRACTION)
    stale = _prune_expired_clients()
    if evicted or stale:
        print(
            f"[memory-watchdog] RSS={rss / (1024 * 1024):.1f} MiB; evicted {evicted} listing-cache entries; removed {stale} stale client states"
        )


def _memory_watchdog_loop() -> None:
    while not _MEMORY_WATCHDOG_STOP.wait(MEMORY_WATCHDOG_INTERVAL):
        try:
            _memory_watchdog_tick()
        except Exception:
            if os.getenv("VEIL_DEBUG_MEMORY_WATCHDOG") == "1":
                traceback.print_exc()


def start_memory_watchdog() -> None:
    """Start one daemon watchdog thread for the lifetime of the HTTP server."""
    global _MEMORY_WATCHDOG_THREAD
    if _MEMORY_WATCHDOG_THREAD is not None and _MEMORY_WATCHDOG_THREAD.is_alive():
        return
    _MEMORY_WATCHDOG_STOP.clear()
    _MEMORY_WATCHDOG_THREAD = threading.Thread(
        target=_memory_watchdog_loop, name="memory-watchdog", daemon=True
    )
    _MEMORY_WATCHDOG_THREAD.start()


def stop_memory_watchdog() -> None:
    """Stop the daemon watchdog during normal server teardown."""
    _MEMORY_WATCHDOG_STOP.set()
    thread = _MEMORY_WATCHDOG_THREAD
    if thread is not None and thread.is_alive() and thread is not threading.current_thread():
        thread.join(timeout=1.0)


def client_cookie(handler: BaseHTTPRequestHandler) -> str:
    raw = handler.headers.get("Cookie", "")
    for part in raw.split(";"):
        name, sep, value = part.strip().partition("=")
        if sep and name == CLIENT_COOKIE:
            return value
    return ""


def get_client_state(handler: BaseHTTPRequestHandler) -> tuple[str, SearchState, bool]:
    supplied = client_cookie(handler)
    now = time.monotonic()
    with _CLIENTS_LOCK:
        dead = [k for k, (seen, _) in _CLIENTS.items() if now - seen > CLIENT_TTL]
        for k in dead:
            _CLIENTS.pop(k, None)
        if supplied in _CLIENTS:
            _CLIENTS[supplied] = (now, _CLIENTS[supplied][1])
            return supplied, _CLIENTS[supplied][1], False
        token = secrets.token_urlsafe(24)
        state = SearchState()
        _CLIENTS[token] = (now, state)
        if len(_CLIENTS) > 64:
            oldest = min(_CLIENTS, key=lambda k: _CLIENTS[k][0])
            _CLIENTS.pop(oldest, None)
        return token, state, True


def set_client_cookie(handler: BaseHTTPRequestHandler, token: str) -> None:
    handler.send_header(
        "Set-Cookie", f"{CLIENT_COOKIE}={token}; Path=/; Max-Age={int(CLIENT_TTL)}; HttpOnly; SameSite=Lax"
    )


def set_local_cookie(
    handler: BaseHTTPRequestHandler, token: str, max_age: int = int(LOCAL_SESSION_TTL)
) -> None:
    handler.send_header(
        "Set-Cookie", f"{LOCAL_COOKIE}={token}; Path=/; Max-Age={max_age}; HttpOnly; SameSite=Strict"
    )


def local_cookie(handler: BaseHTTPRequestHandler) -> str:
    raw = handler.headers.get("Cookie", "")
    for part in raw.split(";"):
        name, sep, value = part.strip().partition("=")
        if sep and name == LOCAL_COOKIE:
            return value
    return ""


def clear_local_cookie(handler: BaseHTTPRequestHandler) -> None:
    set_local_cookie(handler, "", 0)


def authorize(handler: BaseHTTPRequestHandler, query_token: str | None = None) -> bool:
    supplied = handler.headers.get("X-Veil-Media-Token", "") or query_token or ""
    return secrets.compare_digest(supplied, AUTH_TOKEN)


def same_origin_bootstrap(handler: BaseHTTPRequestHandler) -> bool:
    origin = handler.headers.get("Origin")
    allowed = getattr(handler.server, "cors_origin", "")
    if not origin:
        return True
    return bool(allowed and origin == allowed)


def apply_source_config_change(mutator: Callable[[dict[str, Any]], dict[str, Any]]) -> Path:
    """Serialize a UI source mutation, back up sources.json, then reload the registry."""
    with _SOURCE_CONFIG_MUTATION_LOCK:
        raw = load_source_config(SOURCE_CONFIG_FILE)
        backup = backup_source_config(SOURCE_CONFIG_FILE)
        try:
            updated = mutator(dict(raw))
            write_source_config(SOURCE_CONFIG_FILE, updated)
            SOURCE_REGISTRY.reload_from_config(SOURCE_CONFIG_FILE)
        except Exception:
            # Roll back both file and in-memory registry when validation or reload fails.
            try:
                backup.replace(SOURCE_CONFIG_FILE)
            except OSError:
                pass
            try:
                SOURCE_REGISTRY.reload_from_config(SOURCE_CONFIG_FILE)
            except Exception:
                traceback.print_exc()
            raise
        return backup


class VeilServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 32
    cors_origin = ""
    debug = False


class Handler(BaseHTTPRequestHandler):
    server_version = f"VeilMedia/{VERSION}"

    def log_message(self, format: str, *args: Any) -> None:
        if getattr(self.server, "debug", False):
            super().log_message(format, *args)

    def _cors(self) -> None:
        origin = getattr(self.server, "cors_origin", "")
        request_origin = self.headers.get("Origin")
        if origin and request_origin == origin:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Veil-Media-Token")
            self.send_header("Access-Control-Max-Age", "600")

    def send_json(
        self,
        payload: dict[str, Any],
        status: HTTPStatus = HTTPStatus.OK,
        client_token: str | None = None,
        local_session: str | None = None,
        clear_local: bool = False,
    ) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=(), usb=(), fullscreen=(self)"
        )
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        media_hosts = " ".join(f"https://{d.media_host}" for d in SOURCE_REGISTRY.definitions.values())
        self.send_header(
            "Content-Security-Policy",
            f"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' {media_hosts} data: blob:; media-src 'self' {media_hosts} blob:; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'",
        )
        if client_token is not None:
            set_client_cookie(self, client_token)
        if local_session is not None:
            set_local_cookie(self, local_session)
        elif clear_local:
            clear_local_cookie(self)
        self.send_header("Content-Length", str(len(body)))
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def denied(self) -> None:
        self.send_json({"ok": False, "error": "Unauthorized."}, HTTPStatus.FORBIDDEN)

    def do_OPTIONS(self) -> None:
        if not getattr(self.server, "cors_origin", "") or self.headers.get("Origin") != getattr(
            self.server, "cors_origin", ""
        ):
            self.send_response(HTTPStatus.FORBIDDEN)
            self.end_headers()
            return
        self.send_response(HTTPStatus.NO_CONTENT)
        self._cors()
        self.end_headers()

    def read_json(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("Invalid content length.") from exc
        if length < 0 or length > MAX_BODY:
            raise ValueError("Request is too large.")
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError as exc:
            raise ValueError("Invalid JSON.") from exc
        if not isinstance(payload, dict):
            raise ValueError("Invalid request body.")
        return payload

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        q = urllib.parse.parse_qs(parsed.query)
        _client_id, STATE, _new_client = get_client_state(self)
        if path == "/sources.json":
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        if path == "/api/bootstrap":
            if not same_origin_bootstrap(self):
                return self.denied()
            client_id, _state, _new = get_client_state(self)
            self.send_json(
                {
                    "ok": True,
                    "version": VERSION,
                    "token": AUTH_TOKEN,
                    "sources": SOURCE_REGISTRY.public_sources(),
                    "local": {
                        "id": "local",
                        "alias": read_local_source_alias(),
                        "name": read_local_source_alias(),
                        "aliases": ["local"],
                        "enabled": local_enabled(),
                        "password_required": True,
                    },
                },
                client_token=client_id,
            )
            return
        if path == "/api/sources":
            self.send_json(
                {
                    "ok": True,
                    "version": VERSION,
                    "sources": SOURCE_REGISTRY.public_sources(),
                    "local": {
                        "id": "local",
                        "alias": read_local_source_alias(),
                        "name": read_local_source_alias(),
                        "aliases": ["local"],
                        "enabled": local_enabled(),
                        "password_required": True,
                    },
                }
            )
            return
        if path == "/api/sources/add/status":
            if not authorize(self):
                return self.denied()
            job_id = str(q.get("id", [""])[0]).strip()
            if not job_id:
                self.send_json({"ok": False, "error": "Job id is required."}, HTTPStatus.BAD_REQUEST)
                return
            snapshot = _source_add_job_snapshot(job_id, _client_id)
            if snapshot is None:
                self.send_json({"ok": False, "error": "Source-add job not found."}, HTTPStatus.NOT_FOUND)
                return
            self.send_json(snapshot, client_token=_client_id)
            return
        if path == "/api/health":
            self.send_json(
                {
                    "ok": True,
                    "version": VERSION,
                    "sources": SOURCE_REGISTRY.public_sources(),
                    "local_configured": local_enabled(),
                }
            )
            return
        if path == "/api/local/status":
            if not local_enabled():
                self.send_json(
                    {"ok": False, "authenticated": False, "error": "Local mode is disabled."},
                    HTTPStatus.NOT_FOUND,
                )
                return
            local_token = local_cookie(self)
            authenticated = STATE.has_local_session(local_token)
            self.send_json({"ok": True, "authenticated": authenticated}, client_token=_client_id)
            return
        if path == "/api/state":
            if not authorize(self):
                return self.denied()
            local_token = local_cookie(self)
            if STATE.local_mode and not STATE.has_local_session(local_token):
                self.send_json({"ok": False, "error": "Local session expired."}, HTTPStatus.FORBIDDEN)
                return
            try:
                position = int(q.get("position", ["-1"])[0])
            except ValueError:
                position = -1
            STATE.maybe_fill(position)
            self.send_json(self.decorate(STATE.snapshot(position)))
            return
        if path.startswith("/api/local/media/") or path.startswith("/api/local/download/"):
            local_token = local_cookie(self)
            if not STATE.local_mode or not STATE.has_local_session(local_token):
                self.send_error(HTTPStatus.FORBIDDEN)
                return
            token = path.rsplit("/", 1)[-1]
            session_token = local_cookie(self)
            relative = STATE.local_relative_for_token(token, session_token)
            if relative is None:
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            self.serve_local(relative, download=path.startswith("/api/local/download/"))
            return
        if path == "/api/batch/status":
            job_id = q.get("job", [""])[0]
            job = BATCHES.get_for_client(job_id, _client_id)
            if job is None:
                self.send_json({"ok": False, "error": "Batch job not found."}, HTTPStatus.NOT_FOUND)
                return
            self.send_json({"ok": True, **job.snapshot()}, client_token=_client_id)
            return
        if path == "/api/batch/download":
            job_id = q.get("job", [""])[0]
            job = BATCHES.get_for_client(job_id, _client_id)
            if job is None or not job.done or job.phase != "complete":
                self.send_json({"ok": False, "error": "Batch is not ready."}, HTTPStatus.NOT_FOUND)
                return
            BATCHES.stream(job, self)
            return
        if path == "/api/media":
            if not authorize(self):
                return self.denied()
            source_id = str(q.get("source", [""])[0]).strip().lower()
            if source_id not in SOURCE_CLIENTS:
                self.send_json({"ok": False, "error": "Unknown source."}, HTTPStatus.BAD_REQUEST)
                return
            url = q.get("url", [""])[0]
            if not SOURCE_REGISTRY.client(source_id).definition.is_allowed_media(url):
                self.send_json({"ok": False, "error": "Media URL is not allowed."}, HTTPStatus.BAD_REQUEST)
                return
            self.serve_remote_media(source_id, url)
            return
        if path == "/api/download":
            if not authorize(self):
                return self.denied()
            source_id = str(q.get("source", [""])[0]).strip().lower()
            if source_id not in SOURCE_CLIENTS:
                self.send_json({"ok": False, "error": "Unknown source."}, HTTPStatus.BAD_REQUEST)
                return
            url = q.get("url", [""])[0]
            if not SOURCE_REGISTRY.client(source_id).definition.is_allowed_media(url):
                self.send_json({"ok": False, "error": "Download URL is not allowed."}, HTTPStatus.BAD_REQUEST)
                return
            self.serve_remote_download(source_id, url)
            return
        self.serve_static(path)

    def do_POST(self) -> None:
        if not authorize(self):
            return self.denied()
        path = urllib.parse.urlparse(self.path).path
        _client_id, STATE, _new_client = get_client_state(self)
        try:
            data = self.read_json()
            if path == "/api/sources/add":
                raw_urls = data.get("urls", data.get("url", ""))
                if isinstance(raw_urls, str):
                    parts = [x.strip() for x in raw_urls.replace(";", "\n").splitlines() if x.strip()]
                elif isinstance(raw_urls, list):
                    parts = [str(x).strip() for x in raw_urls if str(x).strip()]
                else:
                    raise ValueError("urls must be text or a list")
                parts = list(dict.fromkeys(parts))
                if not parts or len(parts) > 32:
                    raise ValueError("Provide between 1 and 32 booru URLs")
                job_id = _new_source_add_job(_client_id, parts)
                self.send_json(
                    {
                        "ok": True,
                        "job_id": job_id,
                        "done": False,
                        "completed": 0,
                        "total": len(parts),
                        "added": 0,
                        "results": [
                            {"url": url, "status": "queued", "message": "Waiting to validate…"}
                            for url in parts
                        ],
                        "sources": SOURCE_REGISTRY.public_sources(),
                    },
                    client_token=_client_id,
                )
                return
            if path == "/api/sources/remove":
                source_id = str(data.get("id", "")).strip().lower()
                if not source_id:
                    raise ValueError("Source id is required")
                if source_id == "local":
                    raise ValueError("Local Files cannot be removed this way")
                if source_id not in SOURCE_REGISTRY.definitions:
                    raise ValueError("Source does not exist")
                if STATE.remote_source == source_id:
                    raise ValueError("Return to the source selector before removing the active source")

                def remove_one(raw: dict[str, Any]) -> dict[str, Any]:
                    if source_id not in raw:
                        raise ValueError("Source does not exist")
                    raw.pop(source_id, None)
                    return raw

                apply_source_config_change(remove_one)
                self.send_json(
                    {"ok": True, "removed": source_id, "sources": SOURCE_REGISTRY.public_sources()}
                )
                return
            if path == "/api/local/logout":
                STATE.end_local_session(local_cookie(self))
                self.send_json({"ok": True}, client_token=_client_id, clear_local=True)
                return
            if path == "/api/local/auth":
                if not local_enabled():
                    self.send_json({"ok": False, "error": "Local mode is disabled."}, HTTPStatus.FORBIDDEN)
                    return
                password = str(data.get("password", ""))
                if not STATE.allow_password_attempt():
                    self.send_json(
                        {"ok": False, "error": "Too many password attempts. Try again shortly."},
                        HTTPStatus.TOO_MANY_REQUESTS,
                    )
                    return
                if len(password) > LOCAL_PASSWORD_MAX or not secrets.compare_digest(
                    password, read_local_password()
                ):
                    STATE.record_password_failure()
                    self.send_json({"ok": False, "error": "Incorrect local password."}, HTTPStatus.FORBIDDEN)
                    return
                STATE.clear_password_failures()
                session = STATE.create_local_session()
                self.send_json({"ok": True}, local_session=session)
                return
            if path == "/api/batch/create":
                mode = str(data.get("mode", "")).strip().lower()
                records = data.get("records", [])
                local_root = None
                if mode == "local":
                    local_token = local_cookie(self)
                    if not STATE.local_mode or not STATE.has_local_session(local_token):
                        self.send_json(
                            {"ok": False, "error": "Local password required."}, HTTPStatus.UNAUTHORIZED
                        )
                        return
                    local_root = STATE.local_root
                    if local_root is None:
                        self.send_json(
                            {"ok": False, "error": "Local mode is disabled."}, HTTPStatus.FORBIDDEN
                        )
                        return
                elif mode not in SOURCE_CLIENTS:
                    self.send_json({"ok": False, "error": "Unknown source."}, HTTPStatus.BAD_REQUEST)
                    return
                job = BATCHES.create(
                    owner_client=_client_id, mode=mode, records=records, local_root=local_root
                )
                self.send_json({"ok": True, **job.snapshot()}, client_token=_client_id)
                return
            if path == "/api/local/resolve-saved":
                local_token = local_cookie(self)
                if not STATE.local_mode or not STATE.has_local_session(local_token):
                    self.send_json(
                        {"ok": False, "error": "Local password required."}, HTTPStatus.UNAUTHORIZED
                    )
                    return
                refs = data.get("paths", [])
                if not isinstance(refs, list) or len(refs) > 1000:
                    raise ValueError("paths must be a list of at most 1000 relative paths")
                items = []
                for rel in refs:
                    if not isinstance(rel, str) or not rel or len(rel) > 4096:
                        continue
                    root = STATE.local_root
                    candidate = resolve_relative(root, rel) if root else None
                    if candidate is None:
                        continue
                    with STATE.lock:
                        token = STATE.local_tokens_by_relative.get(rel, "")
                        if not token:
                            token = secrets.token_urlsafe(18)
                            while token in STATE.local_index:
                                token = secrets.token_urlsafe(18)
                            STATE.local_index[token] = rel
                            STATE.local_tokens_by_relative[rel] = token
                    items.append(
                        {
                            "id": "local-saved-" + secrets.token_hex(8),
                            "name": candidate.name,
                            "relative": rel,
                            "source": "local",
                            "mime": mime_for(candidate),
                            "url": f"/api/local/media/{token}",
                            "download_url": f"/api/local/download/{token}",
                        }
                    )
                self.send_json({"ok": True, "items": items})
                return
            if path == "/api/local/query":
                if not STATE.local_mode or not STATE.has_local_session(local_cookie(self)):
                    self.send_json(
                        {"ok": False, "error": "Local password required."}, HTTPStatus.UNAUTHORIZED
                    )
                    return
                snap = STATE.set_local_query(str(data.get("query", "")))
                self.send_json({"ok": True, **self.decorate(snap)}, client_token=_client_id)
                return
            if path == "/api/local/random":
                if not STATE.local_mode or not STATE.has_local_session(local_cookie(self)):
                    self.send_json(
                        {"ok": False, "error": "Local password required."}, HTTPStatus.UNAUTHORIZED
                    )
                    return
                snap = STATE.random_local()
                self.send_json({"ok": True, **self.decorate(snap)}, client_token=_client_id)
                return
            if path == "/api/search":
                source_id = str(data.get("source", "")).strip().lower()
                raw = str(data.get("tags", ""))
                avoid = safe_tags(str(data.get("avoid_tags", "")))
                random_mode = bool(data.get("random_mode", False))
                clear_local = False
                if source_id == "local":
                    if not local_enabled():
                        raise ValueError(
                            "Local mode is disabled because local_path or local_password in sources.json is missing or invalid."
                        )
                    if not STATE.has_local_session(local_cookie(self)):
                        self.send_json(
                            {
                                "ok": False,
                                "error": "Local password required.",
                                "code": "local_password_required",
                            },
                            HTTPStatus.UNAUTHORIZED,
                        )
                        return
                    snap = STATE.start_local([], str(data.get("local_query", "")))
                else:
                    if source_id not in SOURCE_CLIENTS:
                        raise ValueError("Unknown source.")
                    STATE.end_local_session(local_cookie(self))
                    clear_local = True
                    tags = safe_tags(raw)
                    snap = STATE.start_search(source_id, tags, avoid, random_mode)
                    if not snap["items"] and snap["error"]:
                        raise ValueError(snap["error"])
                self.send_json(
                    {"ok": True, **self.decorate(snap)}, client_token=_client_id, clear_local=clear_local
                )
                return
            if path == "/api/avoid":
                tags = data.get("tags") or []
                if not isinstance(tags, list):
                    raise ValueError("tags must be a list")
                STATE.update_avoid(safe_tags(",".join(map(str, tags))))
                self.send_json(
                    {
                        "ok": True,
                        "avoid_tags": sorted(STATE.avoid_tags),
                        "state": self.decorate(STATE.snapshot(-1)),
                    },
                    client_token=_client_id,
                )
                return
            self.send_json({"ok": False, "error": "Not found."}, HTTPStatus.NOT_FOUND)
        except ValueError as exc:
            self.send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except Exception:
            if getattr(self.server, "debug", False):
                traceback.print_exc()
            self.send_json({"ok": False, "error": "Internal server error."}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def decorate(self, snap: dict[str, Any]) -> dict[str, Any]:
        items: list[dict[str, Any]] = []
        for item in snap["items"]:
            out = dict(item)
            if out.get("source") == "local":
                token = out.pop("_local_token", "")
                out["url"] = f"/api/local/media/{token}"
                out["download_url"] = f"/api/local/download/{token}"
            items.append(out)
        result = dict(snap)
        result.pop("local_configured", None)
        result["items"] = items
        pos = result.get("position", -1)
        result["current"] = items[pos] if isinstance(pos, int) and 0 <= pos < len(items) else None
        return result

    def serve_remote_media(self, source_id: str, url: str) -> None:
        """Stream one allow-listed remote media object without storing it on the server."""
        client = SOURCE_REGISTRY.client(source_id)
        try:
            response = client.open_media(url)
        except SourceError as exc:
            self.send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_GATEWAY)
            return
        content_type = (
            response.headers.get("Content-Type", "application/octet-stream").split(";", 1)[0].strip().lower()
        )
        if not (content_type.startswith("image/") or content_type.startswith("video/")):
            response.close()
            self.send_json(
                {"ok": False, "error": "Remote media returned an invalid content type."},
                HTTPStatus.BAD_GATEWAY,
            )
            return
        length = response.headers.get("Content-Length")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Pragma", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        if length:
            try:
                size = int(length)
                if size > 2 * 1024 * 1024 * 1024:
                    response.close()
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self.send_header("Content-Length", str(size))
            except ValueError:
                pass
        self._cors()
        self.end_headers()
        try:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            response.close()

    @staticmethod
    def _content_disposition(filename: str, download: bool) -> str:
        """Build an HTTP-safe disposition with an ASCII fallback and UTF-8 filename."""
        import urllib.parse

        name = filename or "download"
        fallback = (
            "".join(ch if 0x20 <= ord(ch) < 0x7F and ch not in '"\\' else "_" for ch in name).strip()
            or "download"
        )
        encoded = urllib.parse.quote(name, safe="!#$&+-.^_`|~")
        disposition = "attachment" if download else "inline"
        return f"{disposition}; filename=\"{fallback}\"; filename*=UTF-8''{encoded}"

    def serve_local(self, relative: str | None, download: bool) -> None:
        if not relative:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        root = read_local_root()
        candidate = resolve_relative(root, relative) if root else None
        if candidate is None:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        try:
            stat = candidate.stat()
            size = stat.st_size
            mime = mime_for(candidate)
            filename = candidate.name.replace("\\", "_").replace("\r", "").replace("\n", "") or "download"
        except OSError:
            self.send_error(HTTPStatus.NOT_FOUND)
            return

        start, end, status = 0, max(0, size - 1), HTTPStatus.OK
        if size > 0:
            header = self.headers.get("Range", "")
            if header.startswith("bytes="):
                spec = header[6:].split(",", 1)[0].strip()
                left, sep, right = spec.partition("-")
                try:
                    if left:
                        start = int(left)
                        end = int(right) if right else size - 1
                    elif sep and right:
                        suffix = int(right)
                        if suffix <= 0:
                            raise ValueError
                        start = max(0, size - suffix)
                    else:
                        raise ValueError
                    if start < 0 or start >= size or end < start:
                        raise ValueError
                    end = min(end, size - 1)
                    status = HTTPStatus.PARTIAL_CONTENT
                except ValueError:
                    self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.end_headers()
                    return
        length = 0 if size == 0 else end - start + 1
        try:
            with candidate.open("rb") as fh:
                fh.seek(start)
                self.send_response(status)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(length))
                self.send_header("Accept-Ranges", "bytes")
                if download:
                    self.send_header("Content-Disposition", self._content_disposition(filename, True))
                self.send_header("Cache-Control", "private, no-store, max-age=0")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Last-Modified", formatdate(stat.st_mtime, usegmt=True))
                self.end_headers()
                remain = length
                while remain:
                    chunk = fh.read(min(4 * 1024 * 1024, remain))
                    if not chunk:
                        break
                    try:
                        self.wfile.write(chunk)
                    except (BrokenPipeError, ConnectionResetError):
                        # Browser cancelled/replaced a media request. This is normal.
                        return
                    remain -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            return
        except OSError:
            return

    def serve_remote_download(self, source_id: str, url: str) -> None:
        response = None
        try:
            response = SOURCE_REGISTRY.client(source_id).open_download(url)
            content_type = response.headers.get("Content-Type") or mime_for(
                Path(urllib.parse.urlparse(url).path)
            )
            filename = Path(urllib.parse.unquote(urllib.parse.urlparse(url).path)).name or "download"
            filename = filename.replace('"', "_").replace("\r", "").replace("\n", "")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type.split(";", 1)[0])
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Cache-Control", "private, no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            length = response.headers.get("Content-Length")
            if length:
                self.send_header("Content-Length", length)
            self._cors()
            self.end_headers()
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                self.wfile.write(chunk)
        except (SourceError, OSError) as exc:
            if getattr(self.server, "debug", False):
                print(f"[download] {exc}")
            try:
                self.send_json({"ok": False, "error": "Download failed."}, HTTPStatus.BAD_GATEWAY)
            except BrokenPipeError:
                pass
        finally:
            if response is not None:
                response.close()

    def serve_static(self, path: str) -> None:
        if path in ("", "/", "/index.html"):
            candidate = STATIC / "index.html"
        elif path.startswith("/static/"):
            candidate = STATIC / path[len("/static/") :]
        else:
            aliases = {
                "/app.css": "app.css",
                "/app.js": "app.js",
                "/config.js": "config.js",
                "/favicon.svg": "favicon.svg",
                "/manifest.webmanifest": "manifest.webmanifest",
            }
            rel = aliases.get(path)
            if rel is None:
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            candidate = STATIC / rel
        candidate = candidate.resolve()
        if (candidate != STATIC and STATIC not in candidate.parents) or not candidate.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        data = candidate.read_bytes()
        if candidate.name == "index.html":
            data = data.replace(b"__VEIL_VERSION__", VERSION.encode("ascii"))
        self.send_response(HTTPStatus.OK)
        self.send_header(
            "Content-Type", mimetypes.guess_type(str(candidate))[0] or "application/octet-stream"
        )
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        versioned = query.get("v", [""])[0] == VERSION
        if versioned and path != "/index.html":
            self.send_header("Cache-Control", "public, max-age=31536000, immutable")
        else:
            self.send_header("Cache-Control", "no-store, max-age=0, must-revalidate")
            self.send_header("Pragma", "no-cache")
            self.send_header("Expires", "0")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def configure(config_file: Path) -> None:
    """Point the app at one sources.json, creating it on first run."""
    global SOURCE_CONFIG_FILE, _LOCAL_CONFIG_CACHE, _LOCAL_CONFIG_MTIME
    SOURCE_CONFIG_FILE = config_file
    with _LOCAL_CONFIG_LOCK:
        _LOCAL_CONFIG_CACHE = None
        _LOCAL_CONFIG_MTIME = None
    ensure_source_config(config_file, SOURCE_CONFIG_EXAMPLE)
    SOURCE_REGISTRY.reload_from_config(config_file)


def main() -> None:
    p = argparse.ArgumentParser(description="Run Veil Media")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument(
        "--cors-origin", default="", help="Exact frontend origin allowed for a separately hosted frontend"
    )
    p.add_argument("--debug", action="store_true", help="Enable request/error diagnostics")
    p.add_argument(
        "--open", action=argparse.BooleanOptionalAction, default=False, help="Open Veil in the browser"
    )
    args = p.parse_args()
    if args.host not in {"127.0.0.1", "localhost", "::1"} and not args.cors_origin:
        raise SystemExit("Refusing a non-local bind without --cors-origin.")
    try:
        configure(SOURCE_CONFIG_FILE)
    except (OSError, ValueError) as exc:
        raise SystemExit(f"Could not load sources.json: {exc}") from exc
    for client in SOURCE_CLIENTS.values():
        client.debug = bool(args.debug)
    server = VeilServer((args.host, args.port), Handler)
    start_memory_watchdog()
    server.cors_origin = args.cors_origin.rstrip("/")
    server.debug = args.debug
    print(f"Veil Media {VERSION}")
    print(f"  UI:    http://127.0.0.1:{args.port}/")
    print(f"  Debug: {'on' if args.debug else 'off'}")
    print(f"  Sources: {', '.join(SOURCE_CLIENTS) or 'none yet (add one in the app)'}")
    print(f"  Local: {'enabled' if read_local_root() else 'disabled'}")
    print("  Stop:  Ctrl+C")
    if args.open:
        webbrowser.open(f"http://127.0.0.1:{args.port}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        stop_memory_watchdog()
        BATCHES.close()
        SOURCE_REGISTRY.close()
        server.server_close()


if __name__ == "__main__":
    main()
