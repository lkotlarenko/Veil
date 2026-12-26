# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Notifications for the owner: the list, what to do with each one, and what to hear about."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from veil.security.requests import is_loopback
from veil.web.exchange import Endpoint, Exchange

MAX_SMALL_BODY = 2048


def get_notes(exchange: Exchange) -> dict[str, Any]:
    """``here`` tells whether the page is open on the computer that Veil runs on."""
    return {**exchange.app.notifications.public(), "here": is_loopback(exchange.address)}


def post_note(exchange: Exchange) -> dict[str, Any]:
    exchange.app.notifications.act(exchange.text("id", 32), exchange.text("action", 40))
    return get_notes(exchange)


def post_snooze(exchange: Exchange) -> dict[str, Any]:
    until = exchange.app.notifications.snooze(exchange.text("id", 32), exchange.text("wait", 10))
    return {**get_notes(exchange), "until": until}


def post_clear(exchange: Exchange) -> dict[str, Any]:
    exchange.app.notifications.clear()
    return get_notes(exchange)


def post_seen(exchange: Exchange) -> dict[str, Any]:
    exchange.app.notifications.see()
    return get_notes(exchange)


def get_options(exchange: Exchange) -> dict[str, Any]:
    return exchange.app.notifications.options()


def post_options(exchange: Exchange) -> dict[str, Any]:
    exchange.app.notifications.change(exchange.data.get("options"))
    return get_options(exchange)


def post_topic(exchange: Exchange) -> dict[str, Any]:
    exchange.app.notifications.choose(
        exchange.text("source", 40), exchange.text("topic", 40), exchange.data.get("enabled")
    )
    return get_options(exchange)


def post_pops(exchange: Exchange) -> dict[str, Any]:
    exchange.app.notifications.let_pop_up(
        exchange.text("source", 40), exchange.text("topic", 40), exchange.data.get("pops")
    )
    return get_options(exchange)


def post_hide(exchange: Exchange) -> dict[str, Any]:
    exchange.app.notifications.hide(exchange.text("source", 40), exchange.data.get("hides"))
    return get_options(exchange)


def post_disturb(exchange: Exchange) -> dict[str, Any]:
    exchange.app.notifications.disturb(exchange.text("until", 10))
    return get_options(exchange)


def post_test(exchange: Exchange) -> dict[str, Any]:
    return exchange.app.notifications.test()


ENDPOINTS: Iterable[Endpoint] = (
    Endpoint("GET", "/api/notifications", get_notes),
    Endpoint("POST", "/api/notifications/act", post_note, max_body=MAX_SMALL_BODY),
    Endpoint("POST", "/api/notifications/snooze", post_snooze, max_body=MAX_SMALL_BODY),
    Endpoint("POST", "/api/notifications/clear", post_clear, max_body=MAX_SMALL_BODY),
    Endpoint("POST", "/api/notifications/seen", post_seen, max_body=MAX_SMALL_BODY),
    Endpoint("GET", "/api/notifications/options", get_options),
    Endpoint("POST", "/api/notifications/options", post_options, max_body=MAX_SMALL_BODY),
    Endpoint("POST", "/api/notifications/topic", post_topic, max_body=MAX_SMALL_BODY),
    Endpoint("POST", "/api/notifications/pops", post_pops, max_body=MAX_SMALL_BODY),
    Endpoint("POST", "/api/notifications/hide", post_hide, max_body=MAX_SMALL_BODY),
    Endpoint("POST", "/api/notifications/disturb", post_disturb, max_body=MAX_SMALL_BODY),
    Endpoint("POST", "/api/notifications/test", post_test, max_body=MAX_SMALL_BODY),
)
