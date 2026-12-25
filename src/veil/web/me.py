# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What people decide about themselves: their name, their colour and their picture."""

from __future__ import annotations

import base64
import binascii
from collections.abc import Iterable
from typing import Any

from starlette.responses import Response

from veil.core.errors import Problem
from veil.core.household.portraits import MAX_SENT, look, portrait
from veil.web.exchange import Endpoint, Exchange

MAX_BODY = MAX_SENT * 4 // 3 + 1000


def _changed(exchange: Exchange) -> dict[str, Any]:
    household = exchange.door.household
    household.renew(exchange.session.profile)
    return {"person": exchange.app.profile.public()}


def post_me(exchange: Exchange) -> dict[str, Any]:
    household, profile = exchange.door.household, exchange.session.profile
    household.change(profile, exchange.data.get("name"), exchange.data.get("colour"))
    return _changed(exchange)


def post_look(exchange: Exchange) -> Response:
    """Show a picture that Veil has already, such as one of the Gallery, so that the page can cut a part out of it."""
    (file,) = exchange.app.addons.inputs.open_all([exchange.text("ref", 500)], ("image",))
    return Response(look(file.path), media_type="image/webp", headers={"cache-control": "no-store"})


def post_picture(exchange: Exchange) -> dict[str, Any]:
    """Take the part that somebody has cut out. An empty one means no picture."""
    sent = exchange.data.get("picture")
    try:
        data = base64.b64decode(sent if isinstance(sent, str) else "!", validate=True)
    except (binascii.Error, ValueError):
        raise Problem("This picture could not be read. It may be damaged.") from None
    people = exchange.door.household.people
    people.set_picture(exchange.session.profile, portrait(data, exchange.app.folders.cache) if data else b"")
    return _changed(exchange)


def get_picture(exchange: Exchange) -> Response:
    """The picture of anybody who uses this Veil, for everybody who is logged in."""
    data = exchange.door.household.people.picture(exchange.params["id"], exchange.params["version"])
    if data is None:
        raise Problem("Not found.", status=404)
    headers = {"cache-control": "private, max-age=31536000, immutable", "vary": "Cookie"}
    return Response(data, media_type="image/webp", headers=headers)


ENDPOINTS: Iterable[Endpoint] = (
    Endpoint("POST", "/api/me", post_me, max_body=4096),
    Endpoint("POST", "/api/me/look", post_look, max_body=4096),
    Endpoint("POST", "/api/me/picture", post_picture, max_body=MAX_BODY),
    Endpoint("GET", "/api/people/{id}/{version}", get_picture),
)
