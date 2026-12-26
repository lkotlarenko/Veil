# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Requests that no page of Veil would send. They get a clear answer, and never an internal error."""

from __future__ import annotations

import json
import random
import re
from typing import Any

import pytest

from tests.helpers import Browser
from veil.app import Application
from veil.web.endpoints import all_endpoints

ROUNDS = 1500
# These end the session or Veil, or change this computer outside of Veil's own folder.
LEFT_OUT = re.compile(r"/api/(startup|uninstall|restart|quit|setup|password|icon|desktop-icon|port|network|log|sessions|update|events|diagnostics/start)")  # fmt: skip
NAMES = ("add", "album", "cards", "code", "data", "deck", "fields", "file", "files", "folder", "id", "ids", "items", "kind", "limit",
         "list", "name", "order", "page", "place", "inside", "view", "ref", "remove", "search", "sha256", "since", "sort", "stars", "start", "tag", "tags",
         "text", "theme", "url", "urls", "value", "values")  # fmt: skip
VALUES: tuple[Any, ...] = (
    0, 1, 2, -1, 10**400, -(10**400), 2**31, 2**63, -(2**63) - 1, 2**80, 1e308, 0.5, True, False, None, "", "a", "1", "-1", "x" * 5000, "\x00", "\ud800",
    "../x", "/etc/passwd", "C:\\x", "\\\\server\\x", "%s", "' OR 1=1 --", "<b>", "NaN", "9" * 30, "file:///etc/passwd", "2026-01-01",
)  # fmt: skip
PARTS = ("1", "0", "-1", "x", "9" * 20, str(2**63), "..", "%00", "%2e%2e%2fx", "%ED%A0%80", "a" * 300)


def nonsense(choice: random.Random, depth: int = 0) -> Any:
    kind = choice.random() if depth < 3 else 1
    if kind < 0.13:
        return [nonsense(choice, depth + 1) for _ in range(choice.randrange(4))]
    if kind < 0.24:
        return {choice.choice(NAMES): nonsense(choice, depth + 1) for _ in range(choice.randrange(5))}
    return choice.choice(VALUES)


def test_nonsense_never_ends_in_an_internal_error(veil: Application, browser: Browser) -> None:
    choice = random.Random(7)  # noqa: S311 - the same requests every time
    routes = [(item.method, item.path) for item in all_endpoints(veil.own) if not LEFT_OUT.match(item.path)]
    assert len(routes) > 100
    faults = []
    for _ in range(ROUNDS):
        method, path = choice.choice(routes)
        path = re.sub(r"\{[^}]+\}", lambda _: choice.choice(PARTS), path)
        body = json.dumps({choice.choice(NAMES): nonsense(choice) for _ in range(choice.randrange(5))})
        reply = browser.get(path) if method == "GET" else browser.post(path, body.encode())
        if reply.status == 500:
            faults.append((method, path, body[:200]))
    assert faults == []


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("cards/deck", b'{"name": "\\ud800"}'),
        ("cards/deck", b'{"name": "caf\\u00e9 \\ud83d\\ude00"}'),
        ("gallery/items", b'{"from": 1e999}'),
        ("cards/chosen", b'{"all": true, "deck": "name", "action": "move"}'),
        ("cards/chosen", b'{"all": true, "deck": Infinity, "action": "move"}'),
    ],
)
def test_strange_values_are_understood_or_refused(browser: Browser, path: str, body: bytes) -> None:
    assert browser.post(f"/api/addons/{path}", body).status < 500


def test_half_a_character_becomes_a_sign_for_an_unknown_one(browser: Browser) -> None:
    browser.post("/api/addons/cards/deck", b'{"name": "a\\ud800b \\ud83d\\ude00"}')
    (deck,) = browser.get("/api/addons/cards/overview").json["decks"]
    assert deck["name"] == "a\ufffdb \U0001f600"


@pytest.mark.parametrize(
    "path", ["gallery/about/" + "9" * 20, "cards/find?deck=name", "cards/find?deck=" + "9" * 30]
)
def test_numbers_that_are_none_or_too_large_are_explained(browser: Browser, path: str) -> None:
    reply = browser.get(f"/api/addons/{path}")
    assert reply.status < 500 and "Something went wrong" not in reply.body.decode()
