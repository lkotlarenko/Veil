# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""ZIP exports of both addons, running as jobs."""

from __future__ import annotations

import threading
import time
import zipfile
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.helpers import Answer, FakeWeb, Seen, finish, wait_for
from veil.addons.booru.addon import BooruAddon
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application
from veil.core import zipping
from veil.core.contract import Call
from veil.core.jobs import CANCELLED, FAILED, SUCCEEDED, Job

IMAGE = "https://img.gallery.example/gallery//images/105/"
JPEG = {"Content-Type": "image/jpeg"}


@pytest.fixture
def media(gallery: GalleryAddon) -> Path:
    return gallery.context.folders("folders")[0]


def export_files(addon: GalleryAddon, *names: str) -> str:
    """Save files and export them. Files that do not exist are deleted after Veil has found them."""
    media = addon.context.folders("folders")[0]
    gone = [media / name for name in names if not (media / name).exists()]
    for path in gone:
        path.write_bytes(b"x")
    addon.index.scan(lambda: None, lambda seen: None)
    for path in gone:
        path.unlink()
    addon.change_saved(Call({"ids": list(addon.index.find()), "saved": True}))
    reply = addon.export(Call({}))
    assert isinstance(reply, dict)
    return str(reply["job"]["id"])


def export_images(addon: BooruAddon, *names: str, **extra: object) -> str:
    records = [{"url": IMAGE + name, "source": "gallery", **extra} for name in names]
    reply = addon.export(Call({"source": "gallery", "records": records}))
    assert isinstance(reply, dict)
    return str(reply["job"]["id"])


def content(job: Job) -> dict[str, bytes]:
    assert job.state == SUCCEEDED, job.error
    with zipfile.ZipFile(job.folder / job.file) as archive:
        assert archive.testzip() is None
        return {name: archive.read(name) for name in archive.namelist()}


def folders(veil: Application) -> list[Path]:
    return list((veil.folders.cache / "jobs").iterdir())


def test_local_files_keep_their_folders_and_names(
    veil: Application, gallery: GalleryAddon, media: Path
) -> None:
    for name in ("a.jpg", "one/a.jpg", "two/ä 猫.jpg"):
        (media / name).parent.mkdir(exist_ok=True)
        (media / name).write_bytes(name.encode())
    job = finish(veil.jobs, export_files(gallery, "a.jpg", "one/a.jpg", "two/ä 猫.jpg"))
    assert content(job) == {
        "a.jpg": b"a.jpg",
        "one/a.jpg": b"one/a.jpg",
        "two/ä 猫.jpg": "two/ä 猫.jpg".encode(),
    }


def test_remote_files_are_grouped_by_search(veil: Application, booru: BooruAddon, web: FakeWeb) -> None:
    web.pages["img.gallery.example"] = lambda seen: Answer(body=seen.path.encode(), headers=JPEG)
    job = finish(veil.jobs, export_images(booru, "1.jpg", "2.jpg", search_tags=["cat", "../dog"]))
    assert set(content(job)) == {"cat+_dog/1.jpg", "cat+_dog/2.jpg"}
    assert [file.name for file in job.folder.iterdir()] == [job.file], "only the ZIP is left"


def test_files_of_two_folders_with_the_same_name_are_both_kept(
    veil: Application, gallery: GalleryAddon, media: Path, tmp_path: Path
) -> None:
    second = tmp_path / "second"
    second.mkdir()
    (media / "a.jpg").write_bytes(b"1")
    (second / "a.jpg").write_bytes(b"2")
    gallery.context.settings.set("folders", [str(media), str(second)])
    assert content(finish(veil.jobs, export_files(gallery))) == {"a.jpg": b"1", "a_2.jpg": b"2"}


@pytest.mark.parametrize(
    "path", ["../outside.jpg", "/etc/passwd", "C:\\Windows\\a.jpg", "\\\\server\\share\\a.jpg", "", None]
)
def test_unsafe_paths_are_refused_everywhere(
    veil: Application, gallery: GalleryAddon, media: Path, path: object
) -> None:
    (media.parent / "outside.jpg").write_bytes(b"outside")
    with pytest.raises(ValueError):
        gallery.import_saved(Call({"paths": [path], "saved": True}))
    with pytest.raises(ValueError):
        gallery.export(Call({"paths": [path], "records": [{"relative": path}]}))
    assert veil.jobs.all() == []
    # Even a damaged database or task cannot name a file outside the folder.
    (folder_id,) = gallery.index.folders()
    assert gallery.index.resolve(folder_id, str(path)) is None


def test_foreign_addresses_are_refused_before_anything_starts(veil: Application, booru: BooruAddon) -> None:
    for record in ({"url": "https://evil.example/a.jpg"}, {"url": IMAGE + "1.jpg", "source": "keyed"}, {}):
        with pytest.raises(ValueError):
            booru.export(Call({"source": "gallery", "records": [record]}))
    assert veil.jobs.all() == []


def test_one_missing_file_does_not_spoil_the_rest(
    veil: Application, gallery: GalleryAddon, media: Path
) -> None:
    (media / "a.jpg").write_bytes(b"a")
    job = finish(veil.jobs, export_files(gallery, "a.jpg", "gone.jpg"))
    assert content(job) == {"a.jpg": b"a"}
    assert job.result["failures"] == [{"name": "gone.jpg", "error": "The file no longer exists."}]


def test_failed_jobs_do_not_block_later_ones(veil: Application, gallery: GalleryAddon, media: Path) -> None:
    for _ in range(20):
        assert finish(veil.jobs, export_files(gallery, "gone.jpg")).state == FAILED
    (media / "a.jpg").write_bytes(b"a")
    assert finish(veil.jobs, export_files(gallery, "a.jpg")).state == SUCCEEDED
    assert len(folders(veil)) == 1, "failed jobs must leave no files behind"


def test_cancelling_does_not_wait_for_a_slow_server(
    veil: Application, booru: BooruAddon, web: FakeWeb
) -> None:
    release, sending = threading.Event(), threading.Event()

    def slowly(write: Callable[[bytes], None]) -> None:
        write(b"x" * 1000)
        sending.set()
        release.wait(20)

    web.pages["img.gallery.example"] = Answer(chunks=slowly, headers=JPEG)
    job_id = export_images(booru, "1.jpg")
    assert sending.wait(10)
    wait_for(lambda: veil.jobs._running[job_id]._stoppers)
    started = time.monotonic()
    veil.jobs.cancel(job_id)
    job = finish(veil.jobs, job_id)
    assert job.state == CANCELLED
    assert time.monotonic() - started < 5, "cancelling must not wait for the server"
    assert not job.folder.exists()
    release.set()


def test_a_file_that_is_too_large_is_left_out(
    veil: Application, gallery: GalleryAddon, media: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(zipping, "MAX_FILE_BYTES", 1500)
    (media / "a.jpg").write_bytes(b"x" * 1000)
    (media / "b.jpg").write_bytes(b"x" * 2000)
    job = finish(veil.jobs, export_files(gallery, "a.jpg", "b.jpg"))
    assert set(content(job)) == {"a.jpg"}


def test_a_broken_download_is_tried_again(veil: Application, booru: BooruAddon, web: FakeWeb) -> None:
    answers = [
        Answer(503),
        Answer(body=b"short", headers={**JPEG, "Content-Length": "99"}),
        Answer(body=b"good", headers=JPEG),
    ]
    web.pages["img.gallery.example"] = lambda seen: answers.pop(0)
    job = finish(veil.jobs, export_images(booru, "1.jpg"))
    assert content(job) == {"untagged/1.jpg": b"good"}


def test_a_file_with_another_ending_than_its_preview_is_found(
    veil: Application, booru: BooruAddon, web: FakeWeb
) -> None:
    """A preview is always a JPEG, so for some sites the ending of the file is a guess."""

    def answer(seen: Seen) -> Answer:
        if seen.path.endswith("/1.png"):
            return Answer(body=b"png", headers={"Content-Type": "image/png"})
        if seen.path.endswith("/2.mp4"):
            return Answer(body=b"mp4", headers={"Content-Type": "video/mp4"})
        missing = (
            Answer(404)
            if "/1." in seen.path
            else Answer(body=b"Not found", headers={"Content-Type": "text/html"})
        )
        return missing

    web.pages["img.gallery.example"] = answer
    job = finish(veil.jobs, export_images(booru, "1.jpg", "2.jpg", search_tags=["cat"]))
    assert content(job) == {"cat/1.png": b"png", "cat/2.mp4": b"mp4"}
    assert job.result["failed"] == 0


def test_a_file_that_exists_nowhere_is_named(veil: Application, booru: BooruAddon, web: FakeWeb) -> None:
    web.pages["img.gallery.example/gallery//images/105/1.jpg"] = Answer(body=b"1", headers=JPEG)
    job = finish(veil.jobs, export_images(booru, "1.jpg", "2.jpg"))
    assert set(content(job)) == {"untagged/1.jpg"}
    assert [failure["name"] for failure in job.result["failures"]] == ["untagged/2.jpg"]
