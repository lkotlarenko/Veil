# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lets people hear a few seconds with all changes before anything is made. For videos and sound."""

from __future__ import annotations

from collections.abc import Iterable

from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.job import SUCCEEDED
from veil.core.routes import Call, FileReply

HEARD = 15.0  # Seconds of the result.
SHORTEST = 0.1


def window(parts: Iterable[tuple[float, float, float]], at: float) -> list[tuple[int, float, float]]:
    """Return which parts are heard in the next seconds: their number, beginning and end.

    A part is its beginning and end in its file, and its speed. ``at`` is a time of the result.
    """
    known = list(parts)
    total = sum((end - start) / speed for start, end, speed in known)
    at = max(0.0, min(at, total - 1.0))
    found, before = [], 0.0
    for number, (start, end, speed) in enumerate(known):
        length = (end - start) / speed
        first, last = max(0.0, at - before), min(length, at + HEARD - before)
        if (last - first) * speed >= SHORTEST:
            found.append((number, start + first * speed, min(end, start + last * speed)))
        before += length
    return found or [(0, *known[0][:2])]  # Everything together is shorter than that.


def heard_file(context: AddonContext, call: Call, kind: str) -> FileReply:
    job = context.job(call.text("job", 64))
    if job is None or job.kind != kind or job.state != SUCCEEDED or not job.file:
        raise Problem("This is no longer available. Try it again.", status=404)
    return FileReply(job.folder / job.file, "audio/wav")
