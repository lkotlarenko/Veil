# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Work on many files in one job. One bad file does not end the others."""

from __future__ import annotations

import errno
import threading
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import IO, Any

from veil.core.errors import Problem
from veil.core.i18n import in_this_language, t
from veil.core.jobs import Job

MAX_FILE_BYTES = 2 * 1024**3
MAX_LISTED_FAILURES = 50
CHUNK = 1024 * 1024


@dataclass
class Batch:
    job: Job
    failures: list[dict[str, str]] = field(default_factory=list, kw_only=True)
    failed: int = field(default=0, kw_only=True)
    _finished: int = field(default=0, kw_only=True)
    _lock: threading.Lock = field(default_factory=threading.Lock, kw_only=True)

    def copy(self, read: Callable[[int], bytes], output: IO[bytes]) -> None:
        size = 0
        while chunk := read(CHUNK):
            size += len(chunk)
            if size > MAX_FILE_BYTES:
                raise Problem("The file is too large.")
            self.job.check(len(chunk))
            output.write(chunk)
        self.job.check()  # Nothing is finished once the job has to stop.

    def count(self, name: str, action: Callable[[], object]) -> None:
        """Do one part of the work, and note if it fails."""
        self.job.check()
        message = ""
        try:
            action()
        except Problem as exc:
            message = str(exc)
        except OSError as exc:
            if exc.errno == errno.ENOSPC:
                raise
            message = t("The file could not be read or written.")
        with self._lock:
            self._finished += 1
            if message:
                self.failed += 1
                if len(self.failures) < MAX_LISTED_FAILURES:
                    self.failures.append({"name": name, "error": message})
            finished = self._finished
        self.job.progress(done=finished, current=name)

    def run_all(self, items: Sequence[tuple[str, Callable[[], object]]], workers: int) -> None:
        """Do several parts at the same time."""
        pool = ThreadPoolExecutor(min(workers, len(items)), "job-file")
        try:
            for done in [pool.submit(in_this_language(self.count), name, action) for name, action in items]:
                done.result()
        except BaseException:
            self.job.stop("Something went wrong. Please try again.")
            raise
        finally:
            pool.shutdown(wait=True, cancel_futures=True)

    def result(self) -> dict[str, Any]:
        return {"failed": self.failed, "failures": self.failures}
