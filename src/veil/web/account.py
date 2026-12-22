# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Setup, login and the list of logged-in devices."""

from __future__ import annotations

import re
from typing import Any

from veil.core.errors import Problem
from veil.security.auth import check_new_password
from veil.web.exchange import Endpoint, Exchange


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


def post_login(exchange: Exchange) -> dict[str, Any]:
    _count_attempt(exchange)
    if not exchange.app.owner.verify(exchange.text("password", 5000)):
        raise Problem("Wrong password.", status=401, code="wrong_password")
    return _open_session(exchange)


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
    Endpoint("POST", "/api/logout", post_logout),
    Endpoint("POST", "/api/logout-all", post_logout_all),
    Endpoint("GET", "/api/sessions", get_sessions),
    Endpoint("POST", "/api/sessions/end", post_end_session),
)
