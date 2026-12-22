# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import threading
import time
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import Answer, FakeWeb, definition
from veil_media import batch_download
from veil_media.batch_download import DISK_RESERVE, KEEP_FINISHED, MAX_ACTIVE_JOBS, BatchJob, BatchManager
from veil_media.source import SourceClient

IMAGE = "https://img.gallery.example/gallery//images/105/"
JPEG = {"Content-Type": "image/jpeg"}


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


class Setup:
    def __init__(self, tmp_path: Path, web: FakeWeb) -> None:
        self.media = tmp_path / "media"
        self.media.mkdir()
        self.scratch = tmp_path / "scratch"
        self.free = 100 * DISK_RESERVE
        self.clock = Clock()
        self.web = web
        source = SourceClient(definition("gallery"), 0, web.client())
        self.manager = BatchManager(
            {"gallery": source}, self.scratch, free_space=lambda path: self.free, clock=self.clock
        )

    def local(self, *paths: object) -> BatchJob:
        return self.manager.create("me", "local", [{"relative": path} for path in paths], self.media)

    def remote(self, *names: str, **extra: Any) -> BatchJob:
        records = [{"url": IMAGE + name, "source": "gallery", **extra} for name in names]
        return self.manager.create("me", "gallery", records, None)

    def folders(self) -> list[Path]:
        return list(self.scratch.iterdir())


@pytest.fixture
def setup(tmp_path: Path, web: FakeWeb) -> Iterator[Setup]:
    value = Setup(tmp_path, web)
    yield value
    value.manager.close()


def wait(ready: Callable[[], object]) -> None:
    deadline = time.monotonic() + 15
    while not ready():
        assert time.monotonic() < deadline
        time.sleep(0.005)


def finish(job: BatchJob) -> BatchJob:
    wait(lambda: job.done)
    return job


def content(job: BatchJob) -> dict[str, bytes]:
    assert job.phase == "complete", job.error
    with zipfile.ZipFile(job.archive) as archive:
        assert archive.testzip() is None
        return {name: archive.read(name) for name in archive.namelist()}


def test_local_files_keep_their_folders_and_names(setup: Setup) -> None:
    for name in ("a.jpg", "one/a.jpg", "two/ä 猫.jpg"):
        (setup.media / name).parent.mkdir(exist_ok=True)
        (setup.media / name).write_bytes(name.encode())
    job = finish(setup.local("a.jpg", "one/a.jpg", "two/ä 猫.jpg", "one/a.jpg"))
    assert content(job) == {
        "a.jpg": b"a.jpg",
        "one/a.jpg": b"one/a.jpg",
        "two/ä 猫.jpg": "two/ä 猫.jpg".encode(),
        "one/a_2.jpg": b"one/a.jpg",
    }
    assert setup.manager.get(job.id, "someone-else") is None


def test_remote_files_are_grouped_by_search(setup: Setup) -> None:
    setup.web.pages["img.gallery.example"] = lambda seen: Answer(body=seen.path.encode(), headers=JPEG)
    job = finish(setup.remote("1.jpg", "2.jpg", search_tags=["cat", "../dog"]))
    assert set(content(job)) == {"cat+_dog/1.jpg", "cat+_dog/2.jpg"}
    assert [file.name for file in job.folder.iterdir()] == ["download.zip"]


@pytest.mark.parametrize(
    "path", ["../outside.jpg", "/etc/passwd", "C:\\Windows\\a.jpg", "\\\\server\\share\\a.jpg", "", None]
)
def test_unsafe_paths_are_refused_before_anything_starts(setup: Setup, path: object) -> None:
    with pytest.raises(ValueError):
        setup.local(path)
    assert setup.folders() == []


def test_one_missing_file_does_not_spoil_the_rest(setup: Setup) -> None:
    (setup.media / "a.jpg").write_bytes(b"a")
    job = finish(setup.local("a.jpg", "gone.jpg"))
    assert content(job) == {"a.jpg": b"a"}
    assert job.snapshot()["failures"] == [{"name": "gone.jpg", "error": "The file no longer exists."}]


def test_failed_jobs_do_not_block_later_ones(setup: Setup) -> None:
    for _ in range(20):
        assert finish(setup.local("gone.jpg")).phase == "error"
    (setup.media / "a.jpg").write_bytes(b"a")
    assert finish(setup.local("a.jpg")).phase == "complete"
    assert len(setup.folders()) == 1, "failed jobs must leave no files behind"


def test_too_many_running_jobs_are_refused_until_one_is_cancelled(setup: Setup) -> None:
    release = threading.Event()

    def slowly(write: Callable[[bytes], None]) -> None:
        write(b"x" * 1000)
        release.wait(20)

    setup.web.pages["img.gallery.example"] = Answer(chunks=slowly, headers=JPEG)
    jobs = [setup.remote("1.jpg") for _ in range(MAX_ACTIVE_JOBS)]
    with pytest.raises(ValueError, match="already running"):
        setup.remote("1.jpg")
    wait(lambda: all(job.responses for job in jobs))
    started = time.monotonic()
    setup.manager.cancel(jobs[0])
    assert finish(jobs[0]).phase == "cancelled"
    assert time.monotonic() - started < 5, "cancelling must not wait for the server"
    assert not jobs[0].folder.exists()
    setup.remote("1.jpg")
    release.set()


def test_a_full_disk_is_noticed_before_and_during_a_job(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    setup.free = DISK_RESERVE - 1
    with pytest.raises(ValueError, match="disk space"):
        setup.local("a.jpg")
    setup.free = DISK_RESERVE
    monkeypatch.setattr(batch_download, "CHUNK", 1024)

    def stream(write: Callable[[bytes], None]) -> None:
        setup.free = 0
        for _ in range(100):
            write(b"x" * 1024)

    setup.web.pages["img.gallery.example"] = Answer(chunks=stream, headers=JPEG)
    job = finish(setup.remote("1.jpg", "2.jpg"))
    assert job.phase == "error"
    assert "disk space" in str(job.error)
    assert setup.folders() == []


def test_a_job_ends_at_the_size_limit(setup: Setup, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(batch_download, "MAX_TOTAL_BYTES", 1500)
    for name in ("a.jpg", "b.jpg"):
        (setup.media / name).write_bytes(b"x" * 1000)
    assert finish(setup.local("a.jpg", "b.jpg")).phase == "error"
    assert setup.folders() == []


def test_a_zip_is_kept_until_it_expires(setup: Setup) -> None:
    (setup.media / "a.jpg").write_bytes(b"a")
    job = finish(setup.local("a.jpg"))
    setup.clock.now = KEEP_FINISHED - 1
    assert setup.manager.get(job.id, "me") is job
    setup.clock.now = KEEP_FINISHED + 1
    assert setup.manager.get(job.id, "me") is None
    assert setup.folders() == []


def test_a_finished_zip_can_be_deleted(setup: Setup) -> None:
    (setup.media / "a.jpg").write_bytes(b"a")
    job = finish(setup.local("a.jpg"))
    setup.manager.cancel(job)
    assert setup.manager.get(job.id, "me") is None
    assert setup.folders() == []


def test_a_broken_download_is_tried_again(setup: Setup) -> None:
    answers = [
        Answer(503),
        Answer(body=b"short", headers={**JPEG, "Content-Length": "99"}),
        Answer(body=b"good", headers=JPEG),
    ]
    setup.web.pages["img.gallery.example"] = lambda seen: answers.pop(0)
    job = finish(setup.remote("1.jpg"))
    assert content(job) == {"untagged/1.jpg": b"good"}
    assert job.bytes_written == 4
