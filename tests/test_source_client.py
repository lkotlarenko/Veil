# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from tests.helpers import GALLERY_THUMB, make_client, thumb_html
from veil_media.source import LISTING_CACHE_MAX, SourceError, SourceRegistry

PAGE = thumb_html(9000, GALLERY_THUMB).encode()


def test_cache_ignores_tag_order_and_protects_its_contents(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def get(url: str, timeout: float, dapi: bool = False) -> bytes:
        calls.append(url)
        return PAGE

    client = make_client("gallery")
    monkeypatch.setattr(client, "_get", get)
    first = client.fetch_listing(["tag_b", "tag_a"], 20)
    first[0][0]["tags"].append("changed_by_caller")
    second = client.fetch_listing(["tag_a", "tag_b"], 20)
    assert len(calls) == 1
    assert "changed_by_caller" not in second[0][0]["tags"]
    client.close()


def test_empty_pages_are_not_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def get(url: str, timeout: float, dapi: bool = False) -> bytes:
        calls.append(url)
        return b"<html>No posts found</html>"

    client = make_client("gallery")
    monkeypatch.setattr(client, "_get", get)
    assert client.fetch_listing(["rare"], 60)[0] == []
    assert client.fetch_listing(["rare"], 60)[0] == []
    assert len(calls) == 2
    client.close()


def test_identical_requests_share_one_download(monkeypatch: pytest.MonkeyPatch) -> None:
    started, release, calls = threading.Event(), threading.Event(), []

    def get(url: str, timeout: float, dapi: bool = False) -> bytes:
        calls.append(url)
        started.set()
        assert release.wait(5)
        return PAGE

    client = make_client("gallery")
    monkeypatch.setattr(client, "_get", get)
    with ThreadPoolExecutor(12) as pool:
        futures = [pool.submit(client.fetch_listing, ["same"], 80) for _ in range(12)]
        assert started.wait(5)
        release.set()
        assert all(len(future.result(5)[0]) == 1 for future in futures)
    assert len(calls) == 1
    client.close()


def test_closing_releases_waiting_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    started, release = threading.Event(), threading.Event()

    def get(url: str, timeout: float, dapi: bool = False) -> bytes:
        started.set()
        assert release.wait(5)
        return PAGE

    client = make_client("gallery")
    monkeypatch.setattr(client, "_get", get)
    with ThreadPoolExecutor(2) as pool:
        owner = pool.submit(client.fetch_listing, ["x"], 100)
        assert started.wait(5)
        client.close()
        with pytest.raises(SourceError, match="closed"):
            client.fetch_listing(["x"], 100)
        release.set()
        owner.result(5)


def test_cache_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    client = make_client("gallery")
    monkeypatch.setattr(client, "_get", lambda url, timeout, dapi=False: PAGE)
    for number in range(LISTING_CACHE_MAX + 12):
        client.fetch_listing([f"tag-{number}"], 0)
    assert len(client._listing_cache) == LISTING_CACHE_MAX
    assert client.evict_oldest_cache_fraction(0.5) == LISTING_CACHE_MAX // 2
    client.close()


def test_an_empty_registry_works() -> None:
    registry = SourceRegistry()
    assert registry.public_sources() == []
    with pytest.raises(SourceError, match="Unknown source"):
        registry.client("missing")
    registry.close()
