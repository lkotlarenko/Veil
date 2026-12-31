# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What an addon needs to describe its pictures: the routes for its page, and the job that does the work.

The addon only says which file somebody means. ``components/captions.js`` is the part of the page that belongs to it.
"""

from __future__ import annotations

import secrets
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing
from pathlib import Path
from typing import TYPE_CHECKING, Any

from veil.core.captions.engine import EDGE
from veil.core.captions.words import RICH, Wish, tidy
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.inputs import InputFile
from veil.core.job import Job, JobHandler
from veil.core.media.ffmpeg import FFmpeg
from veil.core.media.pictures import ask_for_picture, picture_workers
from veil.core.routes import MAX_LIST_BODY, Call, Reply, Route
from veil.core.workers import WorkerPool
from veil.security.files import private_folder

if TYPE_CHECKING:
    from veil.core.contract import AddonContext

MOST = 20_000  # Pictures in one job.
MOST_FAILURES = 5  # After so many in a row, something is wrong that has nothing to do with the pictures.
MEMORY = 1536 * 1024**2
FRAME_AT = 3.0  # Seconds. The very first picture of a film is often black.
FRAME = 1024
TIMEOUT = 24 * 3600.0


def small_copy(pool: WorkerPool, job: Job, path: Path) -> Path:
    """Make a plain JPG of any picture, also of a moving one. Whoever calls this deletes it."""
    data = ask_for_picture(pool, {"do": "still", "path": str(path), "edge": EDGE}, job)
    new = private_folder(job.folder) / f"look-{secrets.token_hex(8)}.jpg"
    new.write_bytes(data)
    return new


class CaptionDesk:
    """``find`` returns the file of an id that a page sent, or raises a Problem. ``source`` says whose ids they are."""

    def __init__(
        self, context: AddonContext, find: Callable[[str], InputFile], films: FFmpeg | None = None,
        *, whose: Callable[[str], tuple[str, str]],
    ) -> None:  # fmt: skip
        self._context = context
        self._captions = context.captions
        self._find = find
        self._films = films
        self._whose = whose

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "captions/options", lambda call: self._captions.options()),
            Route("POST", "captions/options", lambda call: self._captions.choose(call.data)),
            Route("POST", "captions/about", lambda call: self.about(call.text("id"))),
            Route("POST", "captions/save", self.save),
            Route("POST", "captions/write", self.write, MAX_LIST_BODY),
        )

    @property
    def handlers(self) -> Mapping[str, JobHandler]:
        return {"describe": JobHandler(self.run, timeout=TIMEOUT, resume=True)}

    # --- What is known ---

    def _print(self, item: str, file: InputFile) -> str:
        source, name = self._whose(item)
        try:
            return self._captions.store.print_of(source, name, file.path)
        except OSError:
            raise Problem("The file no longer exists.", status=404) from None

    def about(self, item: str) -> dict[str, Any]:
        file = self._find(item)
        return {"captions": self._captions.store.all(self._print(item, file)), "name": file.name}

    def save(self, call: Call) -> Reply:
        """Save what somebody wrote, or lock and unlock a text."""
        item, data = call.text("id"), call.data
        file = self._find(item)
        found = self._print(item, file)
        self._captions.store.edit(
            found, data.get("style"), data.get("language"), data.get("text"), data.get("locked")
        )
        self._print(
            item, file
        )  # Now that there are words for the content, Veil remembers that this file has it.
        return self.about(item)

    # --- Describing ---

    def write(self, call: Call) -> Reply:
        """Let a model describe pictures. With ``quiet``, nobody asked for it, so it waits until the computer has time."""
        ids = call.data.get("ids")
        if not isinstance(ids, list) or not 0 < len(ids) <= MOST or any(not isinstance(item, str) or len(item) > 200 for item in ids):  # fmt: skip
            raise Problem(t("Choose between 1 and {most} pictures.", most=MOST))
        return {"job": self.submit(list(dict.fromkeys(ids)), self._captions.wish(call.data), again=call.data.get("again") is True,
                                   quiet=call.data.get("quiet") is True).snapshot()}  # fmt: skip

    def submit(self, ids: Sequence[str], wish: Wish, *, again: bool = False, quiet: bool = False) -> Job:
        params = {"ids": list(ids), "style": wish.style, "language": wish.language, "model": wish.model, "detail": wish.detail, "own": wish.own, "again": again, "quiet": quiet}  # fmt: skip
        return self._context.submit(
            "describe", params, title="Describing pictures", total=len(ids), background=quiet or len(ids) > 1
        )

    def run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        ids, wish = (
            params["ids"],
            Wish(
                params["style"],
                params["language"],
                params["model"],
                params.get("detail", RICH),
                params.get("own", ""),
            ),
        )
        job.told = bool(params.get("quiet"))
        look: Callable[[Job, Path, Wish], str] | None = None
        written = skipped = failed = row = 0
        with closing(picture_workers(1, MEMORY)) as workers:
            for number, item in enumerate(ids):
                job.check()
                if number and job.has_to_step_back():
                    # Somebody needs the computer. The rest waits for a calmer moment.
                    self.submit(
                        ids[number:], wish, again=bool(params["again"]), quiet=bool(params.get("quiet"))
                    )
                    break
                try:
                    file = self._find(item)
                    job.progress(done=number, current=file.name)
                    found = self._print(item, file)
                    known = self._captions.store.get(found, wish.style, wish.language)
                    if known is not None and (known["locked"] or not params["again"]):
                        self._print(item, file)
                        skipped += 1
                    else:
                        with self._captions.turns.take(job, "Waiting for another picture"):
                            job.progress(done=number, current=file.name)
                            look = look or self._captions.engine.open(wish.model)
                            text = tidy(wish.style, self._look(job, workers, file, look, wish))
                        job.check()
                        if not text:
                            raise Problem("The model found no words for this picture. Try another model.")
                        self._captions.store.write(found, wish.style, wish.language, text, self._name(wish))
                        self._print(item, file)
                        written += 1
                    row = 0
                except Problem:
                    failed, row = failed + 1, row + 1
                    if len(ids) == 1 or row >= MOST_FAILURES or not self._can_open(wish):
                        raise
                job.progress(done=number + 1)
        return {"written": written, "skipped": skipped, "failed": failed}

    def _can_open(self, wish: Wish) -> bool:
        return any(one["id"] == wish.model for one in self._captions.engine.models())

    def _name(self, wish: Wish) -> str:
        return next(
            (str(one["name"]) for one in self._captions.engine.models() if one["id"] == wish.model), ""
        )

    def _look(self, job: Job, workers: WorkerPool, file: InputFile, look: Callable[[Job, Path, Wish], str], wish: Wish) -> str:  # fmt: skip
        small = self.small_copy(job, workers, file)
        try:
            return look(job, small, wish)
        finally:
            small.unlink(missing_ok=True)

    def small_copy(self, job: Job, workers: WorkerPool, file: InputFile) -> Path:
        """Make a small plain JPG of a picture or a film in the folder of the job. Whoever calls this deletes it."""
        if file.kind != "video":
            return small_copy(workers, job, file.path)
        frame = private_folder(job.folder) / f"frame-{secrets.token_hex(8)}.jpg"
        try:
            frame.write_bytes(self._frame(file.path))
            return small_copy(workers, job, frame)
        finally:
            frame.unlink(missing_ok=True)

    def _frame(self, path: Path) -> bytes:
        if self._films is None or not self._films.ready:
            raise Problem("Veil needs FFmpeg to look at videos. Set it up in the settings.")
        return self._films.frame(path, min(FRAME_AT, self._films.look_at(path).duration / 4), FRAME)
