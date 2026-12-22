# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The booru tool: search, show and save pictures of sites the user added."""

from __future__ import annotations

import re
import urllib.parse
from collections.abc import Mapping, Sequence
from pathlib import Path, PurePosixPath
from typing import Any

from veil.core.contract import MAX_LIST_BODY, Call, Capabilities, Reply, Route, StreamReply, Tool, ToolContext
from veil.core.errors import Problem
from veil.core.jobs import Job, JobHandler, Stopped
from veil.core.media_types import safe_media_type
from veil.core.zipping import ZipExport, check_count, safe_name, unique, zip_name
from veil.security.outbound import OutboundError
from veil.tools.booru.adding import add_handler, clean_urls
from veil.tools.booru.client import SourceClient
from veil.tools.booru.definition import SourceError, normalize_search_tags
from veil.tools.booru.discovery import discover_booru_source
from veil.tools.booru.search import BooruSearch
from veil.tools.booru.sources import MIGRATIONS, SourceStore

DOWNLOAD_WORKERS = 5
ATTEMPTS = 3
_CONTENT_RANGE = re.compile(r"bytes (\d+-\d+|\*)/(\d+|\*)")


class BooruTool(Tool):
    id = "booru"
    name = "Sources"
    icon = "globe"
    capabilities = Capabilities(network=True)
    migrations = MIGRATIONS
    min_interval = 0.65

    def __init__(self, context: ToolContext) -> None:
        super().__init__(context)
        self.sources = SourceStore(context, self.min_interval)

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "sources", lambda call: {"sources": self.sources.public()}),
            Route("POST", "sources/add", self.add_sources),
            Route("POST", "sources/remove", self.remove_source),
            Route("POST", "sources/key", self.set_key),
            Route("POST", "search", self.search),
            Route("GET", "items", self.items),
            Route("POST", "avoid", self.avoid),
            Route("GET", "media", lambda call: self.media(call, download=False)),
            Route("GET", "download", lambda call: self.media(call, download=True)),
            Route("POST", "export", self.export, MAX_LIST_BODY),
        )

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {
            "add": add_handler(
                self.sources,
                lambda url, progress: discover_booru_source(self.context.outbound, url, progress),
            ),
            "export": JobHandler(run=self._run_export, parallel=2, timeout=2 * 3600.0, resume=True),
        }

    def new_state(self) -> BooruSearch:
        return BooruSearch(self.sources.clients)

    def close(self) -> None:
        self.sources.close()

    # --- Sources ---

    def add_sources(self, call: Call) -> Reply:
        urls = clean_urls(call.data.get("urls", ""))
        job = self.context.submit("add", {"urls": urls}, title="Add sources", total=len(urls))
        return {"job": job.snapshot()}

    def remove_source(self, call: Call) -> Reply:
        source_id = call.text("id", 64).strip().lower()
        self.sources.remove(source_id)
        return {"removed": source_id, "sources": self.sources.public()}

    def set_key(self, call: Call) -> Reply:
        self.sources.set_credentials(
            call.text("id", 64), call.text("user_id", 600), call.text("api_key", 600)
        )
        return {"sources": self.sources.public()}

    # --- Search ---

    def search(self, call: Call) -> Reply:
        state: BooruSearch = call.state
        state.start_search(
            self.sources.client(call.text("source", 64)).source_id,
            normalize_search_tags(call.text("tags", 4000)),
            normalize_search_tags(call.text("avoid_tags", 4000)),
            call.data.get("random_mode") is True,
        )
        status = state.status()
        if not state.queue and status["error"]:
            raise SourceError(status["error"])
        return {**status, **state.feed.page("")}

    def items(self, call: Call) -> Reply:
        state: BooruSearch = call.state
        state.maybe_fill(call.number("position", -1))
        with state.lock:
            return {**state.status(), **state.feed.page(call.text("cursor"), call.number("limit", 100))}

    def avoid(self, call: Call) -> Reply:
        tags = call.data.get("tags") or []
        if not isinstance(tags, list):
            raise Problem("Enter the tags again.")
        state: BooruSearch = call.state
        state.update_avoid(normalize_search_tags(",".join(map(str, tags))))
        with state.lock:
            return {"avoid_tags": sorted(state.avoid_tags), **state.status(), **state.feed.page("")}

    # --- Files ---

    def media(self, call: Call, download: bool) -> Reply:
        """Pass on a picture or video, so that its server never sees the browser."""
        client = self.sources.client(call.text("source", 64))
        url = call.text("url", 8192)
        thumbnail = call.data.get("kind") == "thumb"
        allowed = client.definition.is_allowed_thumbnail if thumbnail else client.definition.is_allowed_media
        if not allowed(url):
            raise Problem("This file does not belong to the source.")
        response = client.open_media(url, thumbnail=thumbnail, byte_range=call.byte_range)
        length = response.headers.get("Content-Length") or ""
        content_range = response.headers.get("Content-Range") or ""
        return StreamReply(
            status=response.status,
            media_type=safe_media_type(response.media_type, response.url) or "application/octet-stream",
            read=response.read,
            close=response.close,
            abort=response.abort,
            length=int(length) if length.isdigit() and len(length) < 16 else None,
            content_range=content_range if _CONTENT_RANGE.fullmatch(content_range) else "",
            ranges=bool(call.byte_range) and response.status == 206,
            download_name=Path(urllib.parse.unquote(urllib.parse.urlsplit(url).path)).name
            if download
            else "",
        )

    # --- ZIP export ---

    def export(self, call: Call) -> Reply:
        """Check everything first, so that a bad request writes nothing."""
        client = self.sources.client(call.text("source", 64))
        used: set[str] = set()
        items = []
        for number, record in enumerate(check_count(call.data.get("records")), start=1):
            url = record.get("url")
            if (
                not isinstance(url, str)
                or record.get("source", client.source_id) != client.source_id
                or not client.definition.is_allowed_media(url)
            ):
                raise Problem("One of the saved items does not belong to this source.")
            tags = record.get("search_tags")
            words = [safe_name(str(tag), "tag")[:40] for tag in tags[:4]] if isinstance(tags, list) else []
            name = safe_name(PurePosixPath(url.split("?", 1)[0]).name, f"media-{number:04d}")
            items.append([unique("+".join(words) or "untagged", name, used), url])
        params = {"source": client.source_id, "name": zip_name(client.source_id), "items": items}
        job = self.context.submit("export", params, title=client.definition.alias, total=len(items))
        return {"job": job.snapshot()}

    def _run_export(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        client = self.sources.client(params["source"])
        export = ZipExport(job, params["name"])
        return export.add_downloads(
            [
                (name, lambda target, url=url: self._download(export, client, url, target))
                for name, url in params["items"]
            ],
            DOWNLOAD_WORKERS,
        )

    def _download(self, export: ZipExport, client: SourceClient, url: str, target: Path) -> None:
        job = export.job
        for attempt in range(1, ATTEMPTS + 1):
            job.check()
            written = 0
            try:
                with client.open_download(url) as response, target.open("wb") as output:
                    withdraw = job.on_stop(response.abort)
                    try:
                        export.copy(response.read, output)
                        return
                    finally:
                        written = output.tell()
                        withdraw()
            except (SourceError, OutboundError) as exc:
                if job.stopping:
                    job.check()
                job.forget_bytes(written)
                if attempt == ATTEMPTS:
                    raise Problem(str(exc)) from exc
                job.pause(0.45 * attempt)
            except Stopped:
                raise
