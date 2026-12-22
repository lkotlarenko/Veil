# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Saving posts into a folder of the Gallery."""

from __future__ import annotations

import os
import threading
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.files import picture
from tests.helpers import Answer, FakeWeb, Seen, finish, wait_for
from veil.addons.booru.addon import BooruAddon
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application
from veil.core import filing
from veil.core.contract import Call, ContractError
from veil.core.errors import Problem
from veil.core.jobs import CANCELLED, FAILED, SUCCEEDED, Job
from veil.core.media_types import looks_like_media

IMAGE = "https://img.gallery.example/gallery//images/105/"
PNG = {"Content-Type": "image/png"}


@pytest.fixture
def media(gallery: GalleryAddon) -> Path:
    return gallery.context.folders("folders")[0]


@pytest.fixture
def keep(veil: Application, booru: BooruAddon, media: Path) -> Callable[..., str]:
    """Start saving posts and return the id of the job."""

    def start(*names: str) -> str:
        listed = booru.shared_folders(Call({}))
        assert isinstance(listed, dict)
        (folder,) = listed["folders"]
        assert folder["name"] == "media" and str(media) not in str(folder)
        posts = [{"url": IMAGE + name, "id": str(number)} for number, name in enumerate(names, start=1)]
        reply = booru.keep(Call({"source": "gallery", "folder": folder["id"], "posts": posts}))
        assert isinstance(reply, dict) and str(media) not in str(reply)
        return str(reply["job"]["id"])

    return start


def done(veil: Application, job_id: str) -> Job:
    job = finish(veil.jobs, job_id)
    assert job.state == SUCCEEDED, job.error
    return job


def files(media: Path) -> dict[str, bytes]:
    """Everything in the folder, also hidden and unfinished files."""
    return {
        path.relative_to(media).as_posix(): path.read_bytes() for path in media.rglob("*") if path.is_file()
    }


def test_a_post_appears_in_the_gallery_at_once(
    veil: Application, gallery: GalleryAddon, media: Path, web: FakeWeb, keep: Callable[..., str]
) -> None:
    web.pages["img.gallery.example"] = Answer(body=picture(1), headers=PNG)
    job = done(veil, keep("abc.png"))
    assert files(media) == {"Gallery/1 abc.png": picture(1)}
    assert (job.result["saved"], job.result["present"], job.result["folder"]) == (1, 0, "media")
    (item,) = gallery.index.describe(gallery.index.find())
    assert item and item["name"] == "1 abc.png"
    # The next search for files finds nothing new.
    assert gallery.index.scan(lambda: None, lambda seen: None) == {"files": 1, "changed": 0}


def test_files_that_exist_are_never_replaced(
    veil: Application, media: Path, web: FakeWeb, keep: Callable[..., str]
) -> None:
    (media / "Gallery").mkdir()
    (media / "Gallery" / "1 abc.jpg").write_bytes(b"mine")
    web.pages["img.gallery.example"] = Answer(body=picture(1), headers=PNG)
    assert done(veil, keep("abc.png")).result["present"] == 1
    assert web.requests == [], "it is not even loaded again"

    def appears(seen: Seen) -> Answer:
        (media / "Gallery" / "1 new.png").write_bytes(b"faster")
        return Answer(body=picture(1), headers=PNG)

    web.pages["img.gallery.example"] = appears
    assert done(veil, keep("new.png")).result["present"] == 1
    assert files(media) == {"Gallery/1 abc.jpg": b"mine", "Gallery/1 new.png": b"faster"}


def test_the_real_ending_is_used_and_nonsense_is_refused(
    veil: Application, media: Path, web: FakeWeb, keep: Callable[..., str]
) -> None:
    web.pages["img.gallery.example/gallery//images/105/a.png"] = Answer(body=picture(1), headers=PNG)
    web.pages["img.gallery.example/gallery//images/105/b.jpg"] = Answer(
        body=b"<html>Please log in</html>", headers={"Content-Type": "image/jpeg"}
    )
    job = done(veil, keep("a.jpg", "b.jpg", "gone.jpg"))
    assert set(files(media)) == {"Gallery/1 a.png"}
    assert sorted(failure["name"] for failure in job.result["failures"]) == ["2 b", "3 gone"]


def test_cancelling_leaves_nothing_unfinished(
    veil: Application, media: Path, web: FakeWeb, keep: Callable[..., str]
) -> None:
    release, sending = threading.Event(), threading.Event()

    def slowly(write: Callable[[bytes], None]) -> None:
        write(picture(1))
        sending.set()
        release.wait(20)

    web.pages["img.gallery.example"] = Answer(chunks=slowly, headers=PNG)
    job_id = keep("abc.png")
    assert sending.wait(10)
    wait_for(lambda: veil.jobs._running[job_id]._stoppers)
    veil.jobs.cancel(job_id)
    assert finish(veil.jobs, job_id).state == CANCELLED
    release.set()
    assert files(media) == {}


def test_a_full_disk_stops_before_anything_is_loaded(
    veil: Application, media: Path, web: FakeWeb, keep: Callable[..., str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("veil.addons.booru.downloads.has_room", lambda folder: False)
    job = finish(veil.jobs, keep("abc.png"))
    assert job.state == FAILED and "free space" in job.error
    assert files(media) == {} and web.requests == []


@pytest.mark.skipif(os.name == "nt", reason="links need special rights on Windows")
def test_a_link_cannot_lead_out_of_the_folder(
    veil: Application, media: Path, web: FakeWeb, tmp_path: Path, keep: Callable[..., str]
) -> None:
    (tmp_path / "outside").mkdir()
    (media / "Gallery").symlink_to(tmp_path / "outside")
    web.pages["img.gallery.example"] = Answer(body=picture(1), headers=PNG)
    job = finish(veil.jobs, keep("abc.png"))
    assert job.state == FAILED and "cannot write" in job.error
    assert list((tmp_path / "outside").iterdir()) == []


def test_only_shared_folders_and_own_posts_are_accepted(
    veil: Application, booru: BooruAddon, gallery: GalleryAddon, tmp_path: Path
) -> None:
    secret = veil.picker.describe(tmp_path)["id"]  # Known to the page, but not a folder of the Gallery.
    known = booru.context.shared.all()[0].id
    for folder, url in ((secret, IMAGE + "1.jpg"), ("", IMAGE + "1.jpg"), (known, "https://evil.example/1.jpg"),
                        (known, IMAGE + "../../1.jpg"), (known, None)):  # fmt: skip
        with pytest.raises(Problem):
            booru.keep(Call({"source": "gallery", "folder": folder, "posts": [{"url": url, "id": "1"}]}))
    assert veil.jobs.all() == []
    with pytest.raises(ContractError):
        _ = gallery.context.shared  # It did not ask for this.
    gallery.context.settings.set("folders", [])
    with pytest.raises(Problem, match="not available"):
        booru.keep(Call({"source": "gallery", "folder": known, "posts": [{"url": IMAGE + "1.jpg"}]}))


@pytest.mark.parametrize("name", ["../a.png", "a/b.png", "a\\b.png", "/a.png", ".hidden.png", "", "C:a.png"])
def test_names_that_are_paths_are_refused(tmp_path: Path, name: str) -> None:
    with pytest.raises(Problem):
        filing.save_new(tmp_path, name, lambda file: file.write(picture(1)), looks_like_media)
    assert list(tmp_path.iterdir()) == []


def test_only_old_unfinished_files_are_removed(tmp_path: Path) -> None:
    for name in (".veil-old.part", ".veil-new.part", "mine.part"):
        (tmp_path / name).touch()
    os.utime(tmp_path / ".veil-old.part", (1, 1))
    os.utime(tmp_path / "mine.part", (1, 1))
    filing.clean_up(tmp_path)
    assert {path.name for path in tmp_path.iterdir()} == {".veil-new.part", "mine.part"}
