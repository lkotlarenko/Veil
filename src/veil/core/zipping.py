# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Builds ZIP files for jobs. Addons decide what goes in."""

from __future__ import annotations

import errno
import re
import threading
import time
import zipfile
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import IO, Any

from veil.core.errors import Problem
from veil.core.jobs import Job
from veil.security.paths import open_regular

MAX_ITEMS = 1000
MAX_FILE_BYTES = 2 * 1024**3
MAX_LISTED_FAILURES = 50
CHUNK = 1024 * 1024
_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]+')
_WINDOWS_DEVICES = re.compile(r"(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?", re.IGNORECASE)


def safe_name(value: str, fallback: str) -> str:
    """Return a file name that works on every system."""
    cleaned = " ".join(_UNSAFE.sub("_", value).split()).strip(" .")
    stem, dot, extension = cleaned.rpartition(".")
    cleaned = f"{stem[:150]}{dot}{extension[:20]}" if stem else cleaned[:150]
    return f"_{cleaned}" if _WINDOWS_DEVICES.fullmatch(cleaned) else cleaned or fallback


def unique(folder: str, name: str, used: set[str]) -> str:
    """Return ``folder/name``, numbered if another file already has that name."""
    path = PurePosixPath(folder, name)
    candidate, number = path, 2
    while str(candidate).casefold() in used:
        candidate = path.with_name(f"{path.stem}_{number}{path.suffix}")
        number += 1
    used.add(str(candidate).casefold())
    return str(candidate)


def check_count(records: object) -> list[dict[str, Any]]:
    if not isinstance(records, list) or not 1 <= len(records) <= MAX_ITEMS:
        raise Problem(f"Choose between 1 and {MAX_ITEMS} items.")
    if not all(isinstance(record, dict) for record in records):
        raise Problem("One of the saved items is damaged.")
    return records


@dataclass
class ZipExport:
    """The ZIP file of one job. A failed file does not end the whole job."""

    job: Job
    name: str
    failures: list[dict[str, str]] = field(default_factory=list)
    failed: int = 0
    _finished: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def copy(self, read: Callable[[int], bytes], output: IO[bytes]) -> None:
        size = 0
        while chunk := read(CHUNK):
            size += len(chunk)
            if size > MAX_FILE_BYTES:
                raise Problem("The file is too large.")
            self.job.check(len(chunk))
            output.write(chunk)

    def _count(self, name: str, action: Callable[[], None]) -> None:
        self.job.check()
        message = ""
        try:
            action()
        except Problem as exc:
            message = str(exc)
        except OSError as exc:
            if exc.errno == errno.ENOSPC:
                raise
            message = "The file could not be read."
        with self._lock:
            self._finished += 1
            if message:
                self.failed += 1
                if len(self.failures) < MAX_LISTED_FAILURES:
                    self.failures.append({"name": name, "error": message})
            finished = self._finished
        self.job.progress(done=finished, current=name)

    def add_files(self, items: Sequence[tuple[str, Callable[[], Path | None]]]) -> dict[str, Any]:
        """Add files of this computer, one after another."""

        def add(archive: zipfile.ZipFile, name: str, find: Callable[[], Path | None]) -> None:
            path = find()
            if path is None:
                raise Problem("The file no longer exists.")
            file, info = open_regular(path)
            with file:
                if info.st_size > MAX_FILE_BYTES:
                    raise Problem("The file is too large.")
                entry = zipfile.ZipInfo(name, time.localtime(max(info.st_mtime, 315619200))[:6])
                with archive.open(entry, "w", force_zip64=True) as output:
                    self.copy(file.read, output)

        def fill(archive: zipfile.ZipFile) -> None:
            for name, find in items:
                self._count(name, lambda name=name, find=find: add(archive, name, find))  # type: ignore[misc]

        return self._build(len(items), fill)

    def add_downloads(
        self, items: Sequence[tuple[str, Callable[[Path], str]]], workers: int
    ) -> dict[str, Any]:
        """Download several files at the same time, then add each to the ZIP.

        A download returns the ending that its file really has.
        """
        used: set[str] = set()

        def fill(archive: zipfile.ZipFile) -> None:
            pool = ThreadPoolExecutor(min(workers, len(items)), "job-file")
            try:
                futures = {}
                for number, (name, download) in enumerate(items):
                    target = self.job.folder / f"part-{number}"
                    futures[pool.submit(download, target)] = name, target
                for future in as_completed(futures):
                    name, target = futures[future]

                    def add(name: str = name, target: Path = target, wait: Any = future.result) -> None:
                        path = PurePosixPath(name)
                        path = path.with_suffix(wait() or path.suffix)
                        archive.write(target, unique(str(path.parent), path.name, used))

                    self._count(name, add)
                    target.unlink(missing_ok=True)
            except BaseException:
                self.job.stop("Something went wrong. Please try again.")
                raise
            finally:
                pool.shutdown(wait=True, cancel_futures=True)

        return self._build(len(items), fill)

    def _build(self, total: int, fill: Callable[[zipfile.ZipFile], None]) -> dict[str, Any]:
        self.job.progress(done=0, total=total)
        unfinished = self.job.folder / "unfinished.zip"
        with zipfile.ZipFile(unfinished, "x", zipfile.ZIP_STORED, allowZip64=True) as archive:
            fill(archive)
        if self.failed == total:
            raise Problem(
                self.failures[0]["error"] if total == 1 else "None of the files could be downloaded."
            )
        unfinished.replace(self.job.folder / self.name)
        self.job.file = self.name
        return {"failed": self.failed, "failures": self.failures}


def zip_name(label: str) -> str:
    return f"{safe_name(label, 'veil')}_saved_media_{time.strftime('%Y-%m-%d_%H-%M-%S')}.zip"
