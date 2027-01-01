# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Addons, settings, network, certificates, jobs and live events."""

from __future__ import annotations

import json
import urllib.parse
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any

import anyio
from starlette.responses import Response
from starlette.types import Receive, Scope, Send

from veil import __version__
from veil.core.errors import Problem
from veil.core.finding import MAX_QUERY, find_everywhere
from veil.core.i18n import languages, spoken
from veil.core.job import SUCCEEDED, Job
from veil.core.manifest import CATEGORIES
from veil.core.media_types import KINDS, local_type
from veil.core.routes import Call, FileReply, Receiver, Reply, StreamReply
from veil.core.routes import Route as AddonRoute
from veil.core.shared import MAX_AT_ONCE
from veil.security.requests import is_loopback
from veil.security.tls import MAX_PEM
from veil.web.exchange import Endpoint, Exchange

if TYPE_CHECKING:
    from veil.core.contract import Addon

HEARTBEAT = 30.0
MAX_EVENT_STREAMS = 32
MAX_SAVED = 50
HANDOVER = "page/handover"  # No addon can have this name.


# --- Addons and settings ---


def get_addons(exchange: Exchange) -> dict[str, Any]:
    addons = exchange.app.addons
    last_event = (
        exchange.app.events.last_id
    )  # Before everything else: what happens from now on reaches the page as an event.
    exchange.app.backups.look()  # Every page starts with this question.
    exchange.app.notifications.look()
    return {
        "version": __version__, "language": exchange.app.person.get("language"), "languages": languages(), "categories": CATEGORIES, "addons": addons.public(), "all": addons.overview(),
        "bar": exchange.app.navigation.public(), "home": exchange.app.home.public(), "person": exchange.app.profile.public(),
        "counts": exchange.app.statistics.counts, "preload": bool(exchange.app.person.get("preload")), "ready": exchange.app.get_ready() if exchange.text("start", 1) else [],
        "household": sum(profile.active for profile in exchange.door.household.people.all()) > 1,
        "update": exchange.host.updates.waiting() if exchange.app.is_owner else "", "last_event": last_event,
    }  # fmt: skip


def post_preload(exchange: Exchange) -> dict[str, Any]:
    """Whether the favourite tools of this person get ready as soon as they open Veil."""
    enabled = exchange.data.get("enabled")
    if not isinstance(enabled, bool):
        raise Problem("Choose on or off.")
    exchange.app.person.set("preload", enabled)
    return {
        "preload": enabled,
        "favourites": [
            exchange.app.addons.stands[name].name for name in exchange.app.statistics.favourites()
        ],
    }


def post_switch_addon(exchange: Exchange) -> dict[str, Any]:
    enabled = exchange.data.get("enabled")
    if not isinstance(enabled, bool):
        raise Problem("Choose on or off.")
    exchange.app.addons.switch(exchange.text("addon", 32), enabled)
    return get_addons(exchange)


def post_settings(exchange: Exchange) -> dict[str, Any]:
    stand = exchange.app.addons.stands.get(exchange.text("addon"))
    values = exchange.data.get("values")
    if stand is None or not isinstance(values, dict):
        raise Problem("Unknown setting.")
    with stand.using() as addon:  # It may check what somebody chooses, and act on it.
        for name, value in values.items():
            addon.context.settings.set_from_page(str(name), value)
    if exchange.app.is_owner and any(setting.shared for setting in stand.about.settings_schema):
        exchange.host.household.folders_changed()
    return {"values": stand.context.settings.public()}


def get_shared_folders(exchange: Exchange) -> dict[str, Any]:
    """List the folders in which addons may put new files."""
    shared, main = exchange.app.addons.shared, exchange.app.addons.shared.main()
    return {
        "folders": [
            {
                **folder.public(),
                "shown_in": shared.shown_in(folder),
                "made_for": shared.made_for(folder),
                "main": folder.path == main,
            }
            for folder in shared.all()
        ],
        "owners": shared.owners,
    }


def get_files(exchange: Exchange) -> dict[str, Any]:
    """List files that the user can hand to an addon, or who offers some."""
    inputs = exchange.app.addons.inputs
    source = exchange.text("source", 32)
    if not source:
        return {"sources": inputs.sources(), "keepers": inputs.keepers()}
    numbers = [
        int(value) if value.isdigit() else 0
        for value in (exchange.text("from", 9), exchange.text("limit", 3))
    ]
    kinds = exchange.text("kinds", 40).split(",")
    return inputs.find(source, exchange.text("search"), kinds, *numbers)


def get_search(exchange: Exchange) -> dict[str, Any]:
    """Look through everything that the addons know."""
    return find_everywhere(exchange.app.addons.stands, exchange.text("text", MAX_QUERY + 1))


def get_subtitles(exchange: Exchange) -> dict[str, Any]:
    """List the subtitles that belong to a video."""
    return {"tracks": exchange.app.subtitles.tracks(exchange.text("ref"))}


def get_cues(exchange: Exchange) -> dict[str, Any]:
    return {"cues": exchange.app.subtitles.cues(exchange.text("ref"), exchange.text("track", 20))}


def get_animated(exchange: Exchange) -> dict[str, Any]:
    """Tell whether a picture moves, and how a page can play it."""
    return exchange.app.playback.look(exchange.text("ref"))


def get_animated_sheet(exchange: Exchange) -> FileReply:
    edge, number = (int(text) if text.isdecimal() and text.isascii() else -1
                    for text in (exchange.text("edge", 5), exchange.text("number", 5)))  # fmt: skip
    path = exchange.app.playback.sheet(exchange.text("ref"), exchange.text("version", 16), edge, number)
    return FileReply(path, "image/webp", immutable=True)


class _Upload:
    def __init__(self, exchange: Exchange, length: int) -> None:
        self._inputs = exchange.app.addons.inputs
        name = urllib.parse.unquote(exchange.headers.get("x-veil-name", "")[:2000])
        self._upload = self._inputs.upload(name, length)
        self._complete = False

    def write(self, data: bytes) -> None:
        self._upload.write(data)

    def finish(self) -> dict[str, Any]:
        file = self._upload.finish()
        self._complete = True
        return {"file": file.public()}

    def close(self) -> None:
        if not self._complete:
            self._upload.discard()
        self._inputs.arrived(self._upload)


def _no_handler(exchange: Exchange) -> dict[str, Any]:
    raise Problem("Not found.", status=404)


def post_remove_upload(exchange: Exchange) -> dict[str, Any]:
    exchange.app.addons.inputs.remove(exchange.text("ref"))
    return {}


def post_keep_upload(exchange: Exchange) -> dict[str, Any]:
    """Give a file that the user has here to an addon that keeps files, such as Drop."""
    inputs = exchange.app.addons.inputs
    file = inputs.open(exchange.text("ref"))
    return {"name": inputs.keep(exchange.text("keeper", 64), file.name, file.path)}


def post_lend(exchange: Exchange) -> dict[str, Any]:
    """Put a file, or the result of a task, where the user can share it with somebody. Who that is, the dialog for sharing asks."""
    addons = exchange.app.addons
    keeper, file = exchange.text("keeper", 64), addons.inputs.open(exchange.text("ref"))
    if keeper not in {stand.id for stand in addons.stands.values() if stand.about.lends}:
        raise Problem("Choose where the file should go.")
    if file.size > MAX_AT_ONCE:
        raise Problem(
            "This file is too large for this way. Save it first, and share it from there.", status=413
        )
    return {"item": addons.inputs.keep_to_share(keeper, file.name, file.path), "name": file.name}


def post_save_files(exchange: Exchange) -> dict[str, Any]:
    """Copy some small files into a shared folder, such as one of the Gallery. Anything larger is a job."""
    addons = exchange.app.addons
    refs, folder = exchange.data.get("refs"), exchange.text("folder", 64)
    files = addons.inputs.open_all(refs, KINDS)
    if len(files) > MAX_SAVED or sum(file.size for file in files) > MAX_AT_ONCE:
        raise Problem("These are too many files to save at once. Choose fewer.", status=413)
    names = [
        addons.shared.save(folder, addons.inputs.name_of(file.ref), file.name, file.path) for file in files
    ]
    return {"names": names, "folder": addons.shared.find(folder).name}


def post_folders(exchange: Exchange) -> dict[str, Any]:
    """List folders to choose from. The owner's page knows them only by name and id."""
    if exchange.data.get("address"):
        return exchange.app.picker.open_address(exchange.data["address"])
    return exchange.app.picker.open(
        exchange.text("id", 64),
        exchange.text("search", 200),
        exchange.number("from", 0),
        exchange.text("near", 64),
    )


def addon_endpoints(addon: Addon) -> list[Endpoint]:
    """Give every route of an addon an address. No addon is treated differently."""

    def endpoint(addon_id: str, route: AddonRoute) -> Endpoint:
        def handle(exchange: Exchange) -> Reply:
            return route.handler(addon_call(exchange, addon_id))

        def receive(exchange: Exchange, length: int) -> Receiver:
            assert route.upload is not None  # noqa: S101 - only used below if there is one
            return route.upload(addon_call(exchange, addon_id), length)

        return Endpoint(
            route.method, f"/api/addons/{addon_id}/{route.path}", handle, max_body=route.max_body,
            upload=receive if route.upload else None,
        )  # fmt: skip

    return [endpoint(addon.id, route) for route in addon.routes]


def addon_call(exchange: Exchange, addon_id: str, data: dict[str, Any] | None = None) -> Call:
    return Call(
        data=exchange.data if data is None else data, params=exchange.params,
        byte_range=exchange.byte_range,
        state=exchange.app.addons.state_of(exchange.session.data, addon_id),
        here=is_loopback(exchange.address),
    )  # fmt: skip


# --- Network and certificates ---


def get_network(exchange: Exchange) -> dict[str, Any]:
    """Where Veil can be reached. Members need this to add a device, but they cannot change it."""
    network = exchange.door.network.public()
    return (
        network
        if exchange.app.is_owner
        else {**network, "can_change": False, "can_change_port": False, "for_owner": True}
    )


def post_network(exchange: Exchange) -> dict[str, Any]:
    enabled = exchange.data.get("enabled")
    if not isinstance(enabled, bool):
        raise Problem("Choose on or off.")
    exchange.host.network.switch(enabled)
    return exchange.host.network.public()


def post_port(exchange: Exchange) -> dict[str, Any]:
    exchange.host.network.use_port(exchange.data.get("port"))
    return exchange.host.network.public()


def post_handover(exchange: Exchange) -> dict[str, Any]:
    """Keep what a page remembers in its browser until the same page opens at the new address.

    A browser keeps these small things for each port. Only this session gets them back.
    """
    items = exchange.data.get("items")
    if not isinstance(items, dict) or not all(isinstance(value, str) for value in items.values()):
        raise Problem("Veil could not read this request.")
    exchange.session.data[HANDOVER] = items
    return {}


def get_handover(exchange: Exchange) -> dict[str, Any]:
    return {"items": exchange.session.data.pop(HANDOVER, {})}


def get_certificate(exchange: Exchange) -> Response:
    """Send the public certificate for other devices. It never contains a private key."""
    return Response(
        exchange.door.tls.authority_pem(),
        headers={"cache-control": "no-store", "content-disposition": 'attachment; filename="veil.crt"'},
        media_type="application/x-x509-ca-cert",
    )


def get_certificate_status(exchange: Exchange) -> dict[str, Any]:
    tls = exchange.door.tls
    return {
        "fingerprint": tls.fingerprint(),
        "own_names": tls.custom_names() if exchange.app.is_owner else [],
    }


def post_own_certificate(exchange: Exchange) -> dict[str, Any]:
    names = exchange.host.tls.use_custom(
        exchange.text("certificate", MAX_PEM + 1), exchange.text("key", MAX_PEM + 1)
    )
    return {"own_names": names}


def post_remove_certificate(exchange: Exchange) -> dict[str, Any]:
    exchange.host.tls.remove_custom()
    return {"own_names": []}


# --- Jobs. All devices of a person see the same jobs, and nobody sees those of somebody else. ---


def find_job(exchange: Exchange, job_id: str) -> Job:
    job = exchange.app.jobs.get(job_id)
    if job is None:
        raise Problem("This job no longer exists.", status=404)
    return job


def job_file(job: Job) -> FileReply:
    if job.state != SUCCEEDED or not job.file:
        raise Problem("The file is not ready.", status=404)
    return FileReply(job.folder / job.file, local_type(job.file) or "application/zip", job.file)


def get_job_entry(exchange: Exchange) -> StreamReply:
    """Return one of the files in the finished ZIP of a job, without unpacking the others."""
    job = find_job(exchange, exchange.params["id"])
    entries, number = job.result.get("entries") or [], exchange.params["number"]
    if job.state != SUCCEEDED or not job.file or not number.isdecimal() or len(number) > 4 or int(number) >= len(entries):  # fmt: skip
        raise Problem("The file is not ready.", status=404)
    import zipfile  # Only for this. Without it, Veil starts faster and smaller.

    name = entries[int(number)]
    try:
        with zipfile.ZipFile(job.folder / job.file) as archive:
            size, file = archive.getinfo(name).file_size, archive.open(name)
    except (OSError, KeyError, zipfile.BadZipFile):
        raise Problem("The file no longer exists.", status=404) from None
    return StreamReply(200, local_type(name) or "application/octet-stream", file.read, file.close, lambda: None, length=size, download_name=name)  # fmt: skip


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


def post_hurry(exchange: Exchange) -> dict[str, Any]:
    """Start a job at once that waits until this computer has time."""
    exchange.app.jobs.hurry(exchange.text("id"))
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
        app, door = self._exchange.app, self._exchange.door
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
                await write(_event("hello", {"complete": complete, "port": door.server.port}, ""))
                while not subscription.closed and door.may_listen(self._exchange):
                    events = await subscription.wait(HEARTBEAT)
                    if subscription.missed:
                        subscription.missed = False
                        await write(_event("hello", {"complete": False, "port": door.server.port}, ""))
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
    return f"{prefix}event: {kind}\ndata: {json.dumps(spoken(data), separators=(',', ':'))}\n\n"


def get_events(exchange: Exchange) -> Response:
    if exchange.app.event_streams >= MAX_EVENT_STREAMS:
        raise Problem("Veil is open in too many tabs. Close some of them.", status=429)
    return EventStream(exchange)


ENDPOINTS: Iterable[Endpoint] = (
    Endpoint("GET", "/api/health", lambda exchange: {}, public=True),
    Endpoint("GET", "/api/addons", get_addons),
    Endpoint("POST", "/api/addons/switch", post_switch_addon),
    Endpoint("POST", "/api/addons/preload", post_preload),
    Endpoint("POST", "/api/settings", post_settings),
    Endpoint("POST", "/api/folders", post_folders, owner=True),
    Endpoint("GET", "/api/shared-folders", get_shared_folders),
    Endpoint("GET", "/api/files", get_files),
    Endpoint("GET", "/api/search", get_search),
    Endpoint("POST", "/api/files/upload", _no_handler, upload=_Upload),
    Endpoint("POST", "/api/files/remove", post_remove_upload),
    Endpoint("POST", "/api/files/keep", post_keep_upload),
    Endpoint("POST", "/api/files/lend", post_lend),
    Endpoint("POST", "/api/files/save", post_save_files),
    Endpoint("GET", "/api/subtitles", get_subtitles),
    Endpoint("GET", "/api/subtitles/cues", get_cues),
    Endpoint("GET", "/api/animated", get_animated),
    Endpoint("GET", "/api/animated/sheet", get_animated_sheet),
    Endpoint("GET", "/api/network", get_network),
    Endpoint("POST", "/api/network", post_network, owner=True),
    Endpoint("POST", "/api/port", post_port, owner=True),
    Endpoint("GET", "/api/handover", get_handover),
    Endpoint("POST", "/api/handover", post_handover),
    Endpoint("GET", "/api/certificate", get_certificate),
    Endpoint("GET", "/api/certificate/status", get_certificate_status),
    Endpoint("POST", "/api/certificate/own", post_own_certificate, max_body=3 * MAX_PEM, owner=True),
    Endpoint("POST", "/api/certificate/own/remove", post_remove_certificate, owner=True),
    Endpoint("GET", "/api/jobs", get_jobs),
    Endpoint("GET", "/api/jobs/{id}", get_job),
    Endpoint("GET", "/api/jobs/{id}/file", get_job_file),
    Endpoint("GET", "/api/jobs/{id}/file/{number}", get_job_entry),
    Endpoint("POST", "/api/jobs/cancel", post_cancel_job),
    Endpoint("POST", "/api/jobs/hurry", post_hurry),
    Endpoint("GET", "/api/events", get_events),
)
