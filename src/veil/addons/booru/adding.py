# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The job that checks new sites and adds them as sources."""

from __future__ import annotations

import logging
import secrets
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from veil.addons.booru.definition import SourceError
from veil.addons.booru.keyed import asks_for_key
from veil.addons.booru.polite import Busy, NeedsKey
from veil.addons.booru.sources import SourceStore
from veil.core.errors import Problem
from veil.core.i18n import N, in_this_language, t
from veil.core.job import Job, JobHandler, Stopped

log = logging.getLogger("veil")

MAX_URLS = 32
WORKERS = 3
MAX_WAITING = 8
SITE_TIMEOUT = 120.0
NO_KEY = N(
    "This site only answers to somebody with an account. Enter your user ID and API key below, then try again."
)

Discover = Callable[[str, Callable[[str], None]], dict[str, Any]]


def clean_urls(value: object) -> list[str]:
    lines = value.replace(";", "\n").splitlines() if isinstance(value, str) else value
    if not isinstance(lines, list):
        raise Problem("Enter one address per line.")
    urls = list(dict.fromkeys(str(line).strip()[:2000] for line in lines if str(line).strip()))
    if not 1 <= len(urls) <= MAX_URLS:
        raise Problem(t("Enter between 1 and {most} addresses.", most=MAX_URLS))
    return urls


class Access:
    """Access data for jobs that run now. A job writes down what it was asked for, so it only gets a ticket."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._waiting: dict[str, tuple[str, str]] = {}

    def give(self, user_id: str, api_key: str) -> str:
        ticket = secrets.token_hex(16)
        with self._lock:
            while len(self._waiting) >= MAX_WAITING:
                self._waiting.pop(next(iter(self._waiting)))
            self._waiting[ticket] = user_id, api_key
        return ticket

    def take(self, ticket: str) -> tuple[str, str]:
        with self._lock:
            found = self._waiting.pop(ticket, None)
        if found is None:  # Veil was started again in between.
            raise Problem("Enter the API key once more.")
        return found


def key_handler(store: SourceStore, access: Access) -> JobHandler:
    def run(job: Job, params: dict[str, Any]) -> dict[str, Any]:
        job.told = True  # The form waits for it.
        store.try_key(params["id"], *access.take(params["ticket"]))
        return {}

    return JobHandler(run=run, parallel=2, timeout=60.0, keep=300.0)


def test_handler(store: SourceStore) -> JobHandler:
    def run(job: Job, params: dict[str, Any]) -> dict[str, Any]:
        job.told = True

        def progress(message: str) -> None:
            job.progress(current=message)

        return {"message": store.test(params["id"], progress)}

    return JobHandler(run=run, parallel=2, timeout=90.0, keep=300.0)


def add_handler(store: SourceStore, discover: Discover, access: Access) -> JobHandler:
    def run(job: Job, params: dict[str, Any]) -> dict[str, Any]:
        urls = [str(url) for url in params["urls"]]
        lock = threading.Lock()
        results: list[dict[str, Any]] = [
            {"url": url, "status": "queued", "message": t("Waiting…")} for url in urls
        ]

        def update(index: int, **changes: Any) -> None:
            with lock:
                results[index].update(changes)
                done = sum(result["status"] in {"valid", "failed"} for result in results)
                job.result = {
                    "added": sum(result["status"] == "valid" for result in results),
                    "results": [dict(result) for result in results],
                }
            job.progress(done=done, total=len(urls))

        def add(index: int) -> None:
            deadline = time.monotonic() + SITE_TIMEOUT

            def progress(message: str) -> None:
                job.check()
                if time.monotonic() > deadline:
                    raise Problem("The site took too long.")
                update(index, status="validating", message=message)

            try:
                progress(N("Checking the site…"))
                key = access.take(params["ticket"]) if params.get("ticket") else None
                try:
                    found = discover(urls[index], progress)
                except (Stopped, Busy):
                    raise
                except Problem as exc:
                    # Many sites with keys show nothing at all to a program without one.
                    if key is None:
                        if isinstance(exc, SourceError) and asks_for_key(store.outbound, urls[index]):
                            raise NeedsKey(NO_KEY) from exc
                        raise
                    source, key = store.add_with_key(urls[index], *key, progress), None
                else:
                    source = store.add_found(found)
                message = t("Added {alias}", alias=source.alias)
                if key is not None:
                    progress(N("Checking the key…"))
                    try:
                        store.try_key(source.id, *key)
                    except Problem as exc:
                        message = t(
                            "Added {alias}, but without the key. {why}", alias=source.alias, why=str(exc)
                        )
            except Stopped:
                raise
            except Problem as exc:
                update(index, status="failed", message=str(exc), needs_key=isinstance(exc, NeedsKey))
            except Exception:
                log.exception("Adding a source failed")
                update(index, status="failed", message="Something went wrong. Please try again.")
            else:
                update(
                    index,
                    status="valid",
                    id=source.id,
                    alias=source.alias,
                    message=message,
                )

        with ThreadPoolExecutor(min(WORKERS, len(urls)), "source-add") as pool:
            list(pool.map(in_this_language(add), range(len(urls))))
        return job.result

    return JobHandler(run=run, parallel=2, timeout=MAX_URLS * SITE_TIMEOUT / WORKERS, keep=900.0)
