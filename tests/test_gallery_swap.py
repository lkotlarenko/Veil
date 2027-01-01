# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A smaller file takes the place of an original. Whatever goes wrong, the original is never lost."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from tests.files import picture
from tests.helpers import Browser
from veil.addons.gallery import swapping
from veil.addons.gallery.addon import GalleryAddon
from veil.core import filing
from veil.core.errors import Problem
from veil.core.inputs import Seen

BASE = "/api/addons/gallery/"


@pytest.fixture
def media(gallery: GalleryAddon) -> Path:
    folder = gallery.context.folders("folders")[0]
    for item in folder.iterdir():
        item.unlink()
    (folder / "trip").mkdir()
    (folder / "photo.png").write_bytes(picture(1, 200, 200) + b"\0" * 5000)
    (folder / "trip" / "beach.jpeg").write_bytes(picture(2, 100, 100) + b"\0" * 5000)
    os.utime(folder / "photo.png", (1_500_000_000, 1_500_000_000))
    return folder


@pytest.fixture
def small(tmp_path: Path) -> Path:
    path = tmp_path / "made"
    path.write_bytes(picture(3, 20, 20))
    return path


def ids(gallery: GalleryAddon) -> dict[str, int]:
    gallery.index.scan(lambda: None, lambda seen: None)
    return {item["name"]: item["id"] for item in gallery.index.describe(gallery.index.find()) if item}


def swap(gallery: GalleryAddon, name: str, made: Path, ending: str, seen: Seen) -> str:
    return gallery.context._inputs.swap(f"gallery:{ids(gallery)[name]}", made, ending, seen)


def tree(folder: Path) -> dict[str, bytes]:
    return {str(path.relative_to(folder)): path.read_bytes() for path in folder.rglob("*") if path.is_file()}


def test_the_original_waits_in_the_recycle_bin_and_comes_back(gallery: GalleryAddon, browser: Browser, media: Path, small: Path) -> None:  # fmt: skip
    path = media / "photo.png"
    before, number = path.read_bytes(), ids(gallery)["photo.png"]
    browser.post(f"{BASE}mark", {"ids": [number], "add": ["sea"], "stars": 4})
    assert swap(gallery, "photo.png", small, ".webp", Seen.of(path)) == "photo.webp"
    assert not path.exists() and (media / "photo.webp").read_bytes() == small.read_bytes()
    assert (media / "photo.webp").stat().st_mtime == 1_500_000_000, "it keeps its place among the others"
    # The Gallery knows it at once: the same file with the same marks, only smaller.
    about = browser.get(f"{BASE}about/{number}").json
    assert (about["item"]["name"], about["item"]["size"], about["tags"], about["item"]["stars"]) == (
        "photo.webp", small.stat().st_size, ["sea"], 4,
    )  # fmt: skip
    (deleted,) = gallery.changes.deleted()
    assert deleted["name"] == "photo.png"
    assert gallery.changes.restore([deleted["id"]]) == 1
    assert path.read_bytes() == before and (media / "photo.webp").exists()


def test_the_same_kind_of_file_keeps_its_ending(gallery: GalleryAddon, media: Path, small: Path) -> None:
    path = media / "trip" / "beach.jpeg"
    before = path.read_bytes()
    assert swap(gallery, "beach.jpeg", small, ".jpg", Seen.of(path)) == "beach.jpeg"
    assert path.read_bytes() == small.read_bytes()
    assert gallery.changes.restore([gallery.changes.deleted()[0]["id"]]) == 1
    assert (media / "trip" / "beach (2).jpeg").read_bytes() == before, "nothing is ever written over"


def test_a_file_that_somebody_changed_is_refused(gallery: GalleryAddon, media: Path, small: Path) -> None:
    path = media / "photo.png"
    seen = Seen.of(path)
    path.write_bytes(path.read_bytes()[:-1] + b"x")
    before = tree(media)
    with pytest.raises(Problem, match="changed in the meantime"):
        swap(gallery, "photo.png", small, ".png", seen)
    with pytest.raises(Problem, match="changed in the meantime"):  # Another file has the number now.
        swap(gallery, "photo.png", small, ".png", Seen(media / "other.png", path.stat().st_size, path.stat().st_mtime_ns))  # fmt: skip
    assert tree(media) == before and gallery.changes.deleted() == []


@pytest.mark.parametrize("taken", ["photo.webp", "Photo.WEBP"])
def test_another_file_with_the_new_name_is_never_touched(gallery: GalleryAddon, media: Path, small: Path, taken: str) -> None:  # fmt: skip
    (media / taken).write_bytes(b"something else")
    before = tree(media)
    with pytest.raises(Problem, match="another file with the name"):
        swap(gallery, "photo.png", small, ".webp", Seen.of(media / "photo.png"))
    assert tree(media) == before


@pytest.mark.parametrize("size", [0, 1])
def test_only_a_smaller_file_with_a_content_is_taken(gallery: GalleryAddon, media: Path, small: Path, size: int) -> None:  # fmt: skip
    path = media / "photo.png"
    small.write_bytes(path.read_bytes() * size)
    before = tree(media)
    with pytest.raises(Problem, match="not smaller"):
        swap(gallery, "photo.png", small, ".png", Seen.of(path))
    assert tree(media) == before


@pytest.mark.parametrize("ending", ["", "png", ".p/g", ".../x", ".png/../x", ".PNG "])
def test_an_ending_is_never_a_way_to_somewhere_else(gallery: GalleryAddon, media: Path, small: Path, ending: str) -> None:  # fmt: skip
    with pytest.raises(Problem, match="cannot be replaced"):
        swap(gallery, "photo.png", small, ending, Seen.of(media / "photo.png"))


@pytest.mark.parametrize("ending", [".png", ".webp"])
def test_if_the_new_file_cannot_take_its_place_the_original_comes_back(gallery: GalleryAddon, media: Path, small: Path, ending: str, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    before, real, calls = tree(media), filing.move_new, []

    def broken(source: Path, final: Path) -> bool:
        calls.append(source)
        if len(calls) == 1:
            raise OSError("the drive is full")
        return real(source, final)

    monkeypatch.setattr(swapping, "move_new", broken)
    with pytest.raises(Problem):
        swap(gallery, "photo.png", small, ending, Seen.of(media / "photo.png"))
    assert tree(media) == before and gallery.changes.deleted() == []


def test_a_change_in_the_very_last_moment_is_noticed(gallery: GalleryAddon, media: Path, small: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    path, real = media / "photo.png", swapping.Swaps._copy

    def late(made: Path, original: Path) -> Path:
        part = real(made, original)
        path.write_bytes(b"new work of somebody")
        return part

    monkeypatch.setattr(swapping.Swaps, "_copy", staticmethod(late))
    with pytest.raises(Problem, match="changed in the meantime"):
        swap(gallery, "photo.png", small, ".png", Seen.of(path))
    assert path.read_bytes() == b"new work of somebody" and gallery.changes.deleted() == []


def test_a_power_cut_in_the_middle_leaves_the_original_in_the_recycle_bin(gallery: GalleryAddon, media: Path, small: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    before = (media / "photo.png").read_bytes()

    class PowerCut(BaseException):
        pass

    def cut(source: Path, final: Path) -> bool:
        raise PowerCut

    with monkeypatch.context() as patch:
        patch.setattr(swapping, "move_new", cut)
        with pytest.raises(PowerCut):
            swap(gallery, "photo.png", small, ".png", Seen.of(media / "photo.png"))
    (deleted,) = gallery.changes.deleted()
    assert gallery.changes.restore([deleted["id"]]) == 1
    assert (media / "photo.png").read_bytes() == before


@pytest.mark.skipif(os.name == "nt", reason="needs links")
def test_a_link_is_never_followed(gallery: GalleryAddon, media: Path, small: Path, tmp_path: Path) -> None:
    outside = media / "trip" / "real.png"
    outside.write_bytes(picture(5, 200, 200) + b"\0" * 9000)
    (media / "link.png").symlink_to(outside)
    names = ids(gallery)
    before = tree(media)
    if "link.png" in names:
        with pytest.raises(Problem):
            swap(gallery, "link.png", small, ".png", Seen.of(outside))
    assert tree(media) == before


def test_whole_folders_are_offered_without_their_place(gallery: GalleryAddon, media: Path) -> None:
    ids(gallery)
    inputs = gallery.context._inputs
    (top,) = inputs.folders()
    assert top.name == media.name and top.change and [name for _, name, _ in top.folders] == ["trip"]
    assert str(media) not in repr(top)
    page = inputs.below(top.id, ["image"], deep=True, limit=10)
    assert {(item["name"], item["inside"]) for item in page.items} == {
        ("photo.png", ""),
        ("beach.jpeg", "trip"),
    }
    assert inputs.below(top.id, ["image"], deep=False, limit=10).total == 1
    assert inputs.below(top.id, ["image"], deep=True, limit=1).total == 2
    inner = inputs.look_into(top.folders[0][0])
    assert inner.trail == [(top.id, media.name)]
    assert [item["inside"] for item in inputs.below(inner.id, ["image"], deep=True, limit=9).items] == [""]
    for wrong in (
        "",
        "gallery",
        "gallery:",
        "gallery:0",
        "gallery:-1",
        "gallery:99",
        "gallery:../..",
        "nobody:1",
    ):
        with pytest.raises(Problem):
            inputs.look_into(wrong)


def test_words_follow_the_smaller_file(gallery: GalleryAddon, media: Path, small: Path) -> None:
    texts, number = gallery.context.captions.store, str(ids(gallery)["photo.png"])
    old = texts.print_of("gallery", number, media / "photo.png")
    texts.write(old, "plain", "en", "A lighthouse.", "test")
    texts.print_of("gallery", number, media / "photo.png")
    swap(gallery, "photo.png", small, ".webp", Seen.of(media / "photo.png"))
    new = texts.print_of("gallery", number, media / "photo.webp")
    assert new != old and texts.all(new)[0]["text"] == "A lighthouse."


def test_in_a_folder_only_to_look_at_nothing_is_replaced(gallery: GalleryAddon, media: Path, small: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    """The Gallery refuses by itself, whatever the addon with the smaller file has checked."""
    before = tree(media)
    monkeypatch.setattr(type(gallery.context.rights), "may_change", lambda self, path: False)
    with pytest.raises(Problem) as refused:
        swap(gallery, "photo.png", small, ".webp", Seen.of(media / "photo.png"))
    assert refused.value.status == 403
    assert tree(media) == before and gallery.changes.deleted() == []
