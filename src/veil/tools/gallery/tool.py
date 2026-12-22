# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The gallery tool: the user's own pictures and videos."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from veil.core.contract import MAX_LIST_BODY, Call, Capabilities, FileReply, Reply, Route, Tool
from veil.core.errors import Problem
from veil.core.jobs import Job, JobHandler
from veil.core.media_types import type_for_name
from veil.core.settings import Setting
from veil.core.zipping import MAX_ITEMS, ZipExport, check_count, safe_name, unique, zip_name
from veil.security.paths import is_safe_relative
from veil.tools.gallery.browse import GalleryBrowse
from veil.tools.gallery.library import resolve_relative


class GalleryTool(Tool):
    id = "gallery"
    name = "Gallery"
    icon = "images"
    settings_schema = (
        Setting("name", "text", "Name", default="Local Files"),
        Setting("folder", "folder", "Folder with your pictures and videos", default="",
                help="Veil only reads this folder. It never changes your files."),
    )  # fmt: skip
    capabilities = Capabilities(folders=("folder",))

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("POST", "browse", self.browse),
            Route("GET", "items", self.items),
            Route("POST", "query", self.query),
            Route("POST", "random", self.random),
            Route("POST", "resolve", self.resolve, MAX_LIST_BODY),
            Route("GET", "media/{token}", lambda call: self.file(call, download=False)),
            Route("GET", "download/{token}", lambda call: self.file(call, download=True)),
            Route("POST", "export", self.export, MAX_LIST_BODY),
        )

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {"export": JobHandler(run=self._run_export, parallel=2, timeout=2 * 3600.0, resume=True)}

    def new_state(self) -> GalleryBrowse:
        return GalleryBrowse(self.root)

    def root(self) -> Path | None:
        return self.context.folder("folder")

    # --- Browsing ---

    def browse(self, call: Call) -> Reply:
        state: GalleryBrowse = call.state
        state.start(call.text("query"))
        return self._page(state, "")

    def items(self, call: Call) -> Reply:
        state: GalleryBrowse = call.state
        state.fill(call.number("position", -1))
        return self._page(state, call.text("cursor"), call.number("limit", 100))

    def query(self, call: Call) -> Reply:
        state: GalleryBrowse = call.state
        state.set_query(call.text("query"))
        return self._page(state, "")

    def random(self, call: Call) -> Reply:
        state: GalleryBrowse = call.state
        position = state.random()
        return {**self._page(state, call.text("cursor")), "position": position}

    @staticmethod
    def _page(state: GalleryBrowse, cursor: str, limit: int | None = None) -> dict[str, Any]:
        with state.lock:
            return {**state.status(), **state.feed.page(cursor, limit)}

    def resolve(self, call: Call) -> Reply:
        paths = call.data.get("paths")
        if not isinstance(paths, list) or len(paths) > MAX_ITEMS:
            raise Problem(f"Choose up to {MAX_ITEMS} saved files.")
        return {"items": call.state.resolve(paths)}

    def file(self, call: Call, download: bool) -> Reply:
        relative = call.state.file(call.params["token"])
        path = resolve_relative(self.root(), relative)
        mime = type_for_name(path.name) if path else None
        if path is None or mime is None:
            raise Problem("The file no longer exists.", status=404)
        return FileReply(path, mime, path.name if download else "")

    # --- ZIP export ---

    def export(self, call: Call) -> Reply:
        """Check everything first, so that a bad request writes nothing."""
        if self.root() is None:
            raise Problem("Choose the folder with your pictures and videos under Settings first.")
        used: set[str] = set()
        items = []
        for record in check_count(call.data.get("records")):
            # An unsafe path is a bad request. A deleted file is only a failed item.
            relative = record.get("relative")
            parts = str(relative).replace("\\", "/").split("/")
            names = [safe_name(part, "media") for part in parts if part.strip(" .")]
            if not is_safe_relative(relative) or not names:
                raise Problem("One of the saved items has an invalid name.")
            items.append([unique("/".join(names[:-1]), names[-1], used), relative])
        params = {"name": zip_name("local"), "items": items}
        job = self.context.submit("export", params, title=self.context.settings.get("name"), total=len(items))
        return {"job": job.snapshot()}

    def _run_export(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        root = self.root()
        return ZipExport(job, params["name"]).add_files(
            [(name, lambda path=path: resolve_relative(root, path)) for name, path in params["items"]]
        )
