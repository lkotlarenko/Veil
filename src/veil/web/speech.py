# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reading aloud, for every page of Veil."""

from __future__ import annotations

from collections.abc import Iterable
from io import BytesIO
from typing import Any

from veil.core.routes import StreamReply
from veil.core.services.speech import kind_of
from veil.web.exchange import Endpoint, Exchange

MOST_TEXT = 2000


def get_options(exchange: Exchange) -> dict[str, Any]:
    person = exchange.app.person
    return {
        **exchange.app.speech.options(),
        "voice": person.get("voice"),
        "speed": person.get("voice_speed"),
    }


def post_choice(exchange: Exchange) -> dict[str, Any]:
    """Remember the voice and the speed of this person. A voice of the browser may be missing in another one, which the page sees."""
    person = exchange.app.person
    person.set("voice_speed", exchange.number("speed", 100))
    person.set("voice", exchange.text("voice", 200))
    return {"voice": person.get("voice"), "speed": person.get("voice_speed")}


def post_text(exchange: Exchange) -> dict[str, Any]:
    speech = exchange.app.speech
    return {"job": speech.begin(exchange.text("voice", 200), exchange.text("text", MOST_TEXT), exchange.number("speed", 100)).snapshot()}  # fmt: skip


def post_sound(exchange: Exchange) -> StreamReply:
    """Give out the sound of a finished task. It is there once, so it is no address that a browser could keep."""
    sound = exchange.app.speech.sound(exchange.text("job", 64))
    file = BytesIO(sound)
    return StreamReply(
        200,
        kind_of(sound) or "application/octet-stream",
        file.read,
        file.close,
        lambda: None,
        length=len(sound),
    )


ENDPOINTS: Iterable[Endpoint] = (
    Endpoint("GET", "/api/speech", get_options),
    Endpoint("POST", "/api/speech", post_text),
    Endpoint("POST", "/api/speech/choice", post_choice),
    Endpoint("POST", "/api/speech/sound", post_sound),
)
