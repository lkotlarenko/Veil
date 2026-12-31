# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The homepage and the statistics of the demo, with something of each tool."""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, playwright  # type: ignore[attr-defined]
from tests.helpers import wait_for
from tests.test_ui_site import Open, site, visit  # noqa: F401 - fixtures
from tests.twins import ASK
from veil.app import ADDONS

expect = playwright.expect
PHONE = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
LIVE = {"books", "calendar", "cards", "docs", "finances", "health", "meds", "notes"}
SHELL = ASK.replace("addons/${tool}/", "")


def shell(page: Any, path: str) -> Any:
    said = page.evaluate(SHELL, ["", path, None])
    assert "problem" not in said, said
    return said["said"]


def test_the_demo_offers_the_summaries_of_the_program(visit: Open) -> None:  # noqa: F811
    offered = {(one["id"], one["name"]) for one in shell(visit(), "home/glances")["all"]}
    assert offered == {(f"{addon.id}/{widget.id}", widget.name) for addon in ADDONS if addon.id in LIVE for widget in addon.widgets}  # fmt: skip


@pytest.mark.parametrize("size", [{}, PHONE], ids=["desktop", "phone"])
@pytest.mark.parametrize("language", ["en", "pt-BR", "es"])
def test_every_summary_says_something_and_leads_somewhere(visit: Open, size: dict[str, Any], language: str) -> None:  # noqa: F811 # fmt: skip
    page = visit(**size)
    offered = [one["id"] for one in shell(page, "home/glances")["all"]]
    page.evaluate("([widgets, language]) => { localStorage.setItem('veil.demo.home', JSON.stringify({ widgets })); document.cookie = `veil_language=${language};path=/`; }", [offered, language])  # fmt: skip
    page.wait_for_load_state("networkidle")
    page.reload()
    wait_for(lambda: page.locator(".glance").count() >= 11)
    assert set(offered) == {one["id"] for one in shell(page, "home/glances")["glances"]}
    page.wait_for_load_state("networkidle")
    assert page.evaluate(CHECK_DESIGN) == []
    for one in shell(page, "home/glances")["glances"]:
        assert one["value"] and "undefined" not in json.dumps(one) and "NaN" not in json.dumps(one), one


@pytest.mark.parametrize("tool", sorted(LIVE))
def test_the_statistics_of_each_tool(visit: Open, tool: str) -> None:  # noqa: F811
    page = visit(f"#/{tool}")
    wait_for(lambda: tool in (page.evaluate("localStorage.getItem('veil.demo.bar')") or ""))
    for span in ("7", "30", "365", "all"):
        found = shell(page, f"statistics/tool?id={tool}&range={span}")
        assert all(one["total"] is not None and one["points"] for one in found["measures"]), found
        assert all(0 <= part["part"] <= 1.5 for one in found["rankings"] for part in one["parts"]), found
    page.evaluate(f"location.hash = '#/settings/statistics/tool/{tool}'")
    expect(page.locator("section.tool-measure, .chart-facts").first).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []


def test_habits_of_health_and_books(visit: Open) -> None:  # noqa: F811
    found = {one["id"]: one for one in shell(visit(), "statistics/habits")["habits"]}
    assert {"health", "books"} <= set(found)
    assert len(found["health"]["columns"]["points"]) == 14
