# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Renaming, moving, copying and deleting files. Nothing of the user may ever get lost or be replaced."""

from __future__ import annotations

import errno
import os
import shutil
import time
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import Browser, finish
from tests.test_gallery_marks import BASE, again, shown
from veil.addons.gallery import changes
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application
from veil.core import inputs as inputs_module
from veil.core.errors import Problem
from veil.core.jobs import FAILED, SUCCEEDED, Job
from veil.security import paths


@pytest.fixture
def media(gallery: GalleryAddon) -> Path:
    return gallery.context.folders("folders")[0]


@pytest.fixture
def second(gallery: GalleryAddon, media: Path) -> Path:
    folder = media.with_name("second")
    folder.mkdir()
    gallery.context.settings.set("folders", [str(media), str(folder)])
    return folder


@pytest.fixture
def ids(gallery: GalleryAddon, media: Path, second: Path) -> dict[str, int]:
    for name in ("a.jpg", "b.jpg", "sub/c.mp4", "sub/c.en.srt", "sub/c.srt"):
        (media / name).parent.mkdir(exist_ok=True)
        (media / name).write_bytes(name.encode())
    return again(gallery)


def number_of(browser: Browser, folder: Path) -> int:
    folders = browser.get(f"{BASE}library").json["folders"]
    return next(int(item["id"]) for item in folders if item["name"] == folder.name)


def move(browser: Browser, gallery: GalleryAddon, ids: list[int], folder: Path, **more: Any) -> Job:
    data = {"ids": ids, "folder": number_of(browser, folder), **more}
    return finish(gallery.context._jobs, browser.post(f"{BASE}move", data).json["job"]["id"])


def files(*folders: Path) -> dict[str, bytes]:
    return {
        f"{folder.name}/{path.relative_to(folder).as_posix()}": path.read_bytes()
        for folder in folders for path in folder.rglob("*") if path.is_file()
    }  # fmt: skip


# --- Rename ---


def test_a_renamed_file_keeps_its_ending_marks_and_subtitles(browser: Browser, media: Path, ids: dict[str, int]) -> None:  # fmt: skip
    browser.post(f"{BASE}mark", {"ids": [ids["c.mp4"]], "add": ["x"], "stars": 2})
    browser.post(f"{BASE}saved/change", {"ids": [ids["c.mp4"]], "saved": True})
    assert (
        browser.post(f"{BASE}rename", {"id": ids["c.mp4"], "name": "New name"}).json["name"] == "New name.mp4"
    )
    assert sorted(path.name for path in (media / "sub").iterdir()) == [
        "New name.en.srt",
        "New name.mp4",
        "New name.srt",
    ]
    about = browser.get(f"{BASE}about/{ids['c.mp4']}").json
    assert (about["item"]["name"], about["item"]["stars"], about["tags"]) == ("New name.mp4", 2, ["x"])
    assert shown(browser, saved=True) == ["New name.mp4"] and shown(browser, search="new name") == [
        "New name.mp4"
    ]
    # Only the letters change, which is the same file on Windows and macOS.
    assert browser.post(f"{BASE}rename", {"id": ids["c.mp4"], "name": "NEW NAME"}).status == 200


@pytest.mark.parametrize("name", ["", "  ", "...", "/", "\0"])
def test_empty_names_are_refused(browser: Browser, media: Path, ids: dict[str, int], name: str) -> None:
    before = files(media)
    reply = browser.post(f"{BASE}rename", {"id": ids["a.jpg"], "name": name})
    assert reply.status == 400 or set(files(media)) - set(before) <= {f"{media.name}/_.jpg"}


@pytest.mark.parametrize(
    "name",
    ["../evil", "..\\evil", "/etc/evil", "C:\\evil", "sub/evil", ".hidden", "con", "a\nb", "a" * 300, "x:y"],
)
def test_a_new_name_never_leads_anywhere(
    browser: Browser, media: Path, ids: dict[str, int], name: str
) -> None:
    before = set(media.parent.rglob("*"))
    browser.post(f"{BASE}rename", {"id": ids["a.jpg"], "name": name})
    (new,) = set(media.parent.rglob("*")) - before
    assert new.parent == media and new.suffix == ".jpg" and not new.name.startswith(".")
    assert new.stem.casefold() != "con" and new.read_bytes() == b"a.jpg"


def test_a_name_that_is_taken_stays_as_it_is(browser: Browser, media: Path, ids: dict[str, int]) -> None:
    before = files(media)
    reply = browser.post(f"{BASE}rename", {"id": ids["a.jpg"], "name": "b"})
    assert reply.status == 400 and "already" in reply.json["error"] and files(media) == before


# --- Move and copy ---


@pytest.mark.parametrize("other_drive", [False, True])
def test_files_move_with_everything_that_belongs_to_them(
    browser: Browser, gallery: GalleryAddon, media: Path, second: Path, ids: dict[str, int],
    monkeypatch: pytest.MonkeyPatch, other_drive: bool,
) -> None:  # fmt: skip
    if other_drive:
        real = Path.replace

        def replace(self: Path, target: Path) -> Path:
            if self.parent != target.parent:
                raise OSError(errno.EXDEV, "other drive")
            return real(self, target)

        monkeypatch.setattr(Path, "replace", replace)
    (second / "Trip").mkdir()
    (second / "Trip" / "a.jpg").write_bytes(b"other")
    os.utime(media / "a.jpg", (1_600_000_000, 1_600_000_000))
    browser.post(f"{BASE}mark", {"ids": [ids["a.jpg"], ids["c.mp4"]], "add": ["x"]})
    job = move(browser, gallery, [ids["a.jpg"], ids["c.mp4"]], second, inside="Trip")
    assert (job.state, job.result["failed"]) == (SUCCEEDED, 0)
    assert files(second) == {
        "second/Trip/a.jpg": b"other", "second/Trip/a (2).jpg": b"a.jpg", "second/Trip/c.mp4": b"sub/c.mp4",
        "second/Trip/c.srt": b"sub/c.srt", "second/Trip/c.en.srt": b"sub/c.en.srt",
    }  # fmt: skip
    assert files(media) == {f"{media.name}/b.jpg": b"b.jpg"}
    assert (second / "Trip" / "a (2).jpg").stat().st_mtime == 1_600_000_000
    assert shown(browser, tags=["x"]) == ["a (2).jpg", "c.mp4"]
    assert again(gallery)["c.mp4"] == ids["c.mp4"], "a moved file stays the same for open pages"


def test_a_copy_leaves_the_original_alone(browser: Browser, gallery: GalleryAddon, media: Path, second: Path, ids: dict[str, int]) -> None:  # fmt: skip
    before = files(media)
    for _ in range(2):
        move(browser, gallery, [ids["a.jpg"]], second, copy=True)
    assert files(media) == before
    assert files(second) == {"second/a.jpg": b"a.jpg", "second/a (2).jpg": b"a.jpg"}
    assert {"a (2).jpg"} <= set(again(gallery))


def test_a_file_that_cannot_be_copied_completely_stays(browser: Browser, gallery: GalleryAddon, media: Path, second: Path,
                                                       ids: dict[str, int], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    def no_room(self: Path, target: Path) -> Path:
        raise OSError(errno.EXDEV, "other drive")

    monkeypatch.setattr(Path, "replace", no_room)  # Also the last step of the copy fails.
    before = files(media)
    job = move(browser, gallery, [ids["a.jpg"], ids["b.jpg"]], second)
    assert job.state == FAILED and files(media) == before and files(second) == {}


def test_the_disk_never_gets_full(browser: Browser, gallery: GalleryAddon, media: Path, second: Path, ids: dict[str, int],
                                  monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(changes, "has_room", lambda folder, needed=0: False)
    job = move(browser, gallery, [ids["a.jpg"]], second, copy=True)
    assert job.state == FAILED and "free space" in job.error and files(second) == {}


@pytest.mark.parametrize("inside", ["../x", "/etc", "..", ".hidden", "a/b", "C:\\x"])
def test_a_target_stays_in_its_folder(browser: Browser, gallery: GalleryAddon, media: Path, second: Path, ids: dict[str, int],
                                      inside: str) -> None:  # fmt: skip
    outside = set(media.parent.iterdir())
    move(browser, gallery, [ids["a.jpg"]], second, inside=inside)
    assert set(media.parent.iterdir()) == outside
    (moved,) = [path for path in second.rglob("*") if path.is_file()]
    assert not any(part.startswith(".") for part in moved.relative_to(second).parts)
    assert browser.post(f"{BASE}move", {"ids": [ids["b.jpg"]], "folder": 99}).status == 400


@pytest.mark.skipif(os.name == "nt", reason="needs a special right on Windows")
def test_a_link_is_no_target(browser: Browser, gallery: GalleryAddon, media: Path, second: Path, ids: dict[str, int],
                             tmp_path: Path) -> None:  # fmt: skip
    outside = tmp_path / "outside"
    outside.mkdir()
    (second / "Trip").symlink_to(outside, target_is_directory=True)
    job = move(browser, gallery, [ids["a.jpg"]], second, inside="Trip")
    assert job.state == FAILED and not list(outside.iterdir()) and (media / "a.jpg").exists()
    (media / ".veil-deleted").symlink_to(outside, target_is_directory=True)
    assert browser.post(f"{BASE}delete", {"ids": [ids["a.jpg"]]}).status == 400
    assert (media / "a.jpg").read_bytes() == b"a.jpg" and not [
        path for path in outside.rglob("*") if path.is_file()
    ]


# --- Delete ---


def test_a_deleted_file_can_come_back(
    browser: Browser, gallery: GalleryAddon, media: Path, ids: dict[str, int]
) -> None:
    before = files(media)
    browser.post(f"{BASE}mark", {"ids": [ids["c.mp4"]], "add": ["x"], "stars": 5})
    reply = browser.post(f"{BASE}delete", {"ids": [ids["c.mp4"], ids["a.jpg"]]}).json
    assert reply["deleted"] == 2 and not (media / "a.jpg").exists()
    assert sorted(again(gallery)) == ["b.jpg"], "deleted files are not found again"
    listed = browser.get(f"{BASE}deleted").json["files"]
    assert {item["name"] for item in listed} == {"a.jpg", "c.mp4"} and str(media) not in str(listed)
    browser.post(f"{BASE}deleted/change", {"ids": reply["ids"]})
    assert files(media) == before and browser.get(f"{BASE}deleted").json["files"] == []
    assert shown(browser, tags=["x"], stars=5) == ["c.mp4"]


def test_a_file_comes_back_beside_a_new_one(browser: Browser, media: Path, ids: dict[str, int]) -> None:
    reply = browser.post(f"{BASE}delete", {"ids": [ids["c.mp4"]]}).json
    shutil.rmtree(media / "sub")
    (media / "sub").mkdir()
    (media / "sub" / "c.mp4").write_bytes(b"new")
    browser.post(f"{BASE}deleted/change", {"ids": reply["ids"]})
    assert files(media / "sub") == {"sub/c.mp4": b"new", "sub/c (2).mp4": b"sub/c.mp4"}


def test_only_the_owner_deletes_for_good(browser: Browser, gallery: GalleryAddon, media: Path, ids: dict[str, int],
                                         monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    kept = browser.post(f"{BASE}delete", {"ids": [ids["a.jpg"]]}).json["ids"]
    gone = browser.post(f"{BASE}delete", {"ids": [ids["b.jpg"]]}).json["ids"]
    reply = browser.post(f"{BASE}deleted/change", {"ids": gone, "forever": True}).json
    assert reply["count"] == 1 and [item["id"] for item in reply["files"]] == kept
    assert len([path for path in (media / changes.BIN).rglob("*") if path.is_file()]) == 1
    gallery.changes.purge_old()
    assert len(browser.get(f"{BASE}deleted").json["files"]) == 1
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + changes.KEEP_DELETED + 60)
    gallery.changes.purge_old()  # As the page says: after 30 days.
    assert browser.get(f"{BASE}deleted").json["files"] == [] and "a.jpg" not in str(files(media))
    assert (media / "sub" / "c.mp4").exists()


@pytest.mark.parametrize("wrong", ["../../a.jpg", "", "0" * 32, 99, None, ["x"], "a.jpg"])
def test_wrong_numbers_delete_nothing(browser: Browser, media: Path, ids: dict[str, int], wrong: Any) -> None:
    before = files(media)
    assert browser.post(f"{BASE}deleted/change", {"ids": [wrong], "forever": True}).json["count"] == 0
    assert browser.post(f"{BASE}delete", {"ids": [wrong]}).status in {400, 404}
    assert files(media) == before


@pytest.mark.skipif(
    os.name == "nt" or getattr(os, "geteuid", lambda: 0)() == 0, reason="needs plain permissions"
)
def test_a_folder_without_permission_is_explained(browser: Browser, media: Path, ids: dict[str, int]) -> None:
    media.chmod(0o500)
    try:
        for path, data in (
            ("rename", {"id": ids["a.jpg"], "name": "z"}),
            ("delete", {"ids": [ids["a.jpg"]]}),
        ):
            reply = browser.post(f"{BASE}{path}", data)
            assert reply.status == 400 and reply.json["error"] == changes.REFUSED
    finally:
        media.chmod(0o700)
    assert (media / "a.jpg").exists() and browser.get(f"{BASE}about/{ids['a.jpg']}").status == 200


def test_deleted_files_wait_for_a_drive_that_is_away(
    browser: Browser, gallery: GalleryAddon, media: Path, ids: dict[str, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    deleted = browser.post(f"{BASE}delete", {"ids": [ids["a.jpg"], ids["b.jpg"]]}).json["ids"]
    away = media.with_name("away")
    media.rename(away)
    media.mkdir()  # Where a drive belongs, there is often an empty folder.
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + changes.KEEP_DELETED + 60)
    gallery.changes.purge_old()
    assert browser.post(f"{BASE}deleted/change", {"ids": deleted}).json["count"] == 0
    media.rmdir()
    away.rename(media)
    assert browser.post(f"{BASE}deleted/change", {"ids": deleted[:1]}).json["count"] == 1
    assert (media / "a.jpg").read_bytes() == b"a.jpg"
    # If the owner deletes the hidden folder in another program, the list can still be emptied.
    shutil.rmtree(media / changes.BIN)
    reply = browser.post(f"{BASE}deleted/change", {"ids": deleted[1:], "forever": True}).json
    assert reply["files"] == []


@pytest.mark.skipif(os.name == "nt", reason="needs a special right on Windows")
def test_a_file_never_comes_back_through_a_link(
    browser: Browser, media: Path, ids: dict[str, int], tmp_path: Path
) -> None:
    deleted = browser.post(f"{BASE}delete", {"ids": [ids["c.mp4"]]}).json["ids"]
    outside = tmp_path / "outside"
    outside.mkdir()
    shutil.rmtree(media / "sub")
    (media / "sub").symlink_to(outside, target_is_directory=True)
    assert browser.post(f"{BASE}deleted/change", {"ids": deleted}).status == 400
    assert not list(outside.iterdir())
    (media / "sub").unlink()
    assert browser.post(f"{BASE}deleted/change", {"ids": deleted}).json["count"] == 1
    assert (media / "sub" / "c.mp4").read_bytes() == b"sub/c.mp4"


@pytest.mark.parametrize("copy", [True, False])
def test_a_file_that_changes_meanwhile_stays(
    browser: Browser, gallery: GalleryAddon, media: Path, second: Path, ids: dict[str, int],
    monkeypatch: pytest.MonkeyPatch, copy: bool,
) -> None:  # fmt: skip
    real = paths.open_regular

    def shorter(path: Path) -> Any:
        """Between looking at a file and reading it, another program cuts it."""
        file, info = real(path)
        os.truncate(path, 2)
        return file, info

    def other_drive(self: Path, target: Path) -> Path:
        raise OSError(errno.EXDEV, "other drive")

    monkeypatch.setattr(changes, "open_regular", shorter)
    if not copy:
        monkeypatch.setattr(changes, "move_new", lambda source, final: other_drive(source, final))
    job = move(browser, gallery, [ids["a.jpg"]], second, copy=copy)
    assert job.state == FAILED and "changed in the meantime" in job.error
    assert (media / "a.jpg").exists() and files(second) == {}


def test_subtitles_go_next_to_their_video_and_replace_nothing(
    veil: Application, ids: dict[str, int], media: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inputs, ref = veil.addons.inputs, f"gallery:{ids['c.mp4']}"
    before = files(media)
    monkeypatch.setattr(inputs_module, "MAX_BESIDE", 4)
    for ending, data in ((".srt", b""), (".srt", b"12345"), (".mp4", b"1234"), ("/../x.srt", b"1234")):
        with pytest.raises(Problem):
            inputs.add_beside(ref, ending, data)
    with monkeypatch.context() as patch:
        patch.setattr(changes, "has_room", lambda folder, needed=0: False)
        with pytest.raises(Problem, match="disk space"):
            inputs.add_beside(ref, ".srt", b"1234")
    assert files(media) == before
    assert [inputs.add_beside(ref, ".srt", b"1234") for _ in range(2)] == ["c.2.srt", "c.3.srt"]
    assert files(media) == {**before, "media/sub/c.2.srt": b"1234", "media/sub/c.3.srt": b"1234"}
