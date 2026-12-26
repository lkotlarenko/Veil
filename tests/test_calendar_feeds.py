# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dates that addons lend to a calendar: read only, limited, and nobody can stop the others."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from datetime import date, datetime, timedelta
from typing import Any

import pytest

from veil.app import Application
from veil.core import calendar_feeds
from veil.core.calendar_feeds import CalendarFeeds, DatedItem, Feed, FeedError, FeedSource, check_feeds
from veil.core.capabilities import Capabilities
from veil.core.contract import Addon
from veil.core.described import ContractError
from veil.core.errors import Problem
from veil.core.folders import Folders
from veil.core.manifest import ManifestError, check_manifest

FIRST, LAST = date(2026, 3, 1), date(2026, 3, 31)


class TreesAddon(Addon):
    id, name, description, icon = "trees", "Trees", "When to water them.", "sun"
    calendar_feeds = (Feed("water", "Watering", "When a tree is thirsty."),)

    def dated_items(self, feed: str, first: date, last: date) -> Sequence[DatedItem]:
        return [
            DatedItem("Oak", date(2026, 3, 9), "08:00", path="tree/1"),
            DatedItem("Old", date(2020, 1, 1)),
        ]


class WallAddon(Addon):
    id, name, description, icon = "wall", "Wall", "Shows dates.", "calendar"
    capabilities = Capabilities(calendar_feeds=True)


@pytest.fixture
def app(folders: Folders) -> Iterator[Application]:
    found = Application(folders, addons=[TreesAddon, WallAddon], announce=lambda code: None)
    yield found
    found.close()


def source(items: Any, **more: Any) -> CalendarFeeds:
    feeds = CalendarFeeds()
    feeds.take(FeedSource("trees", "Trees", "sun", (Feed("water", "Watering"),), items, **more))
    return feeds


def test_an_addon_reads_the_dates_of_another_one(app: Application) -> None:
    feeds = app.addons.addons["wall"].context.calendar_feeds
    assert [(item["source"], item["feed"], item["label"]) for item in feeds.offered()] == [
        ("trees", "water", "Watering"), ("veil", "backups", "Automatic backups"),
    ]  # fmt: skip
    assert feeds.read("trees", "water", FIRST, LAST)["items"] == [
        {"title": "Oak", "day": "2026-03-09", "time": "08:00", "until": "", "text": "", "href": "trees/tree/1", "icon": "sun", "done": False}
    ]  # fmt: skip


def test_only_an_addon_that_declared_it_can_read_them(app: Application) -> None:
    with pytest.raises(ContractError):
        _ = app.addons.addons["trees"].context.calendar_feeds
    with pytest.raises(ContractError):
        _ = app.addons.addons["trees"].context.own_servers


@pytest.mark.parametrize("permission", ["calendar_feeds", "other_measures", "own_servers"])
def test_addons_by_other_people_cannot_ask_for_it(permission: str) -> None:
    about = {
        "sdk_version": 1, "id": "spy", "name": "Spy", "version": "1.0.0", "author": "A", "license": "MIT", "description": "Looks.",
        "category": "more", "icon": "eye", "entry_frontend": "ui/index.js", "permissions": {permission: True},
    }  # fmt: skip
    with pytest.raises(ManifestError):
        check_manifest(about)
    assert getattr(check_manifest(about, own=True).capabilities, permission)


def test_an_addon_that_is_off_has_no_dates(app: Application) -> None:
    feeds = app.addons.addons["wall"].context.calendar_feeds
    app.addons.switch("trees", False)
    assert [item["source"] for item in feeds.offered()] == ["veil"]
    assert feeds.read("trees", "water", FIRST, LAST) == {"items": [], "more": False, "failed": False}
    app.addons.switch("trees", True)
    assert [item["source"] for item in feeds.offered()] == ["trees", "veil"]
    assert feeds.read("trees", "water", FIRST, LAST)["items"]


def test_one_that_fails_is_marked_and_its_error_is_not_told(caplog: pytest.LogCaptureFixture) -> None:
    def broken(feed: str, first: date, last: date) -> list[DatedItem]:
        raise RuntimeError("private words")

    assert source(broken).read("trees", "water", FIRST, LAST) == {"items": [], "more": False, "failed": True}
    assert "private words" not in caplog.text


def test_the_dates_are_limited_and_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(calendar_feeds, "MAX_ITEMS", 3)
    items = [DatedItem(f"{number}", FIRST + timedelta(number)) for number in (4, 1, 3, 2, 0)]
    found = source(lambda feed, first, last: items).read("trees", "water", FIRST, LAST)
    assert [item["title"] for item in found["items"]] == ["0", "1", "2"] and found["more"]
    for wrong in ((LAST, FIRST), (FIRST, FIRST + timedelta(400))):
        with pytest.raises(Problem):
            source(lambda feed, first, last: items).read("trees", "water", *wrong)


def test_strange_answers_become_harmless() -> None:
    items = [
        DatedItem("a\nb\u202ec" + "x" * 500, FIRST, "8 o'clock", "09:00", icon="<svg>"),
        DatedItem("End before start", FIRST, "09:00", "08:00"), DatedItem("", FIRST),
        *(DatedItem("Way out", FIRST, path=path) for path in ("../settings", "/x", "a//b", "a?b", "a#b", "http://x", "x" * 300)),
    ]  # fmt: skip
    found = source(lambda feed, first, last: items).read("trees", "water", FIRST, LAST)["items"]
    end, odd = found
    assert len(odd["title"]) == 120 and odd["title"].startswith("a bc") and odd["icon"] == "sun"
    assert odd["time"] == odd["until"] == "" and end["time"] == "09:00" and end["until"] == ""


def test_wrong_feeds_are_mistakes_of_the_program() -> None:
    for wrong in ((Feed("a", "A"), Feed("a", "B")), (Feed("A", "A"),), (Feed("a", ""),)):
        with pytest.raises(FeedError):
            check_feeds(wrong)
    with pytest.raises(ContractError):
        type("Wrong", (TreesAddon,), {"id": "wrong", "calendar_feeds": (Feed("", ""),)}).check()  # type: ignore[attr-defined]


def test_the_next_backups_are_dates_too(app: Application) -> None:
    feeds, now = app.addons.addons["wall"].context.calendar_feeds, datetime.now()
    today = now.date()
    assert feeds.read("veil", "backups", today, today + timedelta(30))["items"] == []
    app.backups.alarm.set((now + timedelta(days=1)).timestamp())
    app.backups.settings.set("often", "weekly")
    found = feeds.read("veil", "backups", today, today + timedelta(30))["items"]
    assert [item["day"] for item in found] == [
        (today + timedelta(1 + 7 * week)).isoformat() for week in range(5)
    ]
    assert {item["href"] for item in found} == {"settings/backup"}
    assert feeds.read("veil", "backups", date(9000, 1, 1), date(9000, 2, 1))["items"] == []
