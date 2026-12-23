# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Addons by other people: allowing, finding, installing and removing them."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from veil.core.errors import Problem
from veil.core.media_types import ADDON
from veil.web.exchange import Endpoint, Exchange


def _switch(exchange: Exchange, name: str) -> bool:
    value = exchange.data.get(name)
    if not isinstance(value, bool):
        raise Problem("Choose on or off.")
    return value


def get_community(exchange: Exchange) -> dict[str, Any]:
    return exchange.app.community.public()


def post_allow(exchange: Exchange) -> dict[str, Any]:
    exchange.app.community.allow(_switch(exchange, "allowed"))
    return get_community(exchange)


def post_offers(exchange: Exchange) -> dict[str, Any]:
    """Ask all repositories what they offer. Nothing does this without a click."""
    return exchange.app.community.offers(fresh=exchange.data.get("fresh") is True)


def post_repository(exchange: Exchange) -> dict[str, Any]:
    url = exchange.app.community.add_repository(exchange.text("address", 500))
    return {**get_community(exchange), "added": url}


def post_remove_repository(exchange: Exchange) -> dict[str, Any]:
    exchange.app.community.remove_repository(exchange.text("url", 1000))
    return get_community(exchange)


def post_install(exchange: Exchange) -> dict[str, Any]:
    """Install what the owner saw. The SHA-256 says exactly which package that was."""
    job = exchange.app.community.install(
        exchange.text("repository", 1000), exchange.text("addon", 40), exchange.text("sha256", 64)
    )
    return {"job": job.snapshot()}


def post_look(exchange: Exchange) -> dict[str, Any]:
    """Describe the package in a file that the owner chose."""
    file = exchange.app.addons.inputs.open_all([exchange.data.get("ref")], (ADDON,))[0]
    return {"addon": exchange.app.community.look_at_file(file.path)}


def post_install_file(exchange: Exchange) -> dict[str, Any]:
    file = exchange.app.addons.inputs.open_all([exchange.data.get("ref")], (ADDON,))[0]
    return {"job": exchange.app.community.install_file(file.path, exchange.text("sha256", 64)).snapshot()}


def post_retry(exchange: Exchange) -> dict[str, Any]:
    exchange.app.community.retry(exchange.text("addon", 40))
    return get_community(exchange)


def post_block(exchange: Exchange) -> dict[str, Any]:
    """The page of an addon did not answer, and the owner wants to get rid of it for now."""
    exchange.app.community.block(exchange.text("addon", 40), "Its page did not open.")
    return get_community(exchange)


def post_remove(exchange: Exchange) -> dict[str, Any]:
    exchange.app.community.remove(exchange.text("addon", 40), keep_data=_switch(exchange, "keep_data"))
    return get_community(exchange)


def post_forget(exchange: Exchange) -> dict[str, Any]:
    exchange.app.community.forget_kept(exchange.text("addon", 40))
    return get_community(exchange)


ENDPOINTS: Iterable[Endpoint] = (
    Endpoint("GET", "/api/community", get_community),
    Endpoint("POST", "/api/community/allow", post_allow),
    Endpoint("POST", "/api/community/offers", post_offers),
    Endpoint("POST", "/api/community/repositories", post_repository),
    Endpoint("POST", "/api/community/repositories/remove", post_remove_repository),
    Endpoint("POST", "/api/community/install", post_install),
    Endpoint("POST", "/api/community/file", post_look),
    Endpoint("POST", "/api/community/file/install", post_install_file),
    Endpoint("POST", "/api/community/retry", post_retry),
    Endpoint("POST", "/api/community/block", post_block),
    Endpoint("POST", "/api/community/remove", post_remove),
    Endpoint("POST", "/api/community/forget", post_forget),
)
