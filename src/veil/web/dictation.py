# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Speaking instead of typing, for every page of Veil."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from veil.core.errors import Problem
from veil.core.routes import Receiver
from veil.web.exchange import Endpoint, Exchange


def get_options(exchange: Exchange) -> dict[str, Any]:
    return exchange.app.dictation.options()


def _receive(exchange: Exchange, length: int) -> Receiver:
    return exchange.app.dictation.receive(length, exchange.text("language", 10))


def _no_handler(exchange: Exchange) -> dict[str, Any]:
    raise Problem("Not found.", status=404)


def post_words(exchange: Exchange) -> dict[str, Any]:
    return {"text": exchange.app.dictation.text(exchange.text("job", 64))}


ENDPOINTS: Iterable[Endpoint] = (
    Endpoint("GET", "/api/dictation", get_options),
    Endpoint("POST", "/api/dictation", _no_handler, upload=_receive),
    Endpoint("POST", "/api/dictation/words", post_words),
)
