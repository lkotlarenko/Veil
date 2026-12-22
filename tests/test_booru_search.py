# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import pytest

from tests.helpers import GALLERY_THUMB, open_api_page, page_offset, thumb_html
from veil.addons.booru.addon import BooruAddon
from veil.addons.booru.search import WINDOW_PAGES, BooruSearch
from veil.core.contract import Call

Getter = Callable[[str, float, str], bytes]


def serve(
    booru: BooruAddon, monkeypatch: pytest.MonkeyPatch, source_id: str, page: Callable[[str], bytes]
) -> list[int]:
    """Answer listing requests with ``page`` and record the requested offsets."""
    offsets: list[int] = []

    def get(url: str, timeout: float, accept: str = "") -> bytes:
        offsets.append(page_offset(url))
        return page(url)

    monkeypatch.setattr(booru.sources.clients[source_id], "_get", get)
    return offsets


def new_state(booru: BooruAddon) -> BooruSearch:
    return BooruSearch(booru.sources.clients)


def manual_state(booru: BooruAddon, monkeypatch: pytest.MonkeyPatch) -> BooruSearch:
    """A search whose background worker is run by the test instead of a thread."""
    state = new_state(booru)
    monkeypatch.setattr(state, "_start_worker", lambda generation: None)
    return state


def reach_end(state: BooruSearch) -> None:
    state.maybe_fill(len(state.queue) - 1)
    state._fill_worker(state.generation)


def wait_until_idle(state: BooruSearch) -> None:
    deadline = time.monotonic() + 5
    while (state._worker_running) and time.monotonic() < deadline:
        time.sleep(0.005)


def test_search_fetches_one_page_then_a_small_batch_near_the_end(
    booru: BooruAddon, monkeypatch: pytest.MonkeyPatch
) -> None:
    offsets = serve(booru, monkeypatch, "openapi", lambda url: open_api_page(url, 21))
    state = new_state(booru)
    state.start_search("openapi", ["cats"], [], False)
    assert offsets == [0]
    assert state.pending_pids == []
    state.maybe_fill(19)
    wait_until_idle(state)
    assert len(offsets) <= 1 + WINDOW_PAGES


def test_every_page_of_a_large_result_is_reachable(
    booru: BooruAddon, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve(booru, monkeypatch, "openapi", lambda url: open_api_page(url, 2400))
    state = manual_state(booru, monkeypatch)
    state.start_search("openapi", ["cats"], [], False)
    for _ in range(200):
        if state.exhausted:
            break
        reach_end(state)
    assert len(state.queue) == 2400
    assert state.last_pid == 2380


def test_html_pages_are_requested_in_order(booru: BooruAddon, monkeypatch: pytest.MonkeyPatch) -> None:
    def page(url: str) -> bytes:
        offset = page_offset(url)
        near = (offset + 20, offset + 40, offset + 60)
        nav = "".join(f'<a href="index.php?page=post&amp;s=list&amp;pid={n}">{n}</a>' for n in near)
        # A wrong "last page" link must not stop the search.
        stale = '<a title="last page" href="index.php?page=post&amp;s=list&amp;pid=60">last</a>'
        return (thumb_html(950000 + offset, GALLERY_THUMB) + nav + stale).encode()

    offsets = serve(booru, monkeypatch, "gallery", page)
    state = manual_state(booru, monkeypatch)
    state.start_search("gallery", ["cats"], [], False)
    for _ in range(5):
        reach_end(state)
    assert offsets == list(range(0, 220, 20))
    assert not state.exhausted


def test_a_failed_page_is_retried_without_blocking_later_pages(
    booru: BooruAddon, monkeypatch: pytest.MonkeyPatch
) -> None:
    failing = {40}

    def page(url: str) -> bytes:
        if page_offset(url) * 20 in failing:
            raise TimeoutError("synthetic timeout")
        return open_api_page(url, 200)

    serve(booru, monkeypatch, "openapi", page)
    state = manual_state(booru, monkeypatch)
    state.start_search("openapi", ["cats"], [], False)
    generation = state.generation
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
    booru: BooruAddon, monkeypatch: pytest.MonkeyPatch
) -> None:
    def page(url: str) -> bytes:
        if page_offset(url):
            raise TimeoutError("synthetic timeout")
        return open_api_page(url, 5000)

    serve(booru, monkeypatch, "openapi", page)
    state = manual_state(booru, monkeypatch)
    state.start_search("openapi", ["cats"], [], True)
    assert len(state.feed.items) == 20
    assert state.error is None


def test_an_old_response_cannot_change_a_newer_search(booru: BooruAddon) -> None:
    state = new_state(booru)
    state.generation = 2
    old = [{"id": "old", "url": "https://gallery.example/old"}]
    assert not state._install_page(1, 20, old, 100, True)
    assert state.queue == []
    assert state._install_page(2, 20, [{"id": "new", "url": "https://gallery.example/new"}], 100, True)
    assert [item["id"] for item in state.queue] == ["new"]


def test_status_works_before_any_search(booru: BooruAddon) -> None:
    state = new_state(booru)
    state.maybe_fill(-1)
    status = state.status()
    assert status["count"] == 0
    assert status["estimated_total"] is None


def test_avoided_tags_start_a_new_list_and_can_be_undone(
    booru: BooruAddon, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve(booru, monkeypatch, "openapi", lambda url: open_api_page(url, 5))
    state = manual_state(booru, monkeypatch)
    state.start_search("openapi", ["cats"], [], False)
    first = state.feed.page("")
    state.update_filters(["tag_1", "tag_2"], None)
    second = state.feed.page(first["cursor"])
    assert second["reset"] and len(second["items"]) == 3
    state.update_filters(["tag_2", "tag_1"], None)
    assert not state.feed.page(second["cursor"])["reset"], "the same tags change nothing"
    state.update_filters([], None)
    assert len(state.feed.items) == 5


def test_a_new_filter_wins_over_a_search_that_started_with_the_old_one(
    booru: BooruAddon, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The page sends both at the same time, so the search may read the filter just before it changes."""
    serve(booru, monkeypatch, "openapi", lambda url: open_api_page(url, 5))
    state = manual_state(booru, monkeypatch)
    source = {"source": "openapi"}
    begin = state.start_search

    def filter_changes_first(*arguments: Any, **options: Any) -> None:
        booru.avoid(Call({**source, "tags": ["tag_1"]}, state=state))
        begin(*arguments, **options)

    monkeypatch.setattr(state, "start_search", filter_changes_first)
    reply = booru.search(Call({**source, "tags": "cats"}, state=state))
    assert (reply["count"], reply["hidden"]) == (4, 1)  # type: ignore[index]
    assert not any("tag_1" in item["tags"] for item in reply["items"])  # type: ignore[index]

    def rating_changes_first(*arguments: Any, **options: Any) -> None:
        booru.set_rating(Call({"rating": "Only safe posts"}, state=state))
        begin(*arguments, **options)

    monkeypatch.setattr(state, "start_search", rating_changes_first)
    booru.search(Call({**source, "tags": "cats"}, state=state))
    assert state.ratings == frozenset({"safe"})
