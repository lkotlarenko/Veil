# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import time
import zipfile
from pathlib import Path

from veil_media.batch_download import BatchJob, BatchManager
from veil_media.source import SourceClient


def finish(job: BatchJob) -> None:
    deadline = time.monotonic() + 10
    while not job.done:
        assert time.monotonic() < deadline
        time.sleep(0.01)


def test_local_files_are_zipped(tmp_path: Path) -> None:
    media = tmp_path / "media"
    media.mkdir()
    (media / "a.jpg").write_bytes(b"first")
    (media / "b.jpg").write_bytes(b"second")
    manager = BatchManager({}, scratch_root=tmp_path / "scratch")
    try:
        records = [{"relative": "a.jpg"}, {"relative": "b.jpg"}]
        job = manager.create(owner_client="me", mode="local", records=records, local_root=media)
        finish(job)
        assert job.phase == "complete", job.error
        with zipfile.ZipFile(job.path / job.filename) as archive:
            assert {name: archive.read(name) for name in archive.namelist()} == {
                "a.jpg": b"first",
                "b.jpg": b"second",
            }
        assert manager.get_for_client(job.job_id, "someone-else") is None
    finally:
        manager.close()


def test_a_path_outside_the_folder_fails(tmp_path: Path) -> None:
    (tmp_path / "media").mkdir()
    (tmp_path / "outside.jpg").write_bytes(b"x")
    manager = BatchManager({}, scratch_root=tmp_path / "scratch")
    try:
        job = manager.create(
            owner_client="me",
            mode="local",
            records=[{"relative": "../outside.jpg"}],
            local_root=tmp_path / "media",
        )
        finish(job)
        assert job.phase == "error"
    finally:
        manager.close()


def test_sources_loaded_after_start_are_available(tmp_path: Path) -> None:
    sources: dict[str, SourceClient] = {}
    manager = BatchManager(sources, scratch_root=tmp_path / "scratch")
    manager.close()
    assert manager.sources is sources
