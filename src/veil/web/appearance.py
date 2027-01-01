# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The owner's own themes, the navigation bar and the homepage, which are the same on every logged-in device."""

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


# --- The navigation bar ---


def _bar(exchange: Exchange, tell: bool = True) -> dict[str, Any]:
    if tell:
        exchange.app.events.publish("addons", {})
    return {"bar": exchange.app.navigation.public()}


def post_navigation(exchange: Exchange) -> dict[str, Any]:
    exchange.app.navigation.change(exchange.data)
    return _bar(exchange)


def post_opened(exchange: Exchange) -> dict[str, Any]:
    """The bar changes when a page asks for it the next time, never under somebody's finger."""
    addon = exchange.text("addon", 64)
    exchange.app.navigation.opened(addon)
    exchange.app.statistics.opened(addon)
    return _bar(exchange, tell=False)


def post_forget_use(exchange: Exchange) -> dict[str, Any]:
    exchange.app.navigation.forget_use()
    return _bar(exchange)


# --- The homepage ---


def post_home(exchange: Exchange) -> dict[str, Any]:
    exchange.app.home.change(exchange.data)
    exchange.app.events.publish("addons", {})
    return {"home": exchange.app.home.public()}


def post_reset_home(exchange: Exchange) -> dict[str, Any]:
    exchange.app.home.reset()
    exchange.app.events.publish("addons", {})
    return {"home": exchange.app.home.public()}


def get_glances(exchange: Exchange) -> dict[str, Any]:
    """What the widgets of the homepage show now, and which ones there are."""
    home = exchange.app.home
    return {
        "glances": home.glances(
            exchange.app.is_owner and exchange.host.network.allowed, exchange.text("only", 100)
        ),
        "all": home.widgets(),
    }


ENDPOINTS: Iterable[Endpoint] = (
    Endpoint("GET", "/api/themes", get_themes),
    Endpoint("POST", "/api/themes", post_theme),
    Endpoint("POST", "/api/themes/import", post_theme_file),
    Endpoint("POST", "/api/themes/remove", post_remove_theme),
    Endpoint("POST", "/api/navigation", post_navigation),
    Endpoint("POST", "/api/navigation/opened", post_opened),
    Endpoint("POST", "/api/navigation/forget", post_forget_use),
    Endpoint("POST", "/api/home", post_home),
    Endpoint("POST", "/api/home/reset", post_reset_home),
    Endpoint("GET", "/api/home/glances", get_glances),
)
