# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

from pathlib import Path

import pytest

from veil.addons.gallery.library import iter_media, resolve_relative


@pytest.fixture
def media(tmp_path: Path) -> Path:
    root = tmp_path / "media"
    (root / "sub").mkdir(parents=True)
    (root / "ok.jpg").write_bytes(b"x")
    (root / "secret.txt").write_text("no", encoding="utf-8")
    (root / "sub" / "clip.mp4").write_bytes(b"x")
    (tmp_path / "outside.jpg").write_bytes(b"x")
    return root


def test_only_media_files_are_listed(media: Path) -> None:
    entries = list(iter_media(media))
    assert {entry["relative"] for entry in entries} == {"ok.jpg", "sub/clip.mp4"}
    assert not any(str(media) in str(entry) for entry in entries), "real paths must stay private"


@pytest.mark.parametrize(
    "path", ["../outside.jpg", "sub/../../outside.jpg", "/etc/passwd", "", "a\0.jpg", "secret.txt"]
)
def test_paths_outside_the_folder_are_rejected(media: Path, path: str) -> None:
    assert resolve_relative(media, path) is None


def test_symbolic_links_cannot_leave_the_folder(media: Path) -> None:
    try:
        (media / "escape.jpg").symlink_to(media.parent / "outside.jpg")
        (media / "folder").symlink_to(media.parent, target_is_directory=True)
    except OSError:
        pytest.skip("this account cannot create symbolic links")
    assert resolve_relative(media, "escape.jpg") is None
    assert resolve_relative(media, "folder/outside.jpg") is None
    assert {entry["relative"] for entry in iter_media(media)} == {"ok.jpg", "sub/clip.mp4"}
