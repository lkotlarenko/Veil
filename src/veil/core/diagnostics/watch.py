# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Connects the history of faults with everything that can go wrong, when Veil starts."""

from __future__ import annotations

import logging
from collections.abc import Iterable

from veil.core.diagnostics.crash import Crash
from veil.core.diagnostics.faults import FaultBook, Listener
from veil.core.job import FAILED, Job
from veil.core.jobs import JobEngine
from veil.core.updates import KIND, OWNER, Updates


def watch_faults(book: FaultBook, crashes: Iterable[Crash], updates: Updates, jobs: JobEngine) -> Listener:
    """From now on, the owner can read later what goes wrong. The listener hears what Veil writes down about itself."""
    book.take_crashes(crashes)
    notice = updates.public()["notice"]
    if notice.get("kind") == "failed":
        book.soon("undone", detail=notice["version"], mark=f"update/{notice['version']}")

    def ended(job: Job, seconds: float) -> None:
        if job.addon == OWNER and job.kind == KIND and job.state == FAILED:
            book.soon("update")

    jobs.on_end.append(ended)
    listener = Listener(book)
    logging.getLogger("veil").addHandler(listener)
    return listener
