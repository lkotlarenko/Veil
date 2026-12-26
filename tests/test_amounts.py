# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Numbers from strangers. JSON knows whole numbers with hundreds of digits, which no fraction can hold."""

from __future__ import annotations

import json
import math

import pytest

from tests.helpers import Browser
from tests.test_meds import DAILY, form
from veil.addons.folio import opds
from veil.core.amounts import is_number

HUGE = 10**400


@pytest.mark.parametrize("value", [0, -3, 2.5, 10**15, 1e300, -1e300])
def test_usual_numbers(value: object) -> None:
    assert is_number(value)


@pytest.mark.parametrize("value", [HUGE, -HUGE, math.nan, math.inf, -math.inf, True, False, "1", None, [1]])
def test_what_nobody_can_calculate_with(value: object) -> None:
    assert not is_number(value)


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("health/add", {"what": "water", "value": HUGE, "day": "2026-03-01"}),
        ("health/add", {"what": "weight", "value": -HUGE, "day": "2026-03-01"}),
        ("meds/save", form(plan={**DAILY, "times": [{"at": "08:00", "amount": HUGE}]})),
        ("meds/save", form(stock=HUGE)),
        ("meds/save", form(strength=HUGE)),
        ("kana/practised", {"answers": 3, "right": 2, "speed": HUGE}),
    ],
)  # fmt: skip
def test_a_huge_number_gets_a_calm_answer(browser: Browser, path: str, body: dict[str, object]) -> None:
    reply = browser.post(f"/api/addons/{path}", json.dumps(body).encode())
    assert reply.status in {400, 409, 422}, reply.body


def test_a_catalog_with_a_huge_number_is_still_read() -> None:
    entry = {
        "metadata": {"title": "One", "belongsTo": {"series": {"name": "Two", "position": HUGE}}},
        "links": [{"rel": "http://opds-spec.org/acquisition", "href": "/a.cbz", "type": "application/vnd.comicbook+zip"}],
    }  # fmt: skip
    feed = {"metadata": {"title": "All"}, "links": [], "publications": [entry]}
    (book,) = opds.read_feed(json.dumps(feed).encode(), "https://a.example/").books
    assert book.title == "One" and book.number is None
