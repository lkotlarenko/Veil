# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Numbers of each day that addons lend to others: read only, and private ones stay where they are."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from datetime import date, timedelta

import pytest

from veil.app import Application
from veil.core.capabilities import Capabilities
from veil.core.contract import Addon
from veil.core.described import ContractError
from veil.core.folders import Folders
from veil.core.measures import (  # fmt: skip
    DAY,
    EVER,
    MONTH,
    WEEK,
    YEAR,
    Measure,
    MeasureError,
    Measures,
    MeasureSource,
    check_measures,
    grouped,
    step_for,
)

FIRST, LAST = date(2026, 3, 1), date(2026, 3, 31)


class TreesAddon(Addon):
    id, name, description, icon = "trees", "Trees", "How they grow.", "sun"
    measures = (
        Measure("height", "Height", "cm", path="tree/1"),
        Measure("money", "What it cost", private=True),
    )

    def measured(self, measure: str, first: date, last: date) -> Mapping[date, float]:
        return {date(2026, 3, 9): 4, date(2026, 3, 2): 3, date(2020, 1, 1): 1, date(2026, 3, 3): float("nan")}


class WallAddon(Addon):
    id, name, description, icon = "wall", "Wall", "Shows numbers.", "calendar"
    capabilities = Capabilities(other_measures=True)
    measures = (Measure("own", "Own"),)

    def measured(self, measure: str, first: date, last: date) -> Mapping[date, float]:
        raise ValueError("private words")


@pytest.fixture
def app(folders: Folders) -> Iterator[Application]:
    found = Application(folders, addons=[TreesAddon, WallAddon], announce=lambda code: None)
    yield found
    found.close()


def test_an_addon_reads_the_numbers_of_another_one(app: Application) -> None:
    others = app.addons.addons["wall"].context.other_measures
    assert [(one["source"], one["measure"], one["href"]) for one in others.offered()] == [
        ("trees", "height", "trees/tree/1")
    ]
    found = others.read("trees", "height", FIRST, LAST)
    assert found is not None
    assert list(found.items()) == [(date(2026, 3, 2), 3.0), (date(2026, 3, 9), 4.0)], (
        "in order, and only what was asked"
    )


def test_what_is_private_only_reaches_the_statistics(app: Application) -> None:
    assert app.addons.addons["wall"].context.other_measures.read("trees", "money", FIRST, LAST) is None
    assert app.addons.measures.read("trees", "money", FIRST, LAST)


def test_only_an_addon_that_declared_it_gets_them(app: Application) -> None:
    with pytest.raises(ContractError):
        _ = app.addons.addons["trees"].context.other_measures


def test_a_failure_stops_nobody_and_tells_nothing(app: Application, caplog: pytest.LogCaptureFixture) -> None:
    assert app.addons.measures.read("wall", "own", FIRST, LAST) is None
    assert "private words" not in caplog.text


def test_an_addon_that_is_switched_off_has_none(app: Application) -> None:
    others = app.addons.addons["wall"].context.other_measures
    app.addons.switch("trees", False)
    assert others.offered() == []
    assert others.read("trees", "height", FIRST, LAST) is None


def test_measures_have_to_be_declared_well() -> None:
    for wrong in ((Measure("", "x"),), (Measure("a", ""),), (Measure("a", "x"), Measure("a", "y")), (Measure("a", "x", path="../b"),)):  # fmt: skip
        with pytest.raises(MeasureError):
            check_measures(wrong)
        with pytest.raises(MeasureError):
            Measures().take(MeasureSource("x", "X", "sun", wrong, lambda measure, first, last: {}))


def test_days_become_weeks_months_and_years() -> None:
    values = {date(2026, 3, 1): 2.0, date(2026, 3, 2): 4.0, date(2026, 3, 8): 6.0}
    assert grouped(values, date(2026, 3, 1), date(2026, 3, 3), DAY, mean=True)[1:] == [(date(2026, 3, 2), 4.0), (date(2026, 3, 3), None)]  # fmt: skip
    assert grouped(values, FIRST, date(2026, 3, 9), WEEK, mean=False) == [(date(2026, 2, 23), 2.0), (date(2026, 3, 2), 10.0), (date(2026, 3, 9), 0.0)]  # fmt: skip
    assert grouped(values, FIRST, LAST, MONTH, mean=True) == [(date(2026, 3, 1), 4.0)]
    assert [day.year for day, _ in grouped({}, date(2023, 5, 1), LAST, YEAR, mean=False)] == [2023, 2024, 2025, 2026]  # fmt: skip


@pytest.mark.parametrize("days", [1, 7, 30, 31, 90, 365, 1500, 5000, (LAST - EVER).days + 1])
def test_a_chart_never_gets_too_many_columns(days: int) -> None:
    first = LAST - timedelta(days=days - 1)
    assert 1 <= len(grouped({}, first, LAST, step_for(first, LAST), mean=False)) <= 130
