# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The job that checks new sites and adds them as sources."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from veil.addons.booru.sources import SourceStore
from veil.core.errors import Problem
from veil.core.i18n import N, in_this_language, t
from veil.core.jobs import Job, JobHandler, Stopped

log = logging.getLogger("veil")

MAX_URLS = 32
WORKERS = 3
SITE_TIMEOUT = 120.0

Discover = Callable[[str, Callable[[str], None]], dict[str, Any]]


def clean_urls(value: object) -> list[str]:
    lines = value.replace(";", "\n").splitlines() if isinstance(value, str) else value
    if not isinstance(lines, list):
        raise Problem("Enter one address per line.")
    urls = list(dict.fromkeys(str(line).strip()[:2000] for line in lines if str(line).strip()))
    if not 1 <= len(urls) <= MAX_URLS:
        raise Problem(t("Enter between 1 and {most} addresses.", most=MAX_URLS))
    return urls


def add_handler(store: SourceStore, discover: Discover) -> JobHandler:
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
                source = store.add_found(discover(urls[index], progress))
            except Stopped:
                raise
            except Problem as exc:
                update(index, status="failed", message=str(exc))
            except Exception:
                log.exception("Adding a source failed")
                update(index, status="failed", message="Something went wrong. Please try again.")
            else:
                update(
                    index,
                    status="valid",
                    id=source.id,
                    alias=source.alias,
                    message=t("Added {alias}", alias=source.alias),
                )

        with ThreadPoolExecutor(min(WORKERS, len(urls)), "source-add") as pool:
            list(pool.map(in_this_language(add), range(len(urls))))
        return job.result

    return JobHandler(run=run, parallel=2, timeout=MAX_URLS * SITE_TIMEOUT / WORKERS, keep=900.0)
