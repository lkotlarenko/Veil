# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Makes the small picture of each file: when somebody sees it, when somebody asks for all, and in advance while nothing else is to do."""

from __future__ import annotations

import math
import time
from pathlib import Path
from typing import Any

from veil.addons.gallery.index import MediaIndex
from veil.addons.gallery.links import Links
from veil.addons.gallery.marks import Marks
from veil.addons.gallery.previews import TILE, Previews
from veil.addons.gallery.tables import WEB
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.job import UNFINISHED, Job
from veil.core.media.ffmpeg import FFmpeg
from veil.core.routes import Call, Reply, Route

FRAME_AT = 3.0  # Seconds. The very first picture of a film is often black.
LATER = 3600.0  # Seconds that previews are made in advance until other work gets a turn.
MOST_FAILURES = 5  # After so many in a row, something is wrong that has nothing to do with the files.


class _NoFrame(Problem):
    """There is no picture of a film."""


class Drawing:
    def __init__(self, context: AddonContext, index: MediaIndex, marks: Marks, links: Links, previews: Previews, films: FFmpeg) -> None:  # fmt: skip
        self._context = context
        self._index = index
        self._marks = marks
        self._links = links
        self._previews = previews
        self._films = films
        self._later = ""  # The id of the last job that made previews in advance.

    @property
    def routes(self) -> tuple[Route, ...]:
        return (Route("POST", "prepare", self.prepare), Route("POST", "cover", self.choose_cover))

    def choose_cover(self, call: Call) -> Reply:
        """Take a moment of a film as its small picture, or go back to the usual one. The film itself never changes."""
        media_id, at = call.number("id", 0), call.data.get("at")
        found = self._index.locate(media_id)
        if found is None:
            raise Problem("The file no longer exists.", status=404)
        if not found[2].startswith("video/"):
            raise Problem("Only videos can have another picture.")
        if at is not None:
            if isinstance(at, bool) or not isinstance(at, (int, float)) or not math.isfinite(at) or at < 0:
                raise Problem("Veil could not read this choice.")
            length = self._films.look_at(found[0]).duration
            at = round(min(float(at), max(0.0, length - 0.1)) if length else float(at), 2)
            if not self._films.has_picture(found[0], at):
                raise Problem("There is no picture at this moment of the video. Choose another one.")
        self._marks.choose_cover(media_id, at)
        self._context.tell_pages()
        return {"item": self._index.describe([media_id])[0]}

    def _is_going_on(self) -> bool:
        job = self._context.job(self._later)
        return job is not None and job.state in UNFINISHED

    def get(self, media_id: int, tile: bool) -> Path | None:
        if tile and self._index.place_of(media_id)[0] == WEB:
            address = self._links.address(media_id)
            return self._previews.get_made(address, lambda new: self._links.fetch_picture(str(media_id), new))
        found = self._index.locate(media_id)
        if found is None:
            raise Problem("The file no longer exists.", status=404)
        path, key, mime = found
        if mime.startswith("image/"):
            picture = self._previews.get(path, key, tile=tile)
            if tile and picture is not None:
                self._index.drawn(media_id)
            return picture
        if not tile or not mime.startswith("video/") or not self._films.ready:
            raise Problem("This file has no picture.", status=404)

        chosen = self._marks.cover(media_id)

        def frame(new: Path) -> None:
            try:
                length = self._films.look_at(path).duration
                self._index.lasts(media_id, length)
                at = min(FRAME_AT, length / 4)
                if chosen is not None and self._films.has_picture(path, chosen):
                    at = chosen  # Somebody may have put a shorter film into the place of this one since.
                new.write_bytes(self._films.frame(path, at, 2 * TILE))
            except Problem as problem:
                raise _NoFrame(str(problem)) from None

        try:
            picture = self._previews.get_made(key if chosen is None else f"{key}\0{chosen}", frame)
        except _NoFrame:
            return (
                None  # A film that FFmpeg cannot read. Every other problem has nothing to do with the film.
            )
        if picture is not None:
            self._index.drawn(media_id)
        return picture

    def _kinds(self) -> tuple[str, ...]:
        return ("image", "video") if self._films.ready else ("image",)

    def prepare(self, call: Call) -> Reply:
        """Make all previews now instead of when they are first seen."""
        total = len(self._index.without_preview(self._kinds()))
        return {
            "job": self._context.submit("prepare", {}, title="Preparing previews", total=total).snapshot()
        }

    def run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        self._draw(job)
        return {}

    def start_later(self) -> None:
        """Make the previews that are missing while the computer has nothing else to do."""
        if not self._context.settings.get("previews") or self._is_going_on():
            return
        if total := len(self._index.without_preview(self._kinds())):
            job = self._context.submit("later", {}, title="Preparing previews", total=total, background=True)
            self._later = job.id

    def run_later(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        job.told = True  # Nobody asked for it.
        if self._previews.cache.is_nearly_full():
            self._index.draw_no_more(self._kinds())
        elif self._context.settings.get("previews") and not self._draw(job, LATER):
            self._later = ""  # Whatever is left waits for a calmer moment.
            self.start_later()
        return {}

    def _draw(self, job: Job, seconds: float = 0.0) -> bool:
        """Make the previews that are missing, newest first. Return whether there is nothing left to go on with."""
        ends, failed = time.monotonic() + seconds, 0
        for number, media_id in enumerate(self._index.without_preview(self._kinds())):
            job.check()
            if job.has_to_step_back() or (seconds and time.monotonic() > ends):
                return False
            job.progress(done=number)
            content = self._index.content(media_id)
            try:
                if self.get(media_id, tile=True) is None:
                    self._index.mark_broken(media_id, content)
                failed = 0
            except Problem as problem:  # One file that has gone does not hold up the others.
                failed += problem.status != 404
                if problem.status == 507 or failed >= MOST_FAILURES:
                    if job.background:
                        return True  # The next visit tries again.
                    raise
            job.progress(done=number + 1)
        return True
