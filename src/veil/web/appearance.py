# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The owner's own themes, which every logged-in device can use."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from veil.core.themes import FORMAT, VERSION, read_file
from veil.web.exchange import Endpoint, Exchange


def get_themes(exchange: Exchange) -> dict[str, Any]:
    return {"themes": exchange.app.themes.all(), "format": FORMAT, "format_version": VERSION}


def _changed(exchange: Exchange, theme_id: str) -> dict[str, Any]:
    exchange.app.events.publish("themes", {})
    return {**get_themes(exchange), "id": theme_id}


def post_theme(exchange: Exchange) -> dict[str, Any]:
    return _changed(exchange, exchange.app.themes.save(exchange.data.get("theme"), exchange.text("id", 32)))


def post_theme_file(exchange: Exchange) -> dict[str, Any]:
    return _changed(exchange, exchange.app.themes.save(read_file(exchange.data.get("file"))))


def post_remove_theme(exchange: Exchange) -> dict[str, Any]:
    exchange.app.themes.remove(exchange.text("id", 32))
    return _changed(exchange, "")


ENDPOINTS: Iterable[Endpoint] = (
    Endpoint("GET", "/api/themes", get_themes),
    Endpoint("POST", "/api/themes", post_theme),
    Endpoint("POST", "/api/themes/import", post_theme_file),
    Endpoint("POST", "/api/themes/remove", post_remove_theme),
)
