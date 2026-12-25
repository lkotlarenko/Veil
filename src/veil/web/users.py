# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The people who use this Veil, for the owner. A code for a new password is shown once and never again."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from veil.core.errors import Problem
from veil.core.household.people import COLOURS, INVITED, MAX_PEOPLE
from veil.web.exchange import Endpoint, Exchange


def get_users(exchange: Exchange) -> dict[str, Any]:
    household = exchange.host.household
    return {
        "profiles": household.public(), "colours": COLOURS, "most": MAX_PEOPLE, "together": household.commons.public(),
    }  # fmt: skip


def _changed(exchange: Exchange) -> dict[str, Any]:
    exchange.app.events.publish("users", {})
    return get_users(exchange)


def _invitation(exchange: Exchange, profile_id: str, code: str) -> dict[str, Any]:
    """What the owner shows to a member: a QR code for a phone in the network, or a code to type."""
    from veil.web.qr import qr_code

    host = exchange.host
    links = host.network.links()
    # The part after # is never sent over the network or written to a log.
    link = f"{links[0] if links else host.local_url}#join={profile_id}.{code}"
    return {
        "profile": host.household.people.get(profile_id).public(), "code": code, "hours": round(INVITED / 3600),
        "address": links[0] if links else "", "link": link, "qr": qr_code(link) if links else "",
    }  # fmt: skip


def post_create(exchange: Exchange) -> dict[str, Any]:
    profile, code = exchange.host.household.create(exchange.data.get("name"), exchange.data.get("colour"))
    return {**_changed(exchange), "invitation": _invitation(exchange, profile.id, code)}


def post_change(exchange: Exchange) -> dict[str, Any]:
    household, profile_id = exchange.host.household, exchange.text("id", 64)
    household.change(profile_id, exchange.data.get("name"), exchange.data.get("colour"))
    household.renew(profile_id)
    return _changed(exchange)


def post_invite(exchange: Exchange) -> dict[str, Any]:
    """Take the password of a member away and make a code for a new one."""
    profile_id = exchange.text("id", 64)
    code = exchange.host.household.invite(profile_id)
    return {**_changed(exchange), "invitation": _invitation(exchange, profile_id, code)}


def post_switch(exchange: Exchange) -> dict[str, Any]:
    active = exchange.data.get("active")
    if not isinstance(active, bool):
        raise Problem("Choose on or off.")
    exchange.host.household.switch(exchange.text("id", 64), active)
    return _changed(exchange)


def post_folders(exchange: Exchange) -> dict[str, Any]:
    exchange.host.household.set_grants(exchange.text("id", 64), exchange.data.get("folders"))
    return _changed(exchange)


def post_together(exchange: Exchange) -> dict[str, Any]:
    """Switch something on or off that all people share."""
    exchange.host.household.commons.change(exchange.text("addon", 32), exchange.data.get("values"))
    return _changed(exchange)


def post_delete(exchange: Exchange) -> dict[str, Any]:
    exchange.host.household.delete(exchange.text("id", 64))
    return _changed(exchange)


ENDPOINTS: Iterable[Endpoint] = (
    Endpoint("GET", "/api/users", get_users, owner=True),
    Endpoint("POST", "/api/users/create", post_create, owner=True),
    Endpoint("POST", "/api/users/change", post_change, owner=True),
    Endpoint("POST", "/api/users/invite", post_invite, owner=True),
    Endpoint("POST", "/api/users/switch", post_switch, owner=True),
    Endpoint("POST", "/api/users/folders", post_folders, owner=True),
    Endpoint("POST", "/api/users/together", post_together, owner=True),
    Endpoint("POST", "/api/users/delete", post_delete, owner=True),
)
