# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.helpers import GALLERY_THUMB, open_api_page, page_offset, thumb_html
from veil_media.application import Application
from veil_media.search import LOCAL_BATCH_SIZE, WINDOW_PAGES, SearchState

Getter = Callable[[str, float, bool], bytes]


def serve(
    veil: Application, monkeypatch: pytest.MonkeyPatch, source_id: str, page: Callable[[str], bytes]
) -> list[int]:
    """Answer listing requests with ``page`` and record the requested offsets."""
    offsets: list[int] = []

    def get(url: str, timeout: float, dapi: bool = False) -> bytes:
        offsets.append(page_offset(url))
        return page(url)

    monkeypatch.setattr(veil.registry.clients[source_id], "_get", get)
    return offsets


def new_state(veil: Application) -> SearchState:
    return SearchState(veil.registry.clients, veil.config.local_root)


def manual_state(veil: Application, monkeypatch: pytest.MonkeyPatch) -> SearchState:
    """A search whose background worker is run by the test instead of a thread."""
    state = new_state(veil)
    monkeypatch.setattr(state, "_start_worker", lambda generation: None)
    return state


def reach_end(state: SearchState) -> None:
    state.maybe_fill(len(state.queue) - 1)
    state._fill_worker(state.generation)


def wait_until_idle(state: SearchState) -> None:
    deadline = time.monotonic() + 5
    while (state._worker_running or state._local_worker_running) and time.monotonic() < deadline:
        time.sleep(0.005)


def test_search_fetches_one_page_then_a_small_batch_near_the_end(
    veil: Application, monkeypatch: pytest.MonkeyPatch
) -> None:
    offsets = serve(veil, monkeypatch, "openapi", lambda url: open_api_page(url, 21))
    state = new_state(veil)
    snapshot = state.start_search("openapi", ["cats"], [], False)
    assert offsets == [0]
    assert snapshot["pending_pages"] == 0
    state.maybe_fill(19)
    wait_until_idle(state)
    assert len(offsets) <= 1 + WINDOW_PAGES


def test_every_page_of_a_large_result_is_reachable(
    veil: Application, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve(veil, monkeypatch, "openapi", lambda url: open_api_page(url, 2400))
    state = manual_state(veil, monkeypatch)
    state.start_search("openapi", ["cats"], [], False)
    for _ in range(200):
        if state.exhausted:
            break
        reach_end(state)
    assert len(state.queue) == 2400
    assert state.last_pid == 2380


def test_html_pages_are_requested_in_order(veil: Application, monkeypatch: pytest.MonkeyPatch) -> None:
    def page(url: str) -> bytes:
        offset = page_offset(url)
        near = (offset + 20, offset + 40, offset + 60)
        nav = "".join(f'<a href="index.php?page=post&amp;s=list&amp;pid={n}">{n}</a>' for n in near)
        # A wrong "last page" link must not stop the search.
        stale = '<a title="last page" href="index.php?page=post&amp;s=list&amp;pid=60">last</a>'
        return (thumb_html(950000 + offset, GALLERY_THUMB) + nav + stale).encode()

    offsets = serve(veil, monkeypatch, "gallery", page)
    state = manual_state(veil, monkeypatch)
    state.start_search("gallery", ["cats"], [], False)
    for _ in range(5):
        reach_end(state)
    assert offsets == list(range(0, 220, 20))
    assert not state.exhausted


def test_a_failed_page_is_retried_without_blocking_later_pages(
    veil: Application, monkeypatch: pytest.MonkeyPatch
) -> None:
    failing = {40}

    def page(url: str) -> bytes:
        if page_offset(url) * 20 in failing:
            raise TimeoutError("synthetic timeout")
        return open_api_page(url, 200)

    serve(veil, monkeypatch, "openapi", page)
    state = manual_state(veil, monkeypatch)
    generation = state.start_search("openapi", ["cats"], [], False)["generation"]
    assert not state._fetch(generation, 40)
    assert state.retry_pids == [40]
    assert state._retry_at > time.monotonic()
    state._schedule_forward_pages()
    assert min(state.pending_pids) > 40
    failing.clear()
    state._retry_at = 0
    state._fill_worker(generation)
    assert 40 in state.visited_pids


def test_a_failed_random_page_keeps_the_first_page(
    veil: Application, monkeypatch: pytest.MonkeyPatch
) -> None:
    def page(url: str) -> bytes:
        if page_offset(url):
            raise TimeoutError("synthetic timeout")
        return open_api_page(url, 5000)

    serve(veil, monkeypatch, "openapi", page)
    snapshot = manual_state(veil, monkeypatch).start_search("openapi", ["cats"], [], True)
    assert len(snapshot["items"]) == 20
    assert snapshot["error"] is None


def test_an_old_response_cannot_change_a_newer_search(veil: Application) -> None:
    state = new_state(veil)
    state.generation = 2
    old = [{"id": "old", "url": "https://gallery.example/old"}]
    assert not state._install_page(1, 20, old, 100, True)
    assert state.queue == []
    assert state._install_page(2, 20, [{"id": "new", "url": "https://gallery.example/new"}], 100, True)
    assert [item["id"] for item in state.queue] == ["new"]


def test_snapshot_works_before_any_search(veil: Application) -> None:
    snapshot = new_state(veil).snapshot()
    assert snapshot["items"] == []
    assert snapshot["estimated_total"] is None


def test_local_folders_are_read_in_small_batches(tmp_path: Path) -> None:
    for number in range(300):
        (tmp_path / f"clip-{number:03d}.jpg").write_bytes(b"x")
    state = SearchState({}, lambda: tmp_path)
    assert len(state.start_local([])["items"]) == 120
    state.maybe_fill(119)
    wait_until_idle(state)
    assert len(state.local_catalog) == 120 + LOCAL_BATCH_SIZE
    assert state.local_has_more
