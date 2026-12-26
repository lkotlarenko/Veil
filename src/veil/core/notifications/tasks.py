# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tells about jobs that took so long that nobody is likely to wait in front of them."""

from __future__ import annotations

from collections.abc import Callable

from veil.core.i18n import N, t
from veil.core.job import FAILED, Job
from veil.core.notifications.center import Sender
from veil.core.notifications.notes import Note, Topic

LONG = 60.0  # Seconds. Shorter jobs end while somebody still looks.
TOPIC = Topic("tasks", N("Long tasks"), N("When something that took longer than a minute is finished or did not work, such as an export."), usual=False)  # fmt: skip


class TaskNews:
    """Listens to the job engine. ``place_of`` returns the name of whoever ran a job, and where its page is. ``hides`` tells
    whether this name is nobody else's business."""

    def __init__(
        self, sender: Sender, place_of: Callable[[str], tuple[str, str]], hides: Callable[[str], bool]
    ) -> None:
        self._sender = sender
        self._hides = hides
        self._place_of = place_of

    def __call__(self, job: Job, seconds: float) -> None:
        if seconds < LONG or job.told:
            return
        failed = job.state == FAILED
        name, path = self._place_of(job.addon)
        what = f"{job.title}. {job.error}" if failed else job.title
        if self._hides(job.addon):
            name, what = "", f"{name}: {what}"
        self._sender.notify(
            Note(TOPIC.id, t("A task did not work") if failed else t("A task is finished"), name, what,
                 path, f"job:{job.id}", told=failed or bool(job.file))
        )  # fmt: skip
