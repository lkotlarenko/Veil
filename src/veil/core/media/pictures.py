# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Writes pictures in another size or format. The work happens in separate processes."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

from veil.core.errors import Problem
from veil.core.i18n import N
from veil.core.jobs import Job
from veil.core.workers import WorkerCrash, WorkerPool

MAX_ANSWER = (
    256 * 1024**2
)  # The same as in picture_worker.py. Importing that would load the image library here.
SCRIPT = Path(__file__).resolve().with_name("picture_worker.py")
MEMORY = 3 * 1024**3
TIMEOUT = 180.0
_PROBLEMS = {
    b"?moving": N("Moving pictures cannot be changed here."),
    b"?large": N("This picture is too large for this format."),
    b"?target": N("This picture cannot be made that small."),
}


@dataclass(frozen=True)
class PictureFormat:
    name: str
    help: str
    quality: int


# What Veil writes. The keys are the endings.
PICTURE_FORMATS = {
    "jpg": PictureFormat("JPG", N("Opens everywhere. The best choice for photos."), 92),
    "png": PictureFormat(
        "PNG", N("Keeps every detail and see-through parts. Good for drawings and screenshots."), 100
    ),
    "webp": PictureFormat("WebP", N("Smaller than JPG, and can be see-through. Opens in every browser."), 88),
    "avif": PictureFormat("AVIF", N("The smallest files. For new browsers and phones."), 70),
}


def picture_workers(parallel: int, memory: int = MEMORY, script: Path = SCRIPT) -> WorkerPool:
    return WorkerPool(script, parallel=parallel, memory=memory)


@dataclass(frozen=True)
class PictureOptions:
    """``format`` is a key of FORMATS in the worker. ``edge`` limits the longer side, 0 keeps it.

    With ``limit``, the quality goes down until the file has at most so many bytes.
    """

    format: str
    quality: int
    edge: int = 0
    limit: int = 0
    keep_details: bool = True
    square: bool = False  # Only the middle of it.


def ask_for_picture(
    pool: WorkerPool,
    task: dict[str, Any],
    job: Job | None = None,
    timeout: float = TIMEOUT,
    problems: Mapping[bytes, str] = MappingProxyType({}),
    hear: Callable[[float], None] | None = None,
) -> bytes:
    """Return what a helper made, or explain why it could not. Stopping the job stops the helper.

    ``hear`` learns how much is done, if the helper says so.
    """
    try:
        if job is None:
            data = pool.ask(task, timeout=timeout, limit=MAX_ANSWER, hear=hear)
        else:
            data = pool.ask(task, timeout=timeout, limit=MAX_ANSWER, on_stop=job.on_stop, hear=hear)
    except WorkerCrash:
        data = b""
    if job is not None:
        job.check()
    if not data or data[:1] == b"?":
        raise Problem(
            {**_PROBLEMS, **problems}.get(data, "This picture could not be read. It may be damaged.")
        )
    return data


def write_picture(pool: WorkerPool, path: Path, options: PictureOptions, job: Job | None = None) -> bytes:
    task = {
        "do": "write", "path": str(path), "format": options.format, "quality": options.quality,
        "edge": options.edge, "limit": options.limit, "details": options.keep_details, "square": options.square,
    }  # fmt: skip
    return ask_for_picture(pool, task, job)
