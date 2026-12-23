# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Own themes on the server: only checked values are kept, whatever a file contains."""

from __future__ import annotations

from typing import Any

import pytest

from tests.helpers import Browser
from veil.app import Application
from veil.core.themes import MAX_THEMES

THEME: dict[str, Any] = {
    "name": "Autumn", "accent": "#aa3300", "surface": "#fff8f0", "raised": "#ffffff", "text": "#221100",
    "roundness": 100, "density": "comfortable", "contrast": "normal",
}  # fmt: skip


def file(theme: Any) -> dict[str, Any]:
    return {"format": "veil-theme", "version": 1, "theme": theme}


def test_a_theme_is_saved_changed_exported_and_deleted(browser: Browser) -> None:
    saved = browser.post("/api/themes", {"theme": THEME}).json
    assert [item["theme"] for item in saved["themes"]] == [THEME]
    changed = {**THEME, "accent": "#AA3301", "name": " Winter "}
    browser.post("/api/themes", {"theme": changed, "id": saved["id"]})
    (only,) = browser.get("/api/themes").json["themes"]
    assert (only["theme"]["accent"], only["theme"]["name"]) == ("#aa3301", "Winter")
    again = browser.post("/api/themes/import", {"file": file(only["theme"])}).json
    assert len(again["themes"]) == 2
    for item in again["themes"]:
        browser.post("/api/themes/remove", {"id": item["id"]})
    assert browser.get("/api/themes").json["themes"] == []
    assert browser.post("/api/themes", {"theme": THEME, "id": saved["id"]}).status == 404


ATTACKS: dict[str, dict[str, Any]] = {
    "css in a colour": {"accent": "#fff;} body{display:none}"},
    "address in a colour": {"surface": "url(https://evil.example/x)"},
    "variable": {"surface": "var(--text)"},
    "expression": {"accent": "expression(alert(1))"},
    "import": {"text": "@import 'https://evil.example/x.css'"},
    "line behind a colour": {"text": "#000000\n"},
    "digits that only look like digits": {"text": "#０００000"},
    "list as colour": {"text": ["#000000"]},
    "short colour": {"text": "#000"},
    "transparent colour": {"text": "#00000000"},
    "number as text": {"roundness": "100"},
    "fraction": {"roundness": 1.5},
    "switch as number": {"roundness": True},
    "huge number": {"roundness": 10**30},
    "negative number": {"roundness": -1},
    "unknown density": {"density": "compact; color: red"},
    "list as choice": {"density": ["compact"]},
    "no name": {"name": "  "},
    "long name": {"name": "a" * 41},
    "hidden characters in the name": {"name": "a\u202eb"},
    "line in the name": {"name": "a\nb"},
    "more than a theme has": {"css": "body{display:none}"},
    "prototype": {"__proto__": {"admin": True}},
}


@pytest.mark.parametrize("change", ATTACKS.values(), ids=ATTACKS.keys())
def test_everything_else_is_refused(browser: Browser, change: dict[str, Any]) -> None:
    for reply in (
        browser.post("/api/themes", {"theme": {**THEME, **change}}),
        browser.post("/api/themes/import", {"file": file({**THEME, **change})}),
    ):
        assert reply.status == 400
    assert browser.get("/api/themes").json["themes"] == []


@pytest.mark.parametrize(
    "content",
    [None, [], "text", {}, THEME, {**file(THEME), "version": 2}, {**file(THEME), "version": True},
     {**file(THEME), "script": "x"}, {"format": "veil-theme", "version": 1}, {**file(THEME), "format": "other"},
     file(None), file({key: value for key, value in THEME.items() if key != "text"})],
)  # fmt: skip
def test_other_files_are_refused(browser: Browser, content: Any) -> None:
    assert browser.post("/api/themes/import", {"file": content}).status == 400


def test_a_name_is_only_a_name(browser: Browser) -> None:
    name = "<img src=x onerror=alert(1)>"
    reply = browser.post("/api/themes", {"theme": {**THEME, "name": name}})
    assert reply.json["themes"][0]["theme"]["name"] == name
    assert reply.headers["Content-Type"].startswith("application/json")


def test_there_is_a_limit_and_strangers_see_nothing(veil: Application, browser: Browser) -> None:
    for _ in range(MAX_THEMES):
        veil.themes.save(THEME)
    assert browser.post("/api/themes", {"theme": THEME}).status == 400
    stranger = Browser(browser.port)
    assert stranger.get("/api/themes").status == 401
    assert stranger.post("/api/themes", {"theme": THEME}).status == 401
