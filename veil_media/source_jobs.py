# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Adds new sources in the background, because checking a site takes a while."""

from __future__ import annotations

import logging
import secrets
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from veil_media.config import ConfigStore
from veil_media.security.redact import redact
from veil_media.source import SourceRegistry

log = logging.getLogger("veil")

MAX_URLS = 32
MAX_ACTIVE_JOBS = 4
WORKERS = 3
KEEP_FINISHED = 900.0
SITE_TIMEOUT = 120.0

Discover = Callable[[str, Callable[[str], None]], dict[str, Any]]


@dataclass
class SourceAddJob:
    id: str
    owner: str
    results: list[dict[str, Any]]
    added: int = 0
    done: bool = False
    updated: float = field(default_factory=time.monotonic)


class SourceAddJobs:
    def __init__(self, config: ConfigStore, registry: SourceRegistry, discover: Discover) -> None:
        self._config = config
        self._registry = registry
        self._discover = discover
        self._lock = threading.RLock()
        self._saving = threading.Lock()
        self._jobs: dict[str, SourceAddJob] = {}

    def start(self, owner: str, urls: list[str]) -> str:
        if not urls or len(urls) > MAX_URLS:
            raise ValueError(f"Provide between 1 and {MAX_URLS} booru URLs")
        now = time.monotonic()
        with self._lock:
            for job in list(self._jobs.values()):
                if job.done and now - job.updated > KEEP_FINISHED:
                    del self._jobs[job.id]
            if sum(not job.done for job in self._jobs.values()) >= MAX_ACTIVE_JOBS:
                raise ValueError("Too many source additions are already in progress. Try again shortly.")
            results = [{"url": url, "status": "queued", "message": "Waiting to validate…"} for url in urls]
            job = SourceAddJob(secrets.token_urlsafe(18), owner, results)
            self._jobs[job.id] = job
        threading.Thread(target=self._run, args=(job,), name="source-add", daemon=True).start()
        return job.id

    def snapshot(self, job_id: str, owner: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.owner != owner:
                return None
            results = [dict(result) for result in job.results]
            return {
                "ok": True,
                "job_id": job.id,
                "done": job.done,
                "completed": sum(result["status"] in {"valid", "failed"} for result in results),
                "total": len(results),
                "added": job.added,
                "results": results,
                "sources": self._registry.public_sources(),
            }

    def _run(self, job: SourceAddJob) -> None:
        try:
            with ThreadPoolExecutor(min(WORKERS, len(job.results)), "source-add") as pool:
                list(pool.map(lambda index: self._add(job, index), range(len(job.results))))
        finally:
            with self._lock:
                job.done = True
                job.updated = time.monotonic()

    def _update(self, job: SourceAddJob, index: int, **changes: Any) -> None:
        with self._lock:
            job.results[index].update(changes)

    def _add(self, job: SourceAddJob, index: int) -> None:
        deadline = time.monotonic() + SITE_TIMEOUT

        def progress(message: str) -> None:
            if time.monotonic() > deadline:
                raise ValueError("The site took too long.")
            self._update(job, index, status="validating", message=message)

        try:
            progress("Checking listing…")
            source_id, alias = self._save(self._discover(job.results[index]["url"], progress))
        except (ValueError, OSError) as exc:
            self._update(job, index, status="failed", message=redact(exc))
            return
        except Exception:
            log.exception("Adding a source failed")
            self._update(job, index, status="failed", message="Unexpected validation error.")
            return
        with self._lock:
            job.added += 1
        self._update(job, index, status="valid", id=source_id, alias=alias, message=f"Added as {source_id}")

    def _save(self, found: dict[str, Any]) -> tuple[str, str]:
        """Store a checked source under a free id and name."""
        with self._saving:
            existing = self._registry.definitions
            names = {name for definition in existing.values() for name in definition.aliases}
            stored = {str(key).lower() for key in self._config.load()}
            source_id, number = found["key"][:32], 2
            while source_id in stored:
                source_id = f"{found['key'][: 31 - len(str(number))]}-{number}"
                number += 1
            alias, number = found["alias"][:80], 2
            while alias.casefold() in names:
                alias = f"{found['alias'][: 79 - len(str(number))]} {number}"
                number += 1
            entry = {
                "alias": alias,
                "source_url": found["source_url"],
                "source_img_path": found["source_img_path"],
            }
            self._config.update(
                lambda raw: {**raw, source_id: entry},
                lambda: self._registry.reload_from_config(self._config.path),
            )
            return source_id, alias
