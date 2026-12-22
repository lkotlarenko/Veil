# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import re
import secrets
import shutil
import tempfile
import threading
import time
import zipfile
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any

from .local_media import resolve_relative
from .source import SourceClient, SourceError

SCRATCH_ROOT = Path(tempfile.gettempdir()) / "veil-media-batches"
JOB_PREFIX = "job-"
JOB_TTL_SECONDS = 6 * 60 * 60
MAX_ITEMS = 1000
MAX_FILE_BYTES = 2 * 1024 * 1024 * 1024
MAX_TOTAL_BYTES = 8 * 1024 * 1024 * 1024
MAX_WORKERS = 5
_FILENAME_RE = re.compile(r"[^A-Za-z0-9._ -]+")


@dataclass
class BatchJob:
    job_id: str
    owner_client: str
    mode: str
    created_at: float
    path: Path
    filename: str
    total: int
    phase: str = "queued"
    completed: int = 0
    current: str = ""
    error: str | None = None
    bytes_written: int = 0
    done: bool = False
    lock: threading.RLock = field(default_factory=threading.RLock, repr=False)

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            return {
                "job_id": self.job_id,
                "mode": self.mode,
                "phase": self.phase,
                "completed": self.completed,
                "total": self.total,
                "current": self.current,
                "error": self.error,
                "bytes_written": self.bytes_written,
                "done": self.done,
                "filename": self.filename,
            }


class BatchManager:
    """Bounded server-side batch builder with owner-scoped jobs and safe cleanup."""

    def __init__(self, sources: Mapping[str, SourceClient], *, scratch_root: Path = SCRATCH_ROOT) -> None:
        # Keep the live mapping: sources are loaded and changed after start-up.
        self.sources = sources
        self.root = scratch_root.resolve()
        self.root.mkdir(parents=True, mode=0o700, exist_ok=True)
        self._jobs: dict[str, BatchJob] = {}
        self._lock = threading.RLock()
        self._download_slots = threading.BoundedSemaphore(MAX_WORKERS)
        self._cleanup_stop = threading.Event()
        self._cleanup_thread = threading.Thread(target=self._cleanup_loop, daemon=True, name="batch-cleanup")
        self.purge_expired()
        self._cleanup_thread.start()

    def _cleanup_loop(self) -> None:
        while not self._cleanup_stop.wait(600):
            self.purge_expired()

    def close(self) -> None:
        """Stop the background cleanup worker and remove finished jobs."""
        self._cleanup_stop.set()
        thread = self._cleanup_thread
        if thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=1.0)
        self.purge_expired()

    def _safe_child(self, path: Path) -> bool:
        try:
            resolved = path.resolve()
        except OSError:
            return False
        return resolved.parent == self.root and resolved.name.startswith(JOB_PREFIX)

    @staticmethod
    def _safe_name(value: str, fallback: str = "media") -> str:
        cleaned = _FILENAME_RE.sub("_", str(value or "")).strip(" ._")
        cleaned = re.sub(r"\s+", " ", cleaned)
        return cleaned[:180] or fallback

    @classmethod
    def _safe_relpath(cls, value: str, fallback: str = "media") -> str:
        parts = []
        for part in str(value or "").replace("\\", "/").split("/"):
            if part in ("", ".", ".."):
                continue
            parts.append(cls._safe_name(part, "media"))
        return "/".join(parts) or fallback

    def _new_job_dir(self, job_id: str) -> Path:
        path = (self.root / f"{JOB_PREFIX}{job_id}").resolve()
        if not self._safe_child(path):
            raise RuntimeError("Unsafe batch path")
        path.mkdir(mode=0o700)
        return path

    def _register(self, job: BatchJob) -> None:
        with self._lock:
            if len(self._jobs) >= 16:
                raise RuntimeError("Too many batch downloads are active.")
            self._jobs[job.job_id] = job

    def _remove_job(self, job_id: str) -> None:
        with self._lock:
            self._jobs.pop(job_id, None)

    def purge_expired(self) -> None:
        now = time.time()
        try:
            entries = list(self.root.iterdir())
        except OSError:
            return
        for entry in entries:
            if not entry.name.startswith(JOB_PREFIX) or not entry.is_dir():
                continue
            with self._lock:
                active = entry.name.removeprefix(JOB_PREFIX) in self._jobs
            if active:
                continue
            try:
                age = now - entry.stat().st_mtime
                if age >= JOB_TTL_SECONDS and self._safe_child(entry):
                    shutil.rmtree(entry)
            except OSError:
                continue

    def create(
        self, *, owner_client: str, mode: str, records: list[dict[str, Any]], local_root: Path | None
    ) -> BatchJob:
        if mode != "local" and mode not in self.sources:
            raise ValueError("Invalid batch source.")
        if not isinstance(records, list) or not records or len(records) > MAX_ITEMS:
            raise ValueError(f"records must contain 1-{MAX_ITEMS} items")
        job_id = secrets.token_urlsafe(18).replace("-", "_")
        directory = self._new_job_dir(job_id)
        job = BatchJob(
            job_id=job_id,
            owner_client=owner_client,
            mode=mode,
            created_at=time.time(),
            path=directory,
            filename=f"{mode}_saved_media_{time.strftime('%Y-%m-%d_%H-%M-%S')}.zip",
            total=len(records),
        )
        try:
            self._register(job)
        except Exception:
            shutil.rmtree(directory, ignore_errors=True)
            raise
        threading.Thread(
            target=self._run, args=(job, records, local_root), daemon=True, name=f"batch-{job_id}"
        ).start()
        return job

    def get_for_client(self, job_id: str, owner_client: str) -> BatchJob | None:
        with self._lock:
            job = self._jobs.get(job_id)
        if job is None or job.owner_client != owner_client:
            return None
        return job

    def _update(
        self,
        job: BatchJob,
        *,
        phase: str | None = None,
        completed: int | None = None,
        current: str | None = None,
    ) -> None:
        with job.lock:
            if phase is not None:
                job.phase = phase
            if completed is not None:
                job.completed = completed
            if current is not None:
                job.current = current

    def _unique_archive_path(self, base_dir: Path, relative: str, used: set[str]) -> str:
        safe = self._safe_relpath(relative)
        candidate = safe
        stem = Path(safe).stem
        suffix = Path(safe).suffix
        i = 2
        while candidate in used:
            candidate = f"{stem}_{i}{suffix}"
            i += 1
        used.add(candidate)
        return candidate

    def _stream_remote_to_file(self, job: BatchJob, source_id: str, url: str, output: Path) -> int:
        source = self.sources.get(source_id)
        if source is None or not source.definition.is_allowed_media(url):
            raise SourceError("Remote media URL is not allowed.")
        response = source.open_download(url)
        total = 0
        try:
            with output.open("wb") as fh:
                while True:
                    chunk = response.read(4 * 1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    with job.lock:
                        if job.bytes_written + len(chunk) > MAX_TOTAL_BYTES:
                            raise SourceError("The batch exceeds the total size limit.")
                        job.bytes_written += len(chunk)
                    if total > MAX_FILE_BYTES:
                        raise SourceError("A saved file exceeds the batch size limit.")
                    fh.write(chunk)
        finally:
            response.close()
        return total

    def _copy_local(self, job: BatchJob, root: Path, relative: str, output: Path) -> int:
        candidate = resolve_relative(root, relative)
        if candidate is None or not candidate.is_file():
            raise ValueError("A local saved file is no longer available.")
        total = 0
        with candidate.open("rb") as src, output.open("wb") as dst:
            while True:
                chunk = src.read(4 * 1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                with job.lock:
                    if job.bytes_written + len(chunk) > MAX_TOTAL_BYTES:
                        raise ValueError("The batch exceeds the total size limit.")
                    job.bytes_written += len(chunk)
                if total > MAX_FILE_BYTES:
                    raise ValueError("A local saved file exceeds the batch size limit.")
                dst.write(chunk)
        return total

    def _run(self, job: BatchJob, records: list[dict[str, Any]], local_root: Path | None) -> None:
        used_names: set[str] = set()
        downloaded_dir = job.path / "media"
        downloaded_dir.mkdir(mode=0o700)
        total_bytes = 0
        prepared: list[tuple[dict[str, Any], Path, str]] = []
        try:
            for idx, record in enumerate(records, start=1):
                if not isinstance(record, dict):
                    raise ValueError("Invalid saved media record.")
                if job.mode == "local":
                    relative = record.get("relative")
                    if not isinstance(relative, str) or not relative:
                        raise ValueError("Invalid local saved path.")
                    archive_name = self._unique_archive_path(downloaded_dir, relative, used_names)
                    source = f"local/{archive_name}"
                    output = downloaded_dir / archive_name
                    output.parent.mkdir(parents=True, exist_ok=True)
                    prepared.append((record, output, source))
                else:
                    url = record.get("url")
                    source_id = str(record.get("source") or job.mode)
                    client = self.sources.get(source_id)
                    if (
                        not isinstance(url, str)
                        or client is None
                        or not client.definition.is_allowed_media(url)
                    ):
                        raise ValueError("Invalid saved remote media URL.")
                    if source_id != job.mode:
                        raise ValueError("Saved media source does not match the batch source.")
                    tags = record.get("search_tags") or []
                    if not isinstance(tags, list):
                        tags = []
                    group = "+".join(self._safe_name(str(x), "tag") for x in tags[:12]) or "untagged"
                    filename = self._safe_name(Path(url.split("?", 1)[0]).name, f"media-{idx:04d}")
                    archive_name = self._unique_archive_path(
                        downloaded_dir, f"{group}/{filename}", used_names
                    )
                    source = f"online/{archive_name}"
                    output = downloaded_dir / archive_name
                    output.parent.mkdir(parents=True, exist_ok=True)
                    prepared.append((record, output, source))

            def fetch_one(entry: tuple[dict[str, Any], Path, str]) -> int:
                record, output, source = entry
                with job.lock:
                    job.current = source
                    job.phase = "downloading"
                acquired = self._download_slots.acquire(timeout=300)
                if not acquired:
                    raise TimeoutError("Timed out waiting for a batch transfer slot.")
                try:
                    last_error: Exception | None = None
                    for attempt in range(1, 4):
                        try:
                            output.unlink(missing_ok=True)
                            if job.mode == "local":
                                relative = str(record.get("relative"))
                                if not isinstance(local_root, Path):
                                    raise ValueError("Local directory is unavailable.")
                                return self._copy_local(job, local_root, relative, output)
                            return self._stream_remote_to_file(job, job.mode, str(record.get("url")), output)
                        except (SourceError, TimeoutError, OSError) as exc:
                            last_error = exc
                            if attempt < 3:
                                time.sleep(0.45 * attempt)
                    raise last_error or RuntimeError("Media transfer failed.")
                finally:
                    self._download_slots.release()

            completed = 0
            with ThreadPoolExecutor(
                max_workers=min(MAX_WORKERS, max(1, len(prepared))),
                thread_name_prefix=f"batch-{job.job_id[:8]}",
            ) as pool:
                futures = [pool.submit(fetch_one, entry) for entry in prepared]
                for future in as_completed(futures):
                    bytes_written = future.result()
                    completed += 1
                    total_bytes += bytes_written
                    self._update(job, phase="downloading", completed=completed, current="")

            zip_path = job.path / job.filename
            self._update(job, phase="zipping", completed=job.total, current=job.filename)
            with zipfile.ZipFile(
                zip_path, mode="w", compression=zipfile.ZIP_STORED, allowZip64=True
            ) as archive:
                for file_path in sorted(downloaded_dir.rglob("*")):
                    if file_path.is_file():
                        rel = file_path.relative_to(downloaded_dir).as_posix()
                        archive.write(file_path, arcname=rel)
            shutil.rmtree(downloaded_dir, ignore_errors=True)
            with job.lock:
                job.phase = "complete"
                job.done = True
                job.current = job.filename
        except Exception as exc:
            with job.lock:
                job.phase = "error"
                job.error = str(exc) or "Batch download failed."
                job.done = True
            shutil.rmtree(job.path, ignore_errors=True)

    def stream(self, job: BatchJob, handler: BaseHTTPRequestHandler) -> None:
        with job.lock:
            if not job.done or job.phase != "complete":
                raise RuntimeError("Batch is not ready.")
            archive_path = (job.path / job.filename).resolve()
            if (
                not self._safe_child(job.path)
                or archive_path.parent != job.path
                or not archive_path.is_file()
            ):
                raise RuntimeError("Batch archive is unavailable.")
            filename = job.filename
        try:
            size = archive_path.stat().st_size
            handler.send_response(200)
            handler.send_header("Content-Type", "application/zip")
            handler.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            handler.send_header("Content-Length", str(size))
            handler.send_header("Cache-Control", "private, no-store")
            handler.send_header("X-Content-Type-Options", "nosniff")
            handler.end_headers()
            with archive_path.open("rb") as fh:
                while True:
                    chunk = fh.read(1024 * 1024)
                    if not chunk:
                        break
                    handler.wfile.write(chunk)
        finally:
            self.cleanup(job)

    def cleanup(self, job: BatchJob) -> None:
        try:
            if self._safe_child(job.path):
                shutil.rmtree(job.path)
        finally:
            self._remove_job(job.job_id)


def create_manager(sources: Mapping[str, SourceClient]) -> BatchManager:
    """Create a batch manager for the configured remote source clients."""
    return BatchManager(sources)
