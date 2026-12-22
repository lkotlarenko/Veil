# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Builds ZIP files from saved items in the background."""

from __future__ import annotations

import errno
import logging
import re
import secrets
import shutil
import threading
import time
import zipfile
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import IO, Any

from veil_media.local_media import resolve_relative
from veil_media.security.files import private_folder
from veil_media.security.outbound import OutboundError, OutboundResponse
from veil_media.security.paths import is_safe_relative, open_regular
from veil_media.security.redact import redact
from veil_media.source import SourceClient, SourceError

log = logging.getLogger("veil")

JOB_PREFIX = "job-"
KEEP_FINISHED = 6 * 3600.0
JOB_TIMEOUT = 2 * 3600.0
MAX_ITEMS = 1000
MAX_ACTIVE_JOBS = 3
MAX_FINISHED_JOBS = 32
MAX_LISTED_FAILURES = 50
MAX_FILE_BYTES = 2 * 1024**3
MAX_TOTAL_BYTES = 8 * 1024**3
MAX_SCRATCH_BYTES = 16 * 1024**3
DISK_RESERVE = 1024**3
MAX_WORKERS = 5
ATTEMPTS = 3
CHUNK = 1024 * 1024
_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]+')
_WINDOWS_DEVICES = re.compile(r"(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?", re.IGNORECASE)


class BatchError(Exception):
    """A reason to show to the user."""


class Stopped(BatchError):
    """The whole job has to end, not only the current file."""


@dataclass
class BatchJob:
    id: str
    owner: str
    mode: str
    folder: Path
    filename: str
    total: int
    started: float
    phase: str = "queued"
    completed: int = 0
    current: str = ""
    error: str | None = None
    bytes_written: int = 0
    finished: float | None = None
    failed: int = 0
    failures: list[dict[str, str]] = field(default_factory=list)
    cancelled: threading.Event = field(default_factory=threading.Event, repr=False)
    responses: set[OutboundResponse] = field(default_factory=set, repr=False)
    lock: threading.RLock = field(default_factory=threading.RLock, repr=False)

    @property
    def done(self) -> bool:
        return self.finished is not None

    @property
    def archive(self) -> Path:
        return self.folder / "download.zip"

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            return {
                "job_id": self.id,
                "mode": self.mode,
                "phase": self.phase,
                "completed": self.completed,
                "total": self.total,
                "current": self.current,
                "error": self.error,
                "bytes_written": self.bytes_written,
                "done": self.done,
                "filename": self.filename,
                "failed": self.failed,
                "failures": list(self.failures),
            }


@dataclass(frozen=True)
class _Item:
    name: str
    url: str = ""
    relative: str = ""


def _free_space(folder: Path) -> int:
    return shutil.disk_usage(folder).free


def _safe_name(value: str, fallback: str) -> str:
    """Return a file name that works on every system."""
    cleaned = " ".join(_UNSAFE.sub("_", value).split()).strip(" .")
    stem, dot, extension = cleaned.rpartition(".")
    cleaned = f"{stem[:150]}{dot}{extension[:20]}" if stem else cleaned[:150]
    return f"_{cleaned}" if _WINDOWS_DEVICES.fullmatch(cleaned) else cleaned or fallback


def _unique(folder: str, name: str, used: set[str]) -> str:
    """Return ``folder/name``, numbered if another file already has that name."""
    path = PurePosixPath(folder, name)
    candidate, number = path, 2
    while str(candidate).casefold() in used:
        candidate = path.with_name(f"{path.stem}_{number}{path.suffix}")
        number += 1
    used.add(str(candidate).casefold())
    return str(candidate)


class BatchManager:
    def __init__(
        self,
        sources: Mapping[str, SourceClient],
        scratch: Path,
        *,
        free_space: Callable[[Path], int] = _free_space,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        # Keep the live mapping: sources are loaded and changed after start-up.
        self.sources = sources
        self.root = private_folder(scratch).resolve()
        self._free_space = free_space
        self._clock = clock
        self._jobs: dict[str, BatchJob] = {}
        self._lock = threading.RLock()
        self._timer: threading.Timer | None = None
        self._closed = False
        self._remove_leftovers()

    # --- Requests from the web layer ---

    def create(self, owner: str, mode: str, records: object, local_root: Path | None) -> BatchJob:
        items = self._check_records(mode, records, local_root)
        with self._lock:
            if self._closed:
                raise ValueError("Veil is shutting down.")
            self._remove_expired()
            active = sum(not job.done for job in self._jobs.values())
            if active >= MAX_ACTIVE_JOBS:
                raise ValueError(f"{active} downloads are already running. Wait for one or cancel it.")
            self._check_space()
            job_id = secrets.token_hex(16)
            job = BatchJob(
                id=job_id,
                owner=owner,
                mode=mode,
                folder=self.root / f"{JOB_PREFIX}{job_id}",
                filename=f"{mode}_saved_media_{time.strftime('%Y-%m-%d_%H-%M-%S')}.zip",
                total=len(items),
                started=self._clock(),
            )
            job.folder.mkdir(mode=0o700)
            self._jobs[job.id] = job
        threading.Thread(target=self._run, args=(job, items, local_root), daemon=True, name="batch").start()
        return job

    def get(self, job_id: str, owner: str) -> BatchJob | None:
        with self._lock:
            self._remove_expired()
            job = self._jobs.get(job_id)
            return job if job is not None and job.owner == owner else None

    def cancel(self, job: BatchJob) -> None:
        """Stop a running job, or delete the ZIP of a finished one."""
        job.cancelled.set()
        with job.lock:
            responses = list(job.responses)
        for response in responses:
            response.abort()
        with self._lock:
            if job.done:
                self._remove(job)

    def close(self) -> None:
        """Stop everything and delete all temporary files."""
        with self._lock:
            self._closed = True
            if self._timer is not None:
                self._timer.cancel()
            jobs = list(self._jobs.values())
        for job in jobs:
            self.cancel(job)
        deadline = time.monotonic() + 5
        while any(not job.done for job in jobs) and time.monotonic() < deadline:
            time.sleep(0.02)
        with self._lock:
            for job in jobs:
                self._remove(job)

    # --- Limits and clean-up. Call these with the lock held. ---

    def _check_space(self) -> None:
        used = sum(job.bytes_written for job in self._jobs.values())
        if used > MAX_SCRATCH_BYTES - DISK_RESERVE:
            raise ValueError(
                "Finished downloads use too much space. They are deleted after 6 hours or when Veil stops."
            )
        if self._free_space(self.root) < DISK_RESERVE:
            raise ValueError("There is not enough free disk space for a download.")

    def _remove(self, job: BatchJob) -> None:
        shutil.rmtree(job.folder, ignore_errors=True)
        # Windows cannot delete a ZIP that is being sent. Then try again later.
        if not job.folder.exists():
            self._jobs.pop(job.id, None)

    def _remove_expired(self) -> None:
        now = self._clock()
        finished = sorted(
            (job for job in self._jobs.values() if job.done), key=lambda job: job.finished or 0.0
        )
        extra = len(finished) - MAX_FINISHED_JOBS
        # Failed jobs have no ZIP, so they are the first to go.
        surplus = sorted(finished, key=lambda job: job.phase == "complete")[: max(0, extra)]
        for job in finished:
            if job in surplus or now - (job.finished or 0.0) >= KEEP_FINISHED:
                self._remove(job)

    def _schedule_clean_up(self) -> None:
        """Set one timer while there are finished jobs. Without jobs nothing runs."""
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        ends = [job.finished + KEEP_FINISHED for job in self._jobs.values() if job.finished is not None]
        if ends and not self._closed:
            self._timer = threading.Timer(max(60.0, min(ends) - self._clock() + 1), self._clean_up)
            self._timer.daemon = True
            self._timer.start()

    def _clean_up(self) -> None:
        with self._lock:
            self._remove_expired()
            self._schedule_clean_up()

    def _remove_leftovers(self) -> None:
        """Delete files of an earlier run that ended without cleaning up."""
        oldest = time.time() - KEEP_FINISHED - JOB_TIMEOUT
        for folder in self.root.glob(f"{JOB_PREFIX}*"):
            try:
                if not folder.is_symlink() and folder.is_dir() and folder.stat().st_mtime < oldest:
                    shutil.rmtree(folder)
            except OSError as exc:
                log.debug("Could not delete an old download: %s", exc)

    # --- Work ---

    def _check_records(self, mode: str, records: object, local_root: Path | None) -> list[_Item]:
        """Refuse a bad request as a whole before anything is written."""
        source = self.sources.get(mode)
        if (source is None) if mode != "local" else (local_root is None):
            raise ValueError("Unknown source." if mode != "local" else "Local Files is not configured.")
        if not isinstance(records, list) or not 1 <= len(records) <= MAX_ITEMS:
            raise ValueError(f"Choose between 1 and {MAX_ITEMS} items.")
        items: list[_Item] = []
        used: set[str] = set()
        for number, record in enumerate(records, start=1):
            if not isinstance(record, dict):
                raise ValueError("Invalid saved item.")
            if source is None:
                # An unsafe path is a bad request. A deleted file is only a failed item.
                relative = record.get("relative")
                parts = str(relative).replace("\\", "/").split("/")
                names = [_safe_name(part, "media") for part in parts if part.strip(" .")]
                if not is_safe_relative(relative) or not names:
                    raise ValueError("Invalid saved path.")
                items.append(_Item(_unique("/".join(names[:-1]), names[-1], used), relative=str(relative)))
                continue
            url = record.get("url")
            if (
                not isinstance(url, str)
                or record.get("source", mode) != mode
                or not source.definition.is_allowed_media(url)
            ):
                raise ValueError("Invalid saved media address.")
            tags = record.get("search_tags")
            words = [_safe_name(str(tag), "tag")[:40] for tag in tags[:4]] if isinstance(tags, list) else []
            name = _safe_name(PurePosixPath(url.split("?", 1)[0]).name, f"media-{number:04d}")
            items.append(_Item(_unique("+".join(words) or "untagged", name, used), url=url))
        return items

    def _check(self, job: BatchJob, added: int, file_size: int) -> None:
        """Stop when a limit is reached. Called for every chunk."""
        if job.cancelled.is_set():
            raise Stopped("Cancelled.")
        if self._clock() - job.started > JOB_TIMEOUT:
            raise Stopped("The download took too long.")
        if file_size > MAX_FILE_BYTES:
            raise BatchError("The file is too large.")
        with job.lock:
            before = job.bytes_written
            job.bytes_written += added
            total = job.bytes_written
        if total > MAX_TOTAL_BYTES:
            raise Stopped("The download is larger than 8 GB. Choose fewer items.")
        if before // (32 * CHUNK) != total // (32 * CHUNK) and self._free_space(self.root) < DISK_RESERVE:
            raise Stopped("There is not enough free disk space.")

    def _copy(self, job: BatchJob, read: Callable[[int], bytes], output: IO[bytes]) -> None:
        size = 0
        while chunk := read(CHUNK):
            size += len(chunk)
            self._check(job, len(chunk), size)
            output.write(chunk)

    def _download(self, job: BatchJob, item: _Item, target: Path) -> None:
        for attempt in range(1, ATTEMPTS + 1):
            self._check(job, 0, 0)
            source = self.sources.get(job.mode)
            if source is None:
                raise Stopped("The source was removed.")
            start = 0
            try:
                with source.open_download(item.url) as response, target.open("wb") as output:
                    with job.lock:
                        job.responses.add(response)
                    try:
                        self._copy(job, response.read, output)
                        return
                    finally:
                        start = output.tell()
                        with job.lock:
                            job.responses.discard(response)
            except (SourceError, OutboundError) as exc:
                with job.lock:
                    job.bytes_written -= start
                if attempt == ATTEMPTS:
                    raise BatchError(str(exc)) from exc
                job.cancelled.wait(0.45 * attempt)

    def _add_remote(self, job: BatchJob, items: list[_Item], archive: zipfile.ZipFile) -> None:
        pool = ThreadPoolExecutor(min(MAX_WORKERS, len(items)), "batch-file")
        try:
            futures = {}
            for number, item in enumerate(items):
                target = job.folder / f"part-{number}"
                futures[pool.submit(self._download, job, item, target)] = item, target
            for future in as_completed(futures):
                item, target = futures[future]
                with _FileResult(job, item):
                    future.result()
                    archive.write(target, item.name)
                target.unlink(missing_ok=True)
        except BaseException:
            job.cancelled.set()
            with job.lock:
                responses = list(job.responses)
            for response in responses:
                response.abort()
            raise
        finally:
            pool.shutdown(wait=True, cancel_futures=True)

    def _add_local(self, job: BatchJob, items: Iterable[_Item], root: Path, archive: zipfile.ZipFile) -> None:
        for item in items:
            with _FileResult(job, item):
                path = resolve_relative(root, item.relative)
                if path is None:
                    raise BatchError("The file no longer exists.")
                file, info = open_regular(path)
                with file:
                    if info.st_size > MAX_FILE_BYTES:
                        raise BatchError("The file is too large.")
                    entry = zipfile.ZipInfo(item.name, time.localtime(max(info.st_mtime, 315619200))[:6])
                    with archive.open(entry, "w", force_zip64=True) as output:
                        self._copy(job, file.read, output)

    def _run(self, job: BatchJob, items: list[_Item], root: Path | None) -> None:
        phase, error = "complete", None
        try:
            with job.lock:
                job.phase = "downloading"
            unfinished = job.folder / "unfinished.zip"
            with zipfile.ZipFile(unfinished, "x", zipfile.ZIP_STORED, allowZip64=True) as archive:
                if root is not None and job.mode == "local":
                    self._add_local(job, items, root, archive)
                else:
                    self._add_remote(job, items, archive)
            self._check(job, 0, 0)
            if job.failed == job.total:
                raise BatchError(
                    job.failures[0]["error"] if job.total == 1 else "None of the files could be downloaded."
                )
            unfinished.replace(job.archive)
        except BatchError as exc:
            phase, error = "cancelled" if str(exc) == "Cancelled." else "error", redact(exc)
        except Exception:
            log.exception("A batch download failed")
            phase, error = "error", "The download failed."
        if error is not None:
            shutil.rmtree(job.folder, ignore_errors=True)
        with self._lock:
            with job.lock:
                job.phase, job.error, job.current = phase, error, ""
                if error is not None:
                    job.bytes_written = 0
                job.finished = self._clock()
            self._remove_expired()
            self._schedule_clean_up()


class _FileResult:
    """Counts one file. A failed file does not end the whole job."""

    def __init__(self, job: BatchJob, item: _Item) -> None:
        self._job = job
        self._item = item

    def __enter__(self) -> None:
        with self._job.lock:
            self._job.current = self._item.name

    def __exit__(self, kind: object, error: BaseException | None, trace: object) -> bool:
        if isinstance(error, OSError) and error.errno == errno.ENOSPC:
            raise Stopped("There is not enough free disk space.") from error
        if error is not None and (isinstance(error, Stopped) or not isinstance(error, (BatchError, OSError))):
            return False
        with self._job.lock:
            self._job.completed += 1
            if error is not None:
                self._job.failed += 1
                if len(self._job.failures) < MAX_LISTED_FAILURES:
                    message = (
                        redact(error) if isinstance(error, BatchError) else "The file could not be read."
                    )
                    self._job.failures.append({"name": self._item.name, "error": message})
        return True
