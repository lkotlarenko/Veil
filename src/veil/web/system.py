# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tools, settings, network, certificates, jobs and live events."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any

import anyio
from starlette.responses import Response
from starlette.types import Receive, Scope, Send

from veil import __version__
from veil.core.contract import Call, FileReply, Reply
from veil.core.contract import Route as ToolRoute
from veil.core.errors import Problem
from veil.core.jobs import SUCCEEDED, Job
from veil.security.tls import MAX_PEM
from veil.web.exchange import Endpoint, Exchange

if TYPE_CHECKING:
    from veil.app import Application

HEARTBEAT = 30.0
MAX_EVENT_STREAMS = 32


# --- Tools and settings ---


def get_tools(exchange: Exchange) -> dict[str, Any]:
    return {"version": __version__, "tools": exchange.app.tools.public()}


def post_settings(exchange: Exchange) -> dict[str, Any]:
    tool = exchange.app.tools.tools.get(exchange.text("tool"))
    values = exchange.data.get("values")
    if tool is None or not isinstance(values, dict):
        raise Problem("Unknown setting.")
    for name, value in values.items():
        tool.context.settings.set(str(name), value)
    return {"values": tool.context.settings.public()}


def tool_endpoints(app: Application) -> list[Endpoint]:
    """Give every route of every tool an address. No tool is treated differently."""

    def endpoint(tool_id: str, route: ToolRoute) -> Endpoint:
        def handle(exchange: Exchange) -> Reply:
            return route.handler(tool_call(exchange, tool_id))

        return Endpoint(route.method, f"/api/tools/{tool_id}/{route.path}", handle, max_body=route.max_body)

    return [endpoint(tool.id, route) for tool in app.tools.tools.values() for route in tool.routes]


def tool_call(exchange: Exchange, tool_id: str, data: dict[str, Any] | None = None) -> Call:
    return Call(
        data=exchange.data if data is None else data, params=exchange.params,
        byte_range=exchange.byte_range, state=exchange.session.data[tool_id],
    )  # fmt: skip


# --- Network and certificates ---


def get_network(exchange: Exchange) -> dict[str, Any]:
    return exchange.app.network.public()


def post_network(exchange: Exchange) -> dict[str, Any]:
    enabled = exchange.data.get("enabled")
    if not isinstance(enabled, bool):
        raise Problem("Choose on or off.")
    exchange.app.network.switch(enabled)
    return exchange.app.network.public()


def get_certificate(exchange: Exchange) -> Response:
    """Send the public certificate for other devices. It never contains a private key."""
    return Response(
        exchange.app.tls.authority_pem(),
        headers={"cache-control": "no-store", "content-disposition": 'attachment; filename="veil.crt"'},
        media_type="application/x-x509-ca-cert",
    )


def get_certificate_status(exchange: Exchange) -> dict[str, Any]:
    tls = exchange.app.tls
    return {"fingerprint": tls.fingerprint(), "own_names": tls.custom_names()}


def post_own_certificate(exchange: Exchange) -> dict[str, Any]:
    names = exchange.app.tls.use_custom(
        exchange.text("certificate", MAX_PEM + 1), exchange.text("key", MAX_PEM + 1)
    )
    return {"own_names": names}


def post_remove_certificate(exchange: Exchange) -> dict[str, Any]:
    exchange.app.tls.remove_custom()
    return {"own_names": []}


# --- Jobs. Every logged-in device belongs to the owner, so all see the same jobs. ---


def find_job(exchange: Exchange, job_id: str) -> Job:
    job = exchange.app.jobs.get(job_id)
    if job is None:
        raise Problem("This job no longer exists.", status=404)
    return job


def job_file(job: Job) -> FileReply:
    if job.state != SUCCEEDED or not job.file:
        raise Problem("The file is not ready.", status=404)
    return FileReply(job.folder / job.file, "application/zip", job.file)


def get_jobs(exchange: Exchange) -> dict[str, Any]:
    # Read the number first: an event that is seen twice does no harm, a missed one does.
    last_event = exchange.app.events.last_id
    return {"last_event": last_event, "jobs": [job.snapshot() for job in exchange.app.jobs.all()]}


def get_job(exchange: Exchange) -> dict[str, Any]:
    return {"job": find_job(exchange, exchange.params["id"]).snapshot()}


def get_job_file(exchange: Exchange) -> FileReply:
    return job_file(find_job(exchange, exchange.params["id"]))


def post_cancel_job(exchange: Exchange) -> dict[str, Any]:
    if not exchange.app.jobs.cancel(exchange.text("id")):
        raise Problem("This job no longer exists.", status=404)
    return {}


# --- Live events ---


class EventStream(Response):
    """Server-sent events. Ends when the session ends or Veil stops."""

    def __init__(self, exchange: Exchange) -> None:
        super().__init__(headers={"cache-control": "no-store"}, media_type="text/event-stream")
        del self.headers["content-length"]
        self._exchange = exchange
        self._last_id = exchange.headers.get("last-event-id", "") or exchange.text("after", 64)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        app = self._exchange.app
        subscription, complete = app.events.subscribe(self._last_id)
        app.event_streams += 1

        async def write(text: str) -> None:
            await send({"type": "http.response.body", "body": text.encode(), "more_body": True})

        async def watch(cancel: Callable[[], None]) -> None:
            while (await receive())["type"] != "http.disconnect":
                pass
            cancel()

        try:
            async with anyio.create_task_group() as group:
                group.start_soon(watch, group.cancel_scope.cancel)
                await send({"type": "http.response.start", "status": 200, "headers": self.raw_headers})
                # "complete" is false if the page must load the current state first.
                await write(_event("hello", {"complete": complete}, ""))
                while not subscription.closed and app.may_listen(self._exchange):
                    events = await subscription.wait(HEARTBEAT)
                    if subscription.missed:
                        subscription.missed = False
                        await write(_event("hello", {"complete": False}, ""))
                    if events:
                        await write("".join(_event(item.kind, item.data, item.id) for item in events))
                    else:
                        await write(":\n\n")
                await send({"type": "http.response.body", "body": b"", "more_body": False})
                group.cancel_scope.cancel()
        finally:
            app.event_streams -= 1
            subscription.close()


def _event(kind: str, data: dict[str, Any], event_id: str) -> str:
    prefix = f"id: {event_id}\n" if event_id else ""
    return f"{prefix}event: {kind}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n"


def get_events(exchange: Exchange) -> Response:
    if exchange.app.event_streams >= MAX_EVENT_STREAMS:
        raise Problem("Veil is open in too many tabs. Close some of them.", status=429)
    return EventStream(exchange)


ENDPOINTS: Iterable[Endpoint] = (
    Endpoint("GET", "/api/health", lambda exchange: {}, public=True),
    Endpoint("GET", "/api/tools", get_tools),
    Endpoint("POST", "/api/settings", post_settings),
    Endpoint("GET", "/api/network", get_network),
    Endpoint("POST", "/api/network", post_network),
    Endpoint("GET", "/api/certificate", get_certificate),
    Endpoint("GET", "/api/certificate/status", get_certificate_status),
    Endpoint("POST", "/api/certificate/own", post_own_certificate, max_body=3 * MAX_PEM),
    Endpoint("POST", "/api/certificate/own/remove", post_remove_certificate),
    Endpoint("GET", "/api/jobs", get_jobs),
    Endpoint("GET", "/api/jobs/{id}", get_job),
    Endpoint("GET", "/api/jobs/{id}/file", get_job_file),
    Endpoint("POST", "/api/jobs/cancel", post_cancel_job),
    Endpoint("GET", "/api/events", get_events),
)
