# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Gallery opens from its list, reads only folders that changed, and makes previews while the computer has time."""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.files import picture
from tests.helpers import Browser, finish, wait_for
from veil.addons.gallery import addon as gallery_addon
from veil.addons.gallery import disk
from veil.addons.gallery.addon import GalleryAddon
from veil.addons.gallery.index import A_DAY
from veil.app import Application
from veil.core.errors import Problem
from veil.core.governor import Load
from veil.core.job import SUCCEEDED

BASE = "/api/addons/gallery/"
LONG_AGO = 1_700_000_000


@pytest.fixture
def media(gallery: GalleryAddon) -> Path:
    return gallery.context.folders("folders")[0]


def settle(root: Path) -> None:
    """Let it look as if nothing in these folders had changed for years."""
    for folder in [root, *(path for path in root.rglob("*") if path.is_dir())]:
        os.utime(folder, (LONG_AGO, LONG_AGO))


@pytest.fixture
def filled(gallery: GalleryAddon, media: Path) -> Path:
    for place in ("a.png", "one/b.png", "one/deep/c.png", "two/d.png"):
        path = media / place
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(picture(len(place)))
    settle(media)
    gallery.index.scan(lambda: None, lambda seen: None)
    return media


@pytest.fixture
def read(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """The names of the folders that were read."""
    names: list[str] = []
    real = disk._read

    def noting(folder: Path, directory: str) -> Any:
        names.append(directory)
        return real(folder, directory)

    monkeypatch.setattr(disk, "_read", noting)
    yield names


def look(gallery: GalleryAddon, **options: Any) -> dict[str, int]:
    return gallery.index.scan(lambda: None, lambda seen: None, **options)


def places(gallery: GalleryAddon) -> set[str]:
    return {row["relative"] for row in gallery.context.database.read("SELECT relative FROM gallery_media")}


def test_a_quick_look_reads_no_folder_without_changes(
    gallery: GalleryAddon, filled: Path, read: list[str]
) -> None:
    assert look(gallery, quick=True) == {"files": 4, "changed": 0, "folders": 0}
    assert read == []


def test_a_quick_look_finds_what_was_added_renamed_and_removed(
    gallery: GalleryAddon, filled: Path, read: list[str]
) -> None:
    (filled / "one/deep/new.png").write_bytes(picture(9))
    assert look(gallery, quick=True)["changed"] == 1
    assert read == ["one/deep"]
    (filled / "two/d.png").rename(filled / "two/e.png")
    look(gallery, quick=True)
    assert "two/e.png" in places(gallery) and "two/d.png" not in places(gallery)
    (filled / "one/deep/new.png").unlink()
    (filled / "one/deep/c.png").unlink()
    (filled / "one/deep").rmdir()
    (filled / "three/inside").mkdir(parents=True)
    (filled / "three/inside/f.png").write_bytes(picture(3))
    look(gallery, quick=True)
    assert places(gallery) == {"a.png", "one/b.png", "two/e.png", "three/inside/f.png"}


def test_a_folder_that_changed_just_now_is_read_again(
    gallery: GalleryAddon, filled: Path, read: list[str]
) -> None:
    """Some disks count time in steps of two seconds, so a second change may leave the same time."""
    (filled / "two/new.png").write_bytes(picture(9))
    look(gallery, quick=True)
    look(gallery, quick=True)
    assert read == ["two", "two"]


def test_only_a_complete_look_finds_files_that_were_written_into(gallery: GalleryAddon, filled: Path) -> None:
    (filled / "two/d.png").write_bytes(picture(9) + b"more")
    settle(filled)
    assert look(gallery, quick=True)["changed"] == 0
    assert look(gallery)["changed"] == 1


def test_refreshing_a_folder_leaves_the_others_alone(
    gallery: GalleryAddon, filled: Path, read: list[str], browser: Browser, veil: Application
) -> None:
    (filled / "a.png").unlink()
    (filled / "one/deep/c.png").unlink()
    folder = next(iter(gallery.index.folders()))
    place = gallery.index.places.add(folder, "one")
    job = browser.post(BASE + "scan", {"place": place}).json["job"]
    assert finish(veil.jobs, job["id"]).state == SUCCEEDED
    assert sorted(read) == ["one", "one/deep"]
    assert places(gallery) == {"a.png", "one/b.png", "two/d.png"}


def test_the_page_opens_from_the_list_also_after_a_restart(
    gallery: GalleryAddon, filled: Path, read: list[str], browser: Browser, veil: Application
) -> None:
    reply = browser.post(BASE + "browse", {}).json
    assert (reply["count"], reply["known"]) == (4, True)
    finish(veil.jobs, reply["scan"]["id"])
    assert read == []


def test_a_new_folder_is_not_known_yet(gallery: GalleryAddon, media: Path, browser: Browser) -> None:
    assert browser.post(BASE + "browse", {}).json["known"] is False


def test_a_folder_that_comes_back_is_read_again(gallery: GalleryAddon, filled: Path) -> None:
    gallery.context.settings.set("folders", [])
    assert places(gallery) == set()
    gallery.context.settings.set("folders", [str(filled)])
    assert not gallery.index.is_known()
    look(gallery, quick=True)
    assert len(places(gallery)) == 4


def test_once_a_day_everything_is_compared_in_the_background(
    gallery: GalleryAddon, filled: Path, read: list[str], browser: Browser, veil: Application
) -> None:
    gallery.context.database.write("UPDATE gallery_folders SET complete = ?", time.time() - A_DAY - 1)
    reply = browser.post(BASE + "browse", {}).json
    finish(veil.jobs, reply["scan"]["id"])
    wait_for(lambda: len(read) == 4)
    wait_for(lambda: not gallery.index.is_overdue())


# --- Previews ---


def left(gallery: GalleryAddon) -> int:
    return len(gallery.index.without_preview(("image",)))


def test_missing_previews_are_made_in_the_background_and_then_never_again(
    gallery: GalleryAddon, filled: Path, browser: Browser, veil: Application
) -> None:
    (filled / "bad.png").write_bytes(b"no picture")
    reply = browser.post(BASE + "browse", {}).json
    finish(veil.jobs, reply["scan"]["id"])
    wait_for(lambda: left(gallery) == 0)
    assert len(list((gallery.context.cache / "previews").glob("*/*.webp"))) == 4
    wait_for(lambda: gallery._unfinished(gallery._later) is None)
    before = gallery._later
    gallery._forget_scan()
    finish(veil.jobs, browser.post(BASE + "browse", {}).json["scan"]["id"])
    assert gallery._later == before, "nothing is left to do, so nothing starts"


def test_previews_wait_while_somebody_needs_the_computer(
    gallery: GalleryAddon, filled: Path, veil: Application, monkeypatch: pytest.MonkeyPatch
) -> None:
    busy = True
    monkeypatch.setattr(veil.jobs.governor, "look", lambda: Load("screen" if busy else ""))
    monkeypatch.setattr(veil.jobs.governor, "is_calm", lambda: True)  # It becomes busy after the start.
    asked: list[Any] = []
    monkeypatch.setattr(gallery, "_draw_later", lambda: asked.append(1))
    job = gallery.context.submit("later", {}, title="Preparing previews", background=True)
    assert finish(veil.jobs, job.id).state == SUCCEEDED
    assert (left(gallery), asked) == (4, [1]), "it made room and asked for another turn"
    busy = False
    finish(veil.jobs, gallery.context.submit("later", {}, title="Preparing previews", background=True).id)
    assert left(gallery) == 0


def test_one_file_that_has_gone_does_not_stop_the_others(
    gallery: GalleryAddon, filled: Path, veil: Application, browser: Browser
) -> None:
    (filled / "a.png").unlink()
    job = browser.post(BASE + "prepare", {}).json["job"]
    assert finish(veil.jobs, job["id"]).state == SUCCEEDED
    assert left(gallery) == 1


def test_a_helper_that_does_not_start_never_marks_a_file_as_broken(
    gallery: GalleryAddon, filled: Path, veil: Application, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: Any, **more: Any) -> bytes:
        raise Problem("A part of Veil could not be started.")

    monkeypatch.setattr(gallery_addon, "MOST_FAILURES", 2)
    monkeypatch.setattr(gallery.previews._pool, "ask", fail)
    (filled / "film.mp4").write_bytes(b"x")
    look(gallery)
    monkeypatch.setattr(type(gallery.films), "ready", True)
    monkeypatch.setattr(gallery.films, "look_at", lambda path: type("Info", (), {"duration": 4.0}))
    monkeypatch.setattr(gallery.films, "frame", lambda *args: b"picture")
    job = gallery.context.submit("later", {}, title="Preparing previews", background=True)
    assert finish(veil.jobs, job.id).state == SUCCEEDED
    film = gallery.context.database.read("SELECT id FROM gallery_media WHERE mime LIKE 'video/%'")[0]["id"]
    with pytest.raises(Problem):
        gallery._preview(film, tile=True)
    assert gallery.context.database.read("SELECT 1 FROM gallery_media WHERE broken = 1") == []


def test_previews_in_advance_never_push_out_others(
    gallery: GalleryAddon, filled: Path, veil: Application, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = gallery.index.without_preview(("image",))[0]
    assert gallery._preview(first, tile=True) is not None
    monkeypatch.setattr(gallery.previews.cache, "_limit", 1)
    finish(veil.jobs, gallery.context.submit("later", {}, title="Preparing previews", background=True).id)
    assert left(gallery) == 0
    assert len(list((gallery.context.cache / "previews").glob("*/*.webp"))) == 1


def test_previews_in_advance_can_be_switched_off(
    gallery: GalleryAddon, filled: Path, browser: Browser, veil: Application
) -> None:
    gallery.context.settings.set("previews", False)
    finish(veil.jobs, browser.post(BASE + "browse", {}).json["scan"]["id"])
    assert gallery._later == "" and left(gallery) == 4
