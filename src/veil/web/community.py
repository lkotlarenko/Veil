# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Addons by other people: allowing, finding, installing and removing them."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.media_types import ADDON
from veil.web.exchange import Endpoint, Exchange


def _switch(exchange: Exchange, name: str) -> bool:
    value = exchange.data.get(name)
    if not isinstance(value, bool):
        raise Problem("Choose on or off.")
    return value


def get_community(exchange: Exchange) -> dict[str, Any]:
    return exchange.host.community.public()


def post_allow(exchange: Exchange) -> dict[str, Any]:
    exchange.host.community.allow(_switch(exchange, "allowed"))
    return get_community(exchange)


def post_discover(exchange: Exchange) -> dict[str, Any]:
    """Show the community list, or do not."""
    exchange.host.community.discover(_switch(exchange, "discover"))
    return get_community(exchange)


def post_offers(exchange: Exchange) -> dict[str, Any]:
    """Ask all repositories what they offer. Nothing does this without a click."""
    return exchange.host.community.offers(fresh=exchange.data.get("fresh") is True)


def post_repository(exchange: Exchange) -> dict[str, Any]:
    url = exchange.host.community.add_repository(exchange.text("address", 500))
    return {**get_community(exchange), "added": url}


def post_remove_repository(exchange: Exchange) -> dict[str, Any]:
    exchange.host.community.remove_repository(exchange.text("url", 1000))
    return get_community(exchange)


def post_install(exchange: Exchange) -> dict[str, Any]:
    """Install what the owner saw. The SHA-256 says exactly which package that was."""
    job = exchange.host.community.install(
        exchange.text("repository", 1000), exchange.text("addon", 40), exchange.text("sha256", 64)
    )
    return {"job": job.snapshot()}


def post_look(exchange: Exchange) -> dict[str, Any]:
    """Describe the package in a file that the owner chose."""
    file = exchange.app.addons.inputs.open_all([exchange.data.get("ref")], (ADDON,))[0]
    return {"addon": exchange.host.community.look_at_file(file.path)}


def post_install_file(exchange: Exchange) -> dict[str, Any]:
    file = exchange.app.addons.inputs.open_all([exchange.data.get("ref")], (ADDON,))[0]
    return {"job": exchange.host.community.install_file(file.path, exchange.text("sha256", 64)).snapshot()}


def post_retry(exchange: Exchange) -> dict[str, Any]:
    exchange.host.community.retry(exchange.text("addon", 40))
    return get_community(exchange)


def post_block(exchange: Exchange) -> dict[str, Any]:
    """The page of an addon did not answer, and somebody wants to get rid of it for now. A member only ends the own copy."""
    if not exchange.app.is_owner:
        stand = exchange.app.addons.stands.get(exchange.text("addon", 40))
        if stand is None or stand.about.frame is None:
            raise Problem("This addon no longer exists.", status=404)
        exchange.app.guests.stop(stand.id)
        return {}
    exchange.host.community.block(exchange.text("addon", 40), t("Its page did not open."))
    return get_community(exchange)


def get_safety(exchange: Exchange) -> dict[str, Any]:
    return {"allowed": exchange.host.community.allowed, "addons": exchange.host.community.safety()}


def post_permission(exchange: Exchange) -> dict[str, Any]:
    """Take a permission away from an addon, or give it back."""
    addon, permission = exchange.text("addon", 40), exchange.text("permission", 40)
    exchange.host.community.set_permission(addon, permission, _switch(exchange, "allowed"))
    return get_safety(exchange)


def post_quarantine(exchange: Exchange) -> dict[str, Any]:
    addon = exchange.text("addon", 40)
    if _switch(exchange, "quarantined"):
        exchange.host.community.quarantine(addon)
    else:
        exchange.host.community.retry(addon)
    return get_safety(exchange)


def post_remove(exchange: Exchange) -> dict[str, Any]:
    exchange.host.community.remove(exchange.text("addon", 40), keep_data=_switch(exchange, "keep_data"))
    return get_community(exchange)


def post_forget(exchange: Exchange) -> dict[str, Any]:
    exchange.host.community.forget_kept(exchange.text("addon", 40))
    return get_community(exchange)


ENDPOINTS: Iterable[Endpoint] = (
    Endpoint("GET", "/api/community", get_community, owner=True),
    Endpoint("GET", "/api/community/safety", get_safety, owner=True),
    Endpoint("POST", "/api/community/permission", post_permission, owner=True),
    Endpoint("POST", "/api/community/quarantine", post_quarantine, owner=True),
    Endpoint("POST", "/api/community/allow", post_allow, owner=True),
    Endpoint("POST", "/api/community/discover", post_discover, owner=True),
    Endpoint("POST", "/api/community/offers", post_offers, owner=True),
    Endpoint("POST", "/api/community/repositories", post_repository, owner=True),
    Endpoint("POST", "/api/community/repositories/remove", post_remove_repository, owner=True),
    Endpoint("POST", "/api/community/install", post_install, owner=True),
    Endpoint("POST", "/api/community/file", post_look, owner=True),
    Endpoint("POST", "/api/community/file/install", post_install_file, owner=True),
    Endpoint("POST", "/api/community/retry", post_retry, owner=True),
    Endpoint("POST", "/api/community/block", post_block),
    Endpoint("POST", "/api/community/remove", post_remove, owner=True),
    Endpoint("POST", "/api/community/forget", post_forget, owner=True),
)
