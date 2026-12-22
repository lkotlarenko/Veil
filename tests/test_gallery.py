# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

from pathlib import Path

import pytest

from tests.helpers import wait_for
from veil.addons.gallery.browse import BATCH, FIRST_BATCH, GalleryBrowse
from veil.core.errors import Problem


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    for number in range(300):
        (tmp_path / f"clip-{number:03d}.jpg").write_bytes(b"x")
    return tmp_path


def test_folders_are_read_in_small_batches(folder: Path) -> None:
    state = GalleryBrowse(lambda: folder)
    state.start()
    assert len(state.feed.items) == FIRST_BATCH
    state.fill(0)
    assert not state.loading, "far from the end, nothing is read"
    state.fill(FIRST_BATCH - 1)
    wait_for(lambda: not state.loading)
    assert len(state.catalog) == FIRST_BATCH + BATCH
    assert state.has_more


def test_a_search_goes_on_until_every_file_was_seen(folder: Path) -> None:
    state = GalleryBrowse(lambda: folder)
    state.start()
    cursor = state.feed.page("")["cursor"]
    state.set_query("CLIP-29")
    assert state.feed.page(cursor)["reset"]
    for _ in range(5):
        wait_for(lambda: not state.loading)
        state.fill(-1)
    assert sorted(item["name"] for item in state.feed.items) == [f"clip-29{n}.jpg" for n in range(10)]
    state.set_query("nothing like this")
    assert state.status()["error"] == "No file matches your search."


def test_a_random_file_does_not_send_the_list_again(folder: Path) -> None:
    state = GalleryBrowse(lambda: folder)
    state.start()
    cursor = state.feed.page("")["cursor"]
    assert 0 <= state.random() < FIRST_BATCH
    assert state.feed.page(cursor)["items"] == []


def test_without_a_folder_the_user_is_told_what_to_do() -> None:
    state = GalleryBrowse(lambda: None)
    with pytest.raises(Problem, match="Settings"):
        state.start()
    with pytest.raises(Problem, match="Open your files first"):
        state.set_query("x")
