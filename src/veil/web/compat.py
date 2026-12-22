# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Addresses of the page from 0.10.0, translated to the tools.

This is the only file of the web layer that knows particular tools. It is
deleted together with that page in milestone 2. Nothing new belongs here.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from veil import __version__
from veil.core.contract import MAX_LIST_BODY, FileReply, Reply
from veil.core.errors import Problem
from veil.core.jobs import CANCELLED, FAILED, QUEUED, RUNNING, SUCCEEDED, UNFINISHED, Job
from veil.core.paging import MAX_PAGE
from veil.tools.booru.tool import BooruTool
from veil.tools.gallery.tool import GalleryTool
from veil.web.exchange import Endpoint, Exchange
from veil.web.system import find_job, job_file, tool_call

_ACTIVE = "compat"
_PHASES = {
    QUEUED: "queued", RUNNING: "downloading", SUCCEEDED: "complete", FAILED: "error", CANCELLED: "cancelled",
}  # fmt: skip


def _gallery(exchange: Exchange) -> GalleryTool:
    tool = exchange.app.tools.tools["gallery"]
    assert isinstance(tool, GalleryTool)  # noqa: S101 - a check for mypy
    return tool


def _booru(exchange: Exchange) -> BooruTool:
    tool = exchange.app.tools.tools["booru"]
    assert isinstance(tool, BooruTool)  # noqa: S101 - a check for mypy
    return tool


def _uses_gallery(exchange: Exchange) -> bool:
    return bool(exchange.session.data.get(_ACTIVE) == "gallery")


def _state(exchange: Exchange, reply: Reply, position: int = 0) -> dict[str, Any]:
    """Describe a search the way the old page expects it."""
    assert isinstance(reply, dict)  # noqa: S101 - these handlers return data
    gallery = _uses_gallery(exchange)
    loading = bool(reply["loading"])
    return {
        **reply,
        "source": "local" if gallery else reply["source"],
        "position": position if reply["count"] else -1,
        "indexing": loading,
        "local_has_more": gallery and not reply["exhausted"],
        "external_busy": not gallery and reply["external_busy"],
        "estimated_total": None if gallery and not reply["exhausted"] else reply["estimated_total"],
    }


def get_bootstrap(exchange: Exchange) -> dict[str, Any]:
    gallery = _gallery(exchange)
    return {
        "version": __version__,
        "sources": _booru(exchange).sources.public(),
        "local": {
            "id": "local",
            "name": gallery.context.settings.get("name"),
            "enabled": gallery.root() is not None,
        },
    }


def post_search(exchange: Exchange) -> dict[str, Any]:
    if exchange.text("source").strip().lower() == "local":
        call = tool_call(exchange, "gallery", {"query": exchange.text("local_query")})
        reply = _gallery(exchange).browse(call)
        exchange.session.data[_ACTIVE] = "gallery"
    else:
        reply = _booru(exchange).search(tool_call(exchange, "booru"))
        exchange.session.data[_ACTIVE] = "booru"
    return _state(exchange, reply)


def get_state(exchange: Exchange) -> dict[str, Any]:
    data = {**exchange.data, "limit": MAX_PAGE}
    if _uses_gallery(exchange):
        reply = _gallery(exchange).items(tool_call(exchange, "gallery", data))
    else:
        reply = _booru(exchange).items(tool_call(exchange, "booru", data))
    return _state(exchange, reply)


def post_avoid(exchange: Exchange) -> dict[str, Any]:
    reply = _booru(exchange).avoid(tool_call(exchange, "booru"))
    if _uses_gallery(exchange) or not isinstance(reply, dict):
        return {}
    return {"avoid_tags": reply["avoid_tags"], "state": _state(exchange, reply)}


def post_local_query(exchange: Exchange) -> dict[str, Any]:
    return _state(exchange, _gallery(exchange).query(tool_call(exchange, "gallery")))


def post_local_random(exchange: Exchange) -> dict[str, Any]:
    reply = _gallery(exchange).random(tool_call(exchange, "gallery"))
    assert isinstance(reply, dict)  # noqa: S101 - a check for mypy
    return _state(exchange, reply, reply["position"])


def post_resolve_saved(exchange: Exchange) -> Reply:
    return _gallery(exchange).resolve(tool_call(exchange, "gallery"))


def _batch(job: Job) -> dict[str, Any]:
    data = job.snapshot()
    return {
        "job_id": job.id, "phase": _PHASES[data["state"]], "completed": data["done"], "total": data["total"],
        "current": data["current"], "error": data["error"] or None, "bytes_written": data["size"],
        "done": data["state"] not in UNFINISHED, "filename": data["file"],
        "failed": data["result"].get("failed", 0), "failures": data["result"].get("failures", []),
    }  # fmt: skip


def _started(exchange: Exchange, reply: Reply) -> Job:
    assert isinstance(reply, dict)  # noqa: S101 - a check for mypy
    return find_job(exchange, reply["job"]["id"])


def post_create_batch(exchange: Exchange) -> dict[str, Any]:
    mode = exchange.text("mode").strip().lower()
    data = {"source": mode, "records": exchange.data.get("records")}
    if mode == "local":
        reply = _gallery(exchange).export(tool_call(exchange, "gallery", data))
    else:
        reply = _booru(exchange).export(tool_call(exchange, "booru", data))
    return _batch(_started(exchange, reply))


def get_batch_status(exchange: Exchange) -> dict[str, Any]:
    return _batch(find_job(exchange, exchange.text("job")))


def get_batch_download(exchange: Exchange) -> FileReply:
    return job_file(find_job(exchange, exchange.text("job")))


def post_cancel_batch(exchange: Exchange) -> dict[str, Any]:
    exchange.app.jobs.cancel(find_job(exchange, exchange.text("job")).id)
    return {}


def _addition(exchange: Exchange, job: Job) -> dict[str, Any]:
    data = job.snapshot()
    if data["state"] in {FAILED, CANCELLED}:
        raise Problem(data["error"])
    return {
        "job_id": job.id, "done": data["state"] == SUCCEEDED, "completed": data["done"],
        "total": data["total"], "added": data["result"].get("added", 0),
        "results": data["result"].get("results", []), "sources": _booru(exchange).sources.public(),
    }  # fmt: skip


def post_add_sources(exchange: Exchange) -> dict[str, Any]:
    reply = _booru(exchange).add_sources(tool_call(exchange, "booru"))
    return _addition(exchange, _started(exchange, reply))


def get_add_status(exchange: Exchange) -> dict[str, Any]:
    return _addition(exchange, find_job(exchange, exchange.text("id")))


def post_remove_source(exchange: Exchange) -> Reply:
    return _booru(exchange).remove_source(tool_call(exchange, "booru"))


def get_media(exchange: Exchange) -> Reply:
    return _booru(exchange).media(tool_call(exchange, "booru"), download=False)


def get_download(exchange: Exchange) -> Reply:
    return _booru(exchange).media(tool_call(exchange, "booru"), download=True)


ENDPOINTS: Sequence[Endpoint] = (
    Endpoint("GET", "/api/bootstrap", get_bootstrap),
    Endpoint("POST", "/api/search", post_search),
    Endpoint("GET", "/api/state", get_state),
    Endpoint("POST", "/api/avoid", post_avoid),
    Endpoint("POST", "/api/local/query", post_local_query),
    Endpoint("POST", "/api/local/random", post_local_random),
    Endpoint("POST", "/api/local/resolve-saved", post_resolve_saved, max_body=MAX_LIST_BODY),
    Endpoint("POST", "/api/batch/create", post_create_batch, max_body=MAX_LIST_BODY),
    Endpoint("GET", "/api/batch/status", get_batch_status),
    Endpoint("GET", "/api/batch/download", get_batch_download),
    Endpoint("POST", "/api/batch/cancel", post_cancel_batch),
    Endpoint("POST", "/api/sources/add", post_add_sources),
    Endpoint("GET", "/api/sources/add/status", get_add_status),
    Endpoint("POST", "/api/sources/remove", post_remove_source),
    Endpoint("GET", "/api/media", get_media),
    Endpoint("GET", "/api/download", get_download),
)
