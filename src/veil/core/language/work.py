# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The download of a language model, as work that survives a restart of Veil. Nothing else is loaded to know about it."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from veil.core.job import Job, JobHandler

if TYPE_CHECKING:
    from veil.core.language.shelf import Shelf

RESTS = ("0", "1", "5", "15", "60")  # Minutes for which a model stays ready after an answer.
OWNER, KIND = "veil", "models"  # The work belongs to Veil itself.
TIMEOUT = 48 * 3600.0  # A large model takes a day on a slow line.
MAX_BYTES = 500 * 1024**3


def handler(shelf: Callable[[], Shelf]) -> JobHandler:
    def run(job: Job, params: dict[str, Any]) -> dict[str, Any]:
        return shelf().download(job, params)

    return JobHandler(run=run, keep=3600.0, timeout=TIMEOUT, max_bytes=MAX_BYTES, resume=True)
