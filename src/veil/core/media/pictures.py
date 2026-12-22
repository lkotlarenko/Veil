# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Writes pictures in another size or format. The work happens in separate processes."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from veil.core.errors import Problem
from veil.core.workers import WorkerCrash, WorkerPool

SCRIPT = Path(__file__).resolve().with_name("picture_worker.py")
MEMORY = 3 * 1024**3
TIMEOUT = 180.0
MAX_RESULT = 256 * 1024**2
_PROBLEMS = {
    b"?moving": "Moving pictures cannot be changed yet.",
    b"?large": "This picture is too large for this format.",
    b"?target": "This picture cannot be made that small.",
}


def picture_workers(parallel: int, memory: int = MEMORY) -> WorkerPool:
    return WorkerPool(SCRIPT, parallel=parallel, memory=memory)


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


def write_picture(pool: WorkerPool, path: Path, options: PictureOptions) -> bytes:
    task = {
        "do": "write", "path": str(path), "format": options.format, "quality": options.quality,
        "edge": options.edge, "limit": options.limit, "details": options.keep_details,
    }  # fmt: skip
    try:
        data = pool.ask(task, timeout=TIMEOUT, limit=MAX_RESULT)
    except WorkerCrash:
        data = b""
    if not data or data[:1] == b"?":
        raise Problem(_PROBLEMS.get(data, "This picture could not be read. It may be damaged."))
    return data
