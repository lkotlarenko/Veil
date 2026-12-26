# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Asks the program and the demo the same things. Both have to say the same, also when they refuse something."""

from __future__ import annotations

import json
from collections.abc import Collection
from typing import Any

import pytest

from tests.helpers import Browser

ASK = """async ([tool, path, data]) => {
  const { answer } = await import('./demo/api.js');
  try { return { said: await answer(`/api/addons/${tool}/${path}`, data ?? undefined) }; } catch (error) { return { problem: error.message }; }
}"""


class Twins:
    def __init__(self, page: Any, browser: Browser, tool: str, ignore: Collection[str] = ()) -> None:
        self.page, self._browser, self._tool, self._ignore = page, browser, tool, frozenset(ignore)

    def begin(self, state: dict[str, Any]) -> None:
        """Give the demo this state instead of its examples."""
        self.page.evaluate("([key, value]) => localStorage.setItem(key, value)", [f"veil.demo.{self._tool}", json.dumps(state)])  # fmt: skip
        self.page.reload()

    def _plain(self, value: Any) -> Any:
        if isinstance(value, dict):
            return {key: self._plain(item) for key, item in value.items() if key not in self._ignore}
        if isinstance(value, list):
            return [self._plain(item) for item in value]
        return pytest.approx(value, abs=1e-9) if isinstance(value, float) else value

    def ask(self, path: str, data: dict[str, Any] | None = None) -> Any:
        """Ask both, and return what the program said."""
        address = f"/api/addons/{self._tool}/{path}"
        reply = self._browser.get(address) if data is None else self._browser.post(address, data)
        demo = self.page.evaluate(ASK, [self._tool, path, data])
        said = dict(reply.json)
        if reply.status >= 400:
            assert demo.get("problem") == said["error"], (path, data, demo)
            return said
        assert said.pop("ok") is True
        assert "problem" not in demo, (path, data, demo)
        seen = json.loads(json.dumps(demo["said"]))
        different = [
            key
            for key in {*seen, *said} - self._ignore
            if self._drop(seen.get(key)) != self._plain(said.get(key))
        ]
        assert not different, (path, data, {key: (seen.get(key), said.get(key)) for key in different})
        return said

    def _drop(self, value: Any) -> Any:
        if isinstance(value, dict):
            return {key: self._drop(item) for key, item in value.items() if key not in self._ignore}
        return [self._drop(item) for item in value] if isinstance(value, list) else value
