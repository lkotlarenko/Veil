# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What people who use this Veil show each other. Who asks always comes from the session, and what it is about from the share."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from veil.core.contract import FileReply
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.media_types import local_type
from veil.core.sharing import COPY, KEEP, OWNER, READ
from veil.web.exchange import Endpoint, Exchange

MAX_CHANGE = 4 * 1024 * 1024  # A long note, in which some characters need six bytes.


def get_shares(exchange: Exchange) -> dict[str, Any]:
    return exchange.door.household.sharing.of(exchange.session.profile)


def get_choices(exchange: Exchange) -> dict[str, Any]:
    """Who could get something of one's own, and who has it already."""
    what = (exchange.text("addon", 32), exchange.text("kind", 32), exchange.text("item", 201))
    return exchange.door.household.sharing.choices(exchange.session.profile, *what)


def post_give(exchange: Exchange) -> dict[str, Any]:
    what = (exchange.text("addon", 32), exchange.text("kind", 32), exchange.text("item", 201))
    exchange.door.household.sharing.arrange(exchange.session.profile, *what, exchange.data.get("people"))
    return get_shares(exchange)


def post_end(exchange: Exchange) -> dict[str, Any]:
    exchange.door.household.sharing.end(exchange.session.profile, exchange.text("id", 64))
    return get_shares(exchange)


def post_answer(exchange: Exchange) -> dict[str, Any]:
    accept = exchange.data.get("accept")
    if not isinstance(accept, bool):
        raise Problem("Choose yes or no.")
    exchange.door.household.sharing.answer(exchange.session.profile, exchange.text("id", 64), accept)
    return get_shares(exchange)


def get_shared(exchange: Exchange) -> dict[str, Any]:
    return exchange.door.household.sharing.show(exchange.session.profile, exchange.params["id"])


def get_file(exchange: Exchange) -> FileReply:
    """A file of a shared thing. The browser keeps nothing of it, so that it is really gone when somebody takes it back."""
    download, small = exchange.text("download", 1) == "1", exchange.text("small", 1) == "1"
    file = exchange.door.household.sharing.file(
        exchange.session.profile, exchange.params["id"], exchange.text("name", 201), COPY if download else READ, small=small
    )  # fmt: skip
    # As a download it has an unknown type, so that no browser ever opens it as a page of Veil.
    mime = "application/octet-stream" if download else local_type(file.name)
    if mime is None:
        raise Problem("The file cannot be shown.", status=404)
    return FileReply(file.path, mime, file.name if download else "")


def post_change(exchange: Exchange) -> dict[str, Any]:
    share, sharing = exchange.text("id", 64), exchange.door.household.sharing
    sharing.change(exchange.session.profile, share, exchange.data.get("values"), exchange.text("version", 100))  # fmt: skip
    return sharing.show(exchange.session.profile, share)


def post_keep(exchange: Exchange) -> dict[str, Any]:
    """Make an own copy, as a task of the person who gets it."""
    share = exchange.text("id", 64)
    title = exchange.door.household.sharing.check_copy(exchange.session.profile, share)
    job = exchange.app.jobs.submit(OWNER, KEEP, {"id": share}, title=t("Copy “{name}”", name=title))
    return {"job": job.snapshot()}


ENDPOINTS: Iterable[Endpoint] = (
    Endpoint("GET", "/api/shares", get_shares),
    Endpoint("GET", "/api/shares/of", get_choices),
    Endpoint("POST", "/api/shares/give", post_give),
    Endpoint("POST", "/api/shares/end", post_end),
    Endpoint("POST", "/api/shares/answer", post_answer),
    Endpoint("GET", "/api/shared/{id}", get_shared),
    Endpoint("GET", "/api/shared/{id}/file", get_file),
    Endpoint("POST", "/api/shared/change", post_change, max_body=MAX_CHANGE),
    Endpoint("POST", "/api/shared/keep", post_keep),
)
