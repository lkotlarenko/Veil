# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Setup, login and the list of logged-in devices."""

from __future__ import annotations

import re
from typing import Any

from veil.core.errors import Problem
from veil.security.auth import check_new_password
from veil.security.pairing import LIFETIME
from veil.security.requests import is_loopback
from veil.web.exchange import Endpoint, Exchange
from veil.web.qr import qr_code


def get_session(exchange: Exchange) -> dict[str, Any]:
    """Tell the page whether to show setup, login or the app."""
    app, session = exchange.app, exchange.session_or_none
    setup = not app.owner.is_set
    if setup and not app.opens_browser:
        app.setup_code.ensure()
    return {
        "authenticated": session is not None,
        "setup_required": setup,
        "setup_in_browser": setup and app.opens_browser,
        "can_reset": not setup and app.opens_browser and is_loopback(exchange.address),
        "csrf": session.csrf if session else "",
    }


def _count_attempt(exchange: Exchange) -> None:
    wait = exchange.app.limiter.begin(exchange.address)
    if wait > 0:
        raise Problem(
            f"Too many attempts. Try again in {round(wait + 0.5)} seconds.",
            status=429, code="too_many_attempts", retry_after=wait,
        )  # fmt: skip


def _open_session(exchange: Exchange) -> dict[str, Any]:
    app = exchange.app
    app.limiter.succeed(exchange.address)
    if exchange.session_or_none is not None:
        app.sessions.end(exchange.session_or_none.id)
    device = re.sub(r"[^\x20-\x7e]", "", exchange.headers.get("user-agent", ""))[:200]
    exchange.new_cookie, session = app.sessions.create(exchange.address, device)
    exchange.session_or_none = session
    return {"authenticated": True, "csrf": session.csrf}


def _check_not_set_up(exchange: Exchange) -> None:
    if exchange.app.owner.is_set:
        raise Problem("Veil already has a password.", status=409, code="already_set_up")


def post_setup(exchange: Exchange) -> dict[str, Any]:
    _check_not_set_up(exchange)
    password = exchange.text("password", 5000)
    check_new_password(password)
    _count_attempt(exchange)
    if not exchange.app.setup_code.redeem(exchange.text("code", 100)):
        raise Problem("This setup link is too old.", status=401, code="wrong_code")
    exchange.app.owner.set(password)
    return _open_session(exchange)


def post_setup_link(exchange: Exchange) -> dict[str, Any]:
    """Open a fresh setup page on this computer. The answer never contains the code."""
    _check_not_set_up(exchange)
    exchange.app.open_setup()
    return {}


def post_password(exchange: Exchange) -> dict[str, Any]:
    """Change the password. All other devices have to log in again."""
    password = exchange.text("password", 5000)
    check_new_password(password)
    _count_attempt(exchange)
    if not exchange.app.owner.verify(exchange.text("current", 5000)):
        raise Problem("The current password is wrong.", status=403, code="wrong_password")
    return _set_password(exchange, password)


def post_reset_link(exchange: Exchange) -> dict[str, Any]:
    """Open a page for a new password in the browser of this computer.

    The answer never contains the code, so this helps only someone who sits here.
    """
    if not exchange.app.owner.is_set or not is_loopback(exchange.address):
        raise Problem("Do this on the computer where Veil is running.", status=403)
    exchange.app.open_setup()
    return {}


def post_reset(exchange: Exchange) -> dict[str, Any]:
    password = exchange.text("password", 5000)
    check_new_password(password)
    _count_attempt(exchange)
    if not exchange.app.owner.is_set or not exchange.app.setup_code.redeem(exchange.text("code", 100)):
        raise Problem("This link is too old. Ask for a new one.", status=401, code="wrong_code")
    return _set_password(exchange, password)


def _set_password(exchange: Exchange, password: str) -> dict[str, Any]:
    exchange.app.owner.set(password)
    exchange.app.pairing.cancel()
    exchange.app.end_session(None)
    exchange.session_or_none = None
    return _open_session(exchange)


def post_login(exchange: Exchange) -> dict[str, Any]:
    _count_attempt(exchange)
    if not exchange.app.owner.verify(exchange.text("password", 5000)):
        raise Problem("Wrong password.", status=401, code="wrong_password")
    return _open_session(exchange)


def post_pair(exchange: Exchange) -> dict[str, Any]:
    """Log in with the QR code or the short code of a pairing."""
    _count_attempt(exchange)
    if not exchange.app.owner.is_set or not exchange.app.pairing.redeem(exchange.text("code", 100)):
        raise Problem("This code is wrong or too old. Ask for a new one.", status=401, code="wrong_code")
    reply = _open_session(exchange)
    exchange.app.events.publish("paired", {"device": exchange.session.device})
    return reply


def post_pairing(exchange: Exchange) -> dict[str, Any]:
    """Make a code for another device. Only a logged-in device gets here."""
    turn = exchange.data.get("turn", 0)
    if type(turn) is not int or turn < 0:
        raise Problem("This request is not valid.")
    if not exchange.app.network.allowed:
        raise Problem("Allow devices on your Wi-Fi first.")
    links = exchange.app.network.links()
    if not links:
        raise Problem("This computer is not connected to a network.")
    # A computer can be in several networks. The owner can go through the addresses.
    address = links[turn % len(links)]
    pairing = exchange.app.pairing.create()
    # The part after # is never sent over the network or written to a log.
    link = f"{address}#pair={pairing.token}"
    return {
        "code": pairing.code, "seconds": int(LIFETIME), "address": address,
        "more": len(links) > 1, "qr": qr_code(link),
    }  # fmt: skip


def post_cancel_pairing(exchange: Exchange) -> dict[str, Any]:
    exchange.app.pairing.cancel()
    return {}


def post_logout(exchange: Exchange) -> dict[str, Any]:
    exchange.app.end_session(exchange.session.id)
    exchange.forget_cookie = True
    return {}


def post_logout_all(exchange: Exchange) -> dict[str, Any]:
    exchange.app.end_session(None)
    exchange.forget_cookie = True
    return {}


def get_sessions(exchange: Exchange) -> dict[str, Any]:
    return {
        "sessions": [
            {
                "id": item.id, "address": item.address, "device": item.device,
                "started_at": int(item.started_at), "current": item.id == exchange.session.id,
            }
            for item in exchange.app.sessions.all()
        ]
    }  # fmt: skip


def post_end_session(exchange: Exchange) -> dict[str, Any]:
    if not exchange.app.end_session(exchange.text("id")):
        raise Problem("That device is already logged out.", status=404)
    return {}


ENDPOINTS = (
    Endpoint("GET", "/api/session", get_session, public=True),
    Endpoint("POST", "/api/setup", post_setup, public=True),
    Endpoint("POST", "/api/setup/link", post_setup_link, public=True),
    Endpoint("POST", "/api/login", post_login, public=True),
    Endpoint("POST", "/api/password", post_password),
    Endpoint("POST", "/api/password/reset", post_reset, public=True),
    Endpoint("POST", "/api/password/reset/link", post_reset_link, public=True),
    Endpoint("POST", "/api/pair", post_pair, public=True),
    Endpoint("POST", "/api/pairing", post_pairing),
    Endpoint("POST", "/api/pairing/cancel", post_cancel_pairing),
    Endpoint("POST", "/api/logout", post_logout),
    Endpoint("POST", "/api/logout-all", post_logout_all),
    Endpoint("GET", "/api/sessions", get_sessions),
    Endpoint("POST", "/api/sessions/end", post_end_session),
)
