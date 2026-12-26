# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The statistics of the person who asks. Nobody else sees them, not even the owner."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from veil.core.errors import Problem
from veil.web.exchange import Endpoint, Exchange


def get_use(exchange: Exchange) -> dict[str, Any]:
    return exchange.app.statistics.use(exchange.text("range", 4) or "30")


def get_tool(exchange: Exchange) -> dict[str, Any]:
    return exchange.app.statistics.tool(exchange.text("id", 80), exchange.text("range", 4) or "30")


def get_room(exchange: Exchange) -> dict[str, Any]:
    return exchange.app.statistics.room()


def get_habits(exchange: Exchange) -> dict[str, Any]:
    return {"habits": exchange.app.statistics.habits()}


def post_choice(exchange: Exchange) -> dict[str, Any]:
    counts = exchange.data.get("counts")
    if not isinstance(counts, bool):
        raise Problem("Choose on or off.")
    exchange.app.statistics.switch(counts)
    exchange.app.events.publish("addons", {})
    return {"counts": counts}


def post_forget(exchange: Exchange) -> dict[str, Any]:
    exchange.app.statistics.forget()
    return {}


ENDPOINTS: Iterable[Endpoint] = (
    Endpoint("GET", "/api/statistics", get_use),
    Endpoint("GET", "/api/statistics/tool", get_tool),
    Endpoint("GET", "/api/statistics/room", get_room),
    Endpoint("GET", "/api/statistics/habits", get_habits),
    Endpoint("POST", "/api/statistics/choice", post_choice),
    Endpoint("POST", "/api/statistics/forget", post_forget),
)
