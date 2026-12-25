# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The services that the owner sets up. Passwords and keys only go in here, never out."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from veil.web.exchange import Endpoint, Exchange


def get_services(exchange: Exchange) -> dict[str, Any]:
    services = exchange.host.services
    return {"services": services.public(), "types": services.types()}


def _changed(exchange: Exchange) -> dict[str, Any]:
    exchange.app.events.publish("services", {})
    return {"services": exchange.host.services.public()}


def post_test(exchange: Exchange) -> dict[str, Any]:
    exchange.host.services.test(
        exchange.text("type", 20), exchange.data.get("values"), exchange.text("id", 32)
    )
    return {}


def post_service(exchange: Exchange) -> dict[str, Any]:
    saved = exchange.host.services.save(
        exchange.text("type", 20),
        exchange.text("name", 200),
        exchange.data.get("values"),
        exchange.text("id", 32),
    )
    return {**_changed(exchange), "id": saved}


def post_remove(exchange: Exchange) -> dict[str, Any]:
    exchange.host.services.remove(exchange.text("id", 32))
    return _changed(exchange)


ENDPOINTS: Iterable[Endpoint] = (
    Endpoint("GET", "/api/services", get_services, owner=True),
    Endpoint("POST", "/api/services", post_service, owner=True),
    Endpoint("POST", "/api/services/test", post_test, owner=True),
    Endpoint("POST", "/api/services/remove", post_remove, owner=True),
)
