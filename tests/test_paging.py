# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import pytest

from veil.core.paging import MAX_PAGE, Feed


def test_items_are_sent_once() -> None:
    feed = Feed({"n": n} for n in range(5))
    first = feed.page("", 3)
    assert [item["n"] for item in first["items"]] == [0, 1, 2]
    assert first["reset"] and first["more"]
    second = feed.page(first["cursor"], 3)
    assert [item["n"] for item in second["items"]] == [3, 4]
    assert not second["reset"] and not second["more"]
    assert feed.page(second["cursor"], 3)["items"] == []
    feed.items.append({"n": 5})
    assert feed.page(second["cursor"], 3)["items"] == [{"n": 5}]


@pytest.mark.parametrize("cursor", ["", "x", "x.1", ".", "{id}.", "{id}.-1", "{id}.²", "{id}." + "9" * 40])
def test_unknown_cursors_start_again(cursor: str) -> None:
    feed = Feed([{"n": 1}])
    page = feed.page(cursor.replace("{id}", feed.id))
    assert page["reset"] and page["items"] == [{"n": 1}]


def test_a_cursor_past_the_end_and_a_huge_limit_are_harmless() -> None:
    feed = Feed({"n": n} for n in range(MAX_PAGE + 10))
    assert feed.page(f"{feed.id}.99999")["items"] == []
    assert len(feed.page("", 10**9)["items"]) == MAX_PAGE
