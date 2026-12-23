# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Math: everyday and technical calculations.

The page works everything out itself, so nothing that somebody types is ever run or sent anywhere.
This part only remembers the history, the names and how the tools are arranged.
"""

from __future__ import annotations

from collections.abc import Sequence

from veil.addons.math.memory import MIGRATIONS, Memory
from veil.core.contract import Addon, AddonContext, Call, Reply, Route


class MathAddon(Addon):
    id = "math"
    name = "Math"
    description = "Rule of three, percentages, units, equations, money, dates and a calculator."
    icon = "calculator"
    category = "words"
    migrations = MIGRATIONS

    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        self.memory = Memory(context.database)

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "state", lambda call: self.memory.state()),
            Route("POST", "prefs", self._prefs),
            Route("POST", "calculated", self._calculated),
            Route("POST", "forget", self._forget),
        )

    def _changed(self) -> Reply:
        self.context.tell_pages()
        return self.memory.state()

    def _prefs(self, call: Call) -> Reply:
        self.memory.set_prefs(call.data.get("prefs"))
        return self._changed()

    def _calculated(self, call: Call) -> Reply:
        self.memory.add(call.data.get("text"), call.data.get("value"), call.data.get("name", ""))
        return self._changed()

    def _forget(self, call: Call) -> Reply:
        self.memory.forget(call.data.get("what"), call.data.get("name"))
        return self._changed()
