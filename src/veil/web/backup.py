# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Backups for the owner: what goes into them, making, listing and restoring them. A passphrase only goes in, never out."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from veil.core.contract import Receiver, RemoteReply
from veil.core.errors import Problem
from veil.core.i18n import N
from veil.web.exchange import Endpoint, Exchange

NO_UPDATE = N("Restart Veil first to finish its update. Then restore the backup.")


def get_backup(exchange: Exchange) -> dict[str, Any]:
    return exchange.app.backups.public()


def get_contents(exchange: Exchange) -> dict[str, Any]:
    return exchange.app.backups.contents()


def post_plan(exchange: Exchange) -> dict[str, Any]:
    exchange.app.backups.save_plan(exchange.data.get("plan"))
    exchange.app.events.publish("services", {})
    return get_backup(exchange)


def post_make(exchange: Exchange) -> dict[str, Any]:
    data = exchange.data
    job = exchange.app.backups.make(data.get("files"), data.get("encrypted"), data.get("passphrase"))
    return {"job": job.snapshot()}


def post_send(exchange: Exchange) -> dict[str, Any]:
    return {"job": exchange.app.backups.send_now().snapshot()}


def get_snapshots(exchange: Exchange) -> dict[str, Any]:
    return {"snapshots": exchange.app.backups.snapshots(exchange.text("service", 32))}


def get_snapshot(exchange: Exchange) -> RemoteReply:
    """Pass a backup on, as it lies at the service."""
    name = exchange.params["name"]
    folder, found = exchange.app.backups.open(exchange.text("service", 32), name)
    return RemoteReply(
        found.size, "application/octet-stream", lambda start, end: folder.download(name, start, end), name
    )


def _receive(exchange: Exchange, length: int) -> Receiver:
    return exchange.app.backups.receive(length)


def _no_handler(exchange: Exchange) -> dict[str, Any]:
    raise Problem("Not found.", status=404)


def post_restore(exchange: Exchange) -> dict[str, Any]:
    job = exchange.app.backups.restore(
        exchange.text("service", 32), exchange.text("name", 200), exchange.data.get("passphrase", "")
    )
    return {"job": job.snapshot()}


def _check_update(exchange: Exchange) -> None:
    if exchange.app.is_owner and exchange.host.updates.public()["state"] == "ready":
        raise Problem(NO_UPDATE, status=409)


def _start_again(exchange: Exchange) -> dict[str, Any]:
    """Put the chosen data in place. For the owner, all of Veil starts again. For a member, only the own space does."""
    if exchange.app.is_owner:
        exchange.host.start_again()
        return {"restarts": True}
    exchange.door.household.reopen(exchange.session.profile)
    return {"restarts": False}


def post_apply(exchange: Exchange) -> dict[str, Any]:
    """Restart Veil with the data of the backup. The answer is still sent."""
    _check_update(exchange)
    exchange.app.backups.apply()
    return _start_again(exchange)


def post_back(exchange: Exchange) -> dict[str, Any]:
    _check_update(exchange)
    exchange.app.backups.go_back()
    return _start_again(exchange)


def post_dismiss(exchange: Exchange) -> dict[str, Any]:
    exchange.app.backups.dismiss()
    return get_backup(exchange)


ENDPOINTS: Iterable[Endpoint] = (
    Endpoint("GET", "/api/backup", get_backup),
    Endpoint("GET", "/api/backup/contents", get_contents),
    Endpoint("POST", "/api/backup/plan", post_plan, owner=True),
    Endpoint("POST", "/api/backup/make", post_make),
    Endpoint("POST", "/api/backup/send", post_send, owner=True),
    Endpoint("GET", "/api/backup/snapshots", get_snapshots, owner=True),
    Endpoint("GET", "/api/backup/snapshots/{name}", get_snapshot, owner=True),
    Endpoint("POST", "/api/backup/file", _no_handler, upload=_receive),
    Endpoint("POST", "/api/backup/restore", post_restore),
    Endpoint("POST", "/api/backup/apply", post_apply),
    Endpoint("POST", "/api/backup/back", post_back),
    Endpoint("POST", "/api/backup/dismiss", post_dismiss),
)
