# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Math: what the server remembers. The calculations themselves are tested in a browser."""

from __future__ import annotations

from typing import Any

import pytest

from tests.helpers import Browser
from veil.addons.math.memory import MAX_HISTORY, MAX_NAMES

API = "/api/addons/math"


def state(browser: Browser) -> dict[str, Any]:
    return browser.get(f"{API}/state").json


def add(browser: Browser, text: Any = "1+1", value: Any = "2/1", name: Any = "") -> int:
    return browser.post(f"{API}/calculated", {"text": text, "value": value, "name": name}).status


def test_calculations_and_names_are_the_same_on_every_device(browser: Browser) -> None:
    assert state(browser)["prefs"] == {
        "decimal": "auto", "degrees": True, "pinned": [], "hidden": [], "order": [],
    }  # fmt: skip
    assert (
        add(browser)
        == add(browser, "rent = 850", "850/1", "rent")
        == add(browser, "2^0.5", "1.4142135623730951")
        == 200
    )
    found = state(browser)
    assert [line["text"] for line in found["history"]] == ["2^0.5", "rent = 850", "1+1"]
    assert found["names"] == {"rent": "850/1"}
    add(browser, "rent = 900", "900/1", "rent")
    assert state(browser)["names"] == {"rent": "900/1"}
    assert browser.post(f"{API}/forget", {"what": "history"}).json["names"] == {"rent": "900/1"}
    assert browser.post(f"{API}/forget", {"what": "name", "name": "rent"}).json["names"] == {}
    assert state(browser)["history"] == []


def test_only_the_newest_calculations_are_kept(browser: Browser) -> None:
    for number in range(MAX_HISTORY + 5):
        assert add(browser, str(number), f"{number}/1") == 200
    history = state(browser)["history"]
    assert len(history) == MAX_HISTORY and history[0]["text"] == str(MAX_HISTORY + 4)


def test_there_is_a_limit_for_names(browser: Browser) -> None:
    for number in range(MAX_NAMES):
        assert add(browser, "1", "1/1", f"n{number}") == 200
    assert add(browser, "1", "1/1", "more") == 400
    assert add(browser, "2", "2/1", "n0") == 200
    found = state(browser)
    assert len(found["names"]) == MAX_NAMES and "more" not in found["names"] and found["names"]["n0"] == "2/1"
    assert len(found["history"]) == MAX_NAMES + 1


@pytest.mark.parametrize(
    "wrong",
    [{"text": ""}, {"text": " "}, {"text": None}, {"text": "1" * 1201}, {"text": "1\n2"}, {"text": "1\x00"}, {"value": None}, {"value": "alert(1)"},
     {"value": "1/0"}, {"value": "1/02"}, {"value": "NaN"}, {"value": "Infinity"}, {"value": "1e9999"}, {"value": "9" * 201 + "/1"}, {"value": "1/1\n"},
     {"value": "٣/1"}, {"value": 2}, {"name": "Rent"}, {"name": "a b"}, {"name": "__proto__"}, {"name": "a" * 21}, {"name": None}, {"name": "x", "value": ""}],
)  # fmt: skip
def test_strange_calculations_are_refused(browser: Browser, wrong: dict[str, Any]) -> None:
    assert add(browser, **wrong) == 400
    found = state(browser)
    assert found["history"] == [] and found["names"] == {}


def test_a_very_long_result_is_kept_without_its_value(browser: Browser) -> None:
    assert add(browser, "3000!", "") == 200
    assert state(browser)["history"][0]["value"] == ""


def test_tools_stay_as_they_were_arranged(browser: Browser) -> None:
    prefs = {
        "decimal": ",",
        "degrees": False,
        "pinned": ["three"],
        "hidden": ["loan"],
        "order": ["three", "loan"],
    }
    assert browser.post(f"{API}/prefs", {"prefs": prefs}).json["prefs"] == prefs
    assert browser.post(f"{API}/prefs", {"prefs": {"pinned": []}}).json["prefs"] == {**prefs, "pinned": []}


@pytest.mark.parametrize(
    "prefs",
    [None, {}, [], {"other": 1}, {"decimal": ";"}, {"decimal": None}, {"degrees": 1}, {"pinned": "three"}, {"pinned": ["a", "a"]}, {"hidden": [1]},
     {"order": ["<b>"]}, {"order": ["x" * 31]}, {"order": [f"t{number}" for number in range(101)]}, {"degrees": True, "order": None}],
)  # fmt: skip
def test_strange_choices_are_refused(browser: Browser, prefs: Any) -> None:
    before = state(browser)["prefs"]
    assert browser.post(f"{API}/prefs", {"prefs": prefs}).status == 400
    assert state(browser)["prefs"] == before


@pytest.mark.parametrize(
    "wish", [{}, {"what": "all"}, {"what": "name"}, {"what": "name", "name": 5}, {"what": ["history"]}]
)
def test_strange_wishes_forget_nothing(browser: Browser, wish: dict[str, Any]) -> None:
    add(browser, "1", "1/1", "a")
    assert browser.post(f"{API}/forget", wish).status == 400
    assert state(browser)["names"] == {"a": "1/1"}


def test_nothing_is_open_to_strangers(server: Browser) -> None:
    assert server.get(f"{API}/state").status == 401
    assert server.post(f"{API}/calculated", {"text": "1", "value": "1/1"}).status in {401, 403}
