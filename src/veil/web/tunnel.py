# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The private way from outside, for the owner. See ``veil.tunnel``."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from veil.core.errors import Problem
from veil.security.pairing import LIFETIME
from veil.security.requests import is_loopback
from veil.web.exchange import Endpoint, Exchange


def get_tunnel(exchange: Exchange) -> dict[str, Any]:
    return {**exchange.host.tunnel.public(), "here": is_loopback(exchange.address)}


def post_tunnel(exchange: Exchange) -> dict[str, Any]:
    """Turn it on or off. A system that first has to allow it asks in a window, so only whoever sits here can do that."""
    what = exchange.text("what", 10)
    if what == "allow" and not is_loopback(exchange.address):
        raise Problem("Do this on the computer where Veil is running.", status=403)
    return {"job": exchange.host.tunnel.change(what).snapshot()}


def post_pairing(exchange: Exchange) -> dict[str, Any]:
    """Make a code for another device of the owner, with the address from outside."""
    from veil.web.qr import qr_code

    tunnel = exchange.host.tunnel
    if tunnel.public()["state"] != "on":
        raise Problem("Private remote access is not on. Open this page again.")
    pairing = exchange.door.pairing.create(exchange.session.profile)
    # The part after # is never sent over the network or written to a log.
    return {
        "code": pairing.code, "seconds": int(LIFETIME), "address": tunnel.address,
        "more": False, "qr": qr_code(f"{tunnel.address}#pair={pairing.token}"),
    }  # fmt: skip


ENDPOINTS: Iterable[Endpoint] = (
    Endpoint("GET", "/api/tunnel", get_tunnel, owner=True),
    Endpoint("POST", "/api/tunnel", post_tunnel, owner=True),
    Endpoint("POST", "/api/tunnel/pairing", post_pairing, owner=True),
)
