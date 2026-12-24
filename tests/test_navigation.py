# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The navigation bar: an own order, or the addons that are used most."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import Browser
from veil.app import ADDONS, Application
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.navigation import HALF_LIFE, MIGRATIONS, PAUSE, Navigation, place_new

USUAL = ["a", "b", "c", "d"]


class Clock:
    now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def bar(tmp_path: Path, clock: Clock) -> Iterator[Navigation]:
    database = Database(tmp_path / "veil.db")
    database.migrate({"navigation": MIGRATIONS})
    yield Navigation(database, lambda: USUAL, clock)
    database.close()


def test_an_own_order_stays(bar: Navigation) -> None:
    assert bar.public() == {"mode": "fixed", "order": USUAL, "hidden": [], "pinned": []}
    bar.change({"order": ["c", "a", "b", "d"], "hidden": ["b"]})
    assert bar.public() == {"mode": "fixed", "order": ["c", "a", "b", "d"], "hidden": ["b"], "pinned": []}
    bar.opened("d")
    assert bar.public()["order"] == ["c", "a", "b", "d"]


@pytest.mark.parametrize(("order", "known", "result"), [
    ([], USUAL, USUAL), (["d", "a"], USUAL, ["d", "a", "b", "c"]), (["c", "b", "a"], ["new", *USUAL], ["new", "c", "d", "b", "a"]),
    (["gone", "b"], ["b"], ["b"]), (["a"], [], []),
])  # fmt: skip
def test_new_addons_find_their_place(order: list[str], known: list[str], result: list[str]) -> None:
    assert place_new(order, known) == result


def test_an_addon_that_is_gone_leaves_no_gap(bar: Navigation) -> None:
    bar.change({"mode": "smart", "pinned": ["c", "b"], "hidden": ["c", "d"], "order": ["d", "c", "b", "a"]})
    bar._known = lambda: ["a", "b", "d"]
    assert bar.public() == {"mode": "smart", "order": ["b", "d", "a"], "pinned": ["b"], "hidden": ["d"]}
    bar._known = lambda: USUAL
    assert bar.public()["pinned"] == ["c", "b"], "it finds its place again when it comes back"


def test_the_most_used_come_first_and_old_use_fades(bar: Navigation, clock: Clock) -> None:
    bar.change({"mode": "smart"})
    for _ in range(4):
        bar.opened("d")
        clock.now += PAUSE
    bar.opened("c")
    assert bar.public()["order"] == ["d", "c", "a", "b"]
    clock.now += 4 * HALF_LIFE
    bar.opened("b")
    assert bar.public()["order"] == ["b", "d", "c", "a"], "four times two months ago is less than once today"
    bar.change({"pinned": ["a"]})
    assert bar.public()["order"] == ["a", "b", "d", "c"]
    bar.forget_use()
    assert bar.public()["order"] == USUAL


def test_going_back_and_forth_counts_once(bar: Navigation, clock: Clock) -> None:
    bar.change({"mode": "smart"})
    for _ in range(50):
        bar.opened("d")
    clock.now += PAUSE
    for _ in range(2):
        bar.opened("c")
        clock.now += PAUSE
    assert bar.public()["order"][:2] == ["c", "d"]


def test_a_clock_that_goes_back_does_no_harm(bar: Navigation, clock: Clock) -> None:
    bar.change({"mode": "smart"})
    bar.opened("d")
    clock.now -= 100 * HALF_LIFE
    bar.opened("d")
    bar.opened("c")
    clock.now += PAUSE
    bar.opened("c")
    assert bar._scores()["d"] == pytest.approx(2, abs=0.01)


def test_nothing_is_counted_without_the_wish(bar: Navigation, clock: Clock) -> None:
    bar.opened("d")
    assert bar._scores() == {}
    bar.change({"mode": "smart"})
    bar.opened("d")
    assert list(bar._scores()) == ["d"]
    bar.change({"mode": "fixed"})
    assert bar._scores() == {}, "the counts go with the wish"


@pytest.mark.parametrize("wanted", [
    {}, {"mode": "other"}, {"mode": None}, {"mode": ["fixed"]}, {"order": "ab"}, {"order": [1]}, {"order": ["a", "a"]}, {"order": ["unknown"]},
    {"hidden": [["a"]]}, {"pinned": {"a": 1}}, {"order": None}, {"hidden": ["a"] * 501}, {"score": 5},
])  # fmt: skip
def test_only_sensible_choices_are_kept(bar: Navigation, wanted: dict[str, Any]) -> None:
    with pytest.raises(Problem):
        bar.change(wanted)
    assert bar.public()["order"] == USUAL
    assert bar._database.read("SELECT * FROM navigation") == []


def test_every_device_gets_the_same_bar(veil: Application, browser: Browser) -> None:
    usual = [addon.id for addon in ADDONS]
    assert browser.get("/api/addons").json["bar"]["order"] == usual
    turned = [*usual[3:], *usual[:3]]
    told: list[str] = []
    veil.events.publish = lambda kind, data: told.append(kind)  # type: ignore[method-assign]
    reply = browser.post("/api/navigation", {"order": turned, "hidden": ["math"]})
    assert reply.json["bar"] == {"mode": "fixed", "order": turned, "hidden": ["math"], "pinned": []}
    assert told == ["addons"]
    assert browser.get("/api/addons").json["bar"]["order"] == turned
    assert {item["id"] for item in browser.get("/api/addons").json["addons"]} == set(usual), (
        "hidden is not off"
    )
    browser.post("/api/navigation", {"mode": "smart"})
    told.clear()
    assert browser.post("/api/navigation/opened", {"addon": "math"}).json["bar"]["order"][0] == "math"
    assert told == [], "the bar of other pages does not jump"
    assert browser.post("/api/navigation/opened", {"addon": "nothing"}).status == 404
    assert browser.post("/api/navigation/forget", {}).json["bar"]["order"] == turned
    veil.addons.switch("math", False)
    assert "math" in browser.get("/api/addons").json["bar"]["order"], "an addon that is off keeps its place"


@pytest.mark.parametrize("kept", [
    "nonsense", "[]", "7", '{"mode": 7}', '{"mode": ["smart"]}', '{"order": 7}', '{"order": [[]]}', '{"pinned": {"a": 1}}', '{"hidden": [7]}', '{"order": ["a", "a"]}',
    '{"more": 1}', "[" * 100_000,
], ids=range(12))  # fmt: skip
def test_strange_choices_in_the_database_do_no_harm(bar: Navigation, kept: str) -> None:
    """They can come from a backup that somebody else made."""
    bar._database.write("INSERT INTO navigation (only, choices) VALUES (1, ?)", kept)
    assert bar.public() == {"mode": "fixed", "order": USUAL, "hidden": [], "pinned": []}
    bar.change({"hidden": ["b"]})
    assert bar.public()["hidden"] == ["b"]


def test_strange_counts_in_the_database_do_no_harm(bar: Navigation) -> None:
    bar.change({"mode": "smart"})
    for addon, score in (("b", "many"), ("c", 1e999), ("a", -5)):
        bar._database.write(
            "INSERT INTO navigation_use (addon, score, at) VALUES (?, ?, 'then')", addon, score
        )
    assert bar.public()["order"] == USUAL
    bar.opened("d")
    bar.opened("b")
    assert bar.public()["order"] == ["b", "d", "a", "c"]
