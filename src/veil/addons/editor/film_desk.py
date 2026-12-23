# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The addresses and jobs for editing videos."""

from __future__ import annotations

import io
import threading
from collections import Counter, OrderedDict
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from veil.addons.editor.film_recipe import FILMS, SOUNDS, Film, clean_film
from veil.addons.editor.films import SAME, Plan, guess, make_film, make_plan, make_still, sources_of
from veil.core.contract import AddonContext, Call, FileReply, Reply, Route, StreamReply
from veil.core.errors import Problem
from veil.core.inputs import MAX_FILES, InputFile
from veil.core.jobs import Job, JobHandler
from veil.core.media.ffmpeg import FFmpeg, Info, Picture
from veil.core.media.work import MAX_BYTES, TIMEOUT, Delivery, attempt, check_folder, conclude, new_row
from veil.core.media_types import type_for_name

KINDS = ("video",)
INSIDE = "Edited"
FRAME_EDGES = (160, 1280)  # For the timeline, and for videos that the browser cannot play.
KEPT_FRAMES = 200
FRAMES_AT_ONCE = 2
STILLS = {"jpg": "JPG", "png": "PNG"}
MAX_FILM_BODY = 128 * 1024  # 100 parts.
_SOUND_HELP = {
    "mp3": "Plays everywhere.",
    "m4a": "For phones.",
    "opus": "Small files.",
    "wav": "Not compressed.",
}


class FilmDesk:
    def __init__(self, context: AddonContext) -> None:
        self.context = context
        self.ffmpeg = FFmpeg(context)
        self._frames: OrderedDict[tuple[str, int, float, int], bytes] = OrderedDict()
        self._turns = threading.BoundedSemaphore(FRAMES_AT_ONCE)

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "films/options", self.options),
            Route("GET", "films/media", self.media),
            Route("POST", "films/frame", self.frame),
            Route("POST", "films/look", self.look),
            Route("POST", "films/check", self.check, max_body=MAX_FILM_BODY),
            Route("POST", "films/start", self.start, max_body=MAX_FILM_BODY),
            Route("POST", "films/still", self.still),
        )

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {
            "film": JobHandler(run=self.run, timeout=TIMEOUT, max_bytes=MAX_BYTES),
            "still": JobHandler(run=self.run_still, timeout=120),
        }

    def _file(self, call: Call) -> InputFile:
        return self.context.inputs.open_all([call.text("file", 200)], KINDS)[0]

    def _look(self, file: InputFile, job: Job | None = None) -> tuple[Info, Picture]:
        info = self.ffmpeg.look_at(file.path, job)
        if info.picture is None:
            raise Problem(f"“{file.name}” has no picture.")
        if not info.duration:
            raise Problem(f"The length of “{file.name}” is unknown, so it cannot be cut.")
        return info, info.picture

    # --- For the page ---

    def options(self, call: Call) -> Reply:
        films = {"mp4": "Plays almost everywhere.", "webm": "For websites. Takes much longer to make."}
        return {
            "ready": self.ffmpeg.ready,
            "films": [{"id": key, "name": name, "help": films[key]} for key, name in FILMS.items()],
            "sounds": [{"id": key, "name": name, "help": _SOUND_HELP[key]} for key, name in SOUNDS.items()],
        }

    def media(self, call: Call) -> Reply:
        """The video itself, for the player of the browser."""
        file = self._file(call)
        return FileReply(file.path, type_for_name(file.name) or "application/octet-stream")

    def look(self, call: Call) -> Reply:
        info, picture = self._look(self._file(call))
        return {
            "seconds": round(info.duration, 3), "width": picture.width, "height": picture.height,
            "rate": round(picture.rate, 3), "sound": bool(info.sound),
        }  # fmt: skip

    def frame(self, call: Call) -> Reply:
        file = self._file(call)
        edge = min(FRAME_EDGES, key=lambda known: abs(known - call.number("edge", FRAME_EDGES[0])))
        info, picture = self._look(file)
        # Nothing comes after the last picture.
        at = min(call.number("at", 0) / 1000, info.duration - 2 / picture.rate)
        key = (str(file.path), file.path.stat().st_mtime_ns, max(0.0, at), edge)
        data = self._frames.get(key)
        if data is None:
            with self._turns:
                data = self.ffmpeg.frame(file.path, key[2], edge)
            self._frames[key] = data
            while len(self._frames) > KEPT_FRAMES:
                self._frames.popitem(last=False)
        return StreamReply(
            200, "image/jpeg", io.BytesIO(data).read, lambda: None, lambda: None, length=len(data)
        )

    # --- Making films ---

    def _plans(self, film: Film, job: Job | None = None) -> list[Plan]:
        """Work out what to do: one plan for each file that is made."""
        refs = list(dict.fromkeys(part.ref for part in film.parts))
        if len(refs) > MAX_FILES:
            raise Problem(f"Choose up to {MAX_FILES} files at once.")
        files = {file.ref: file for file in self.context.inputs.open_all(refs, KINDS)}
        sources = sources_of(film, {ref: (file, self._look(file, job)[0]) for ref, file in files.items()})
        groups = [sources] if film.together else [[source] for source in sources]
        return [make_plan(self.ffmpeg, film, group, job) for group in groups]

    def check(self, call: Call) -> Reply:
        """Tell what would happen, before anything is made."""
        film = clean_film(call.data)
        plans = self._plans(film)
        return {
            "seconds": round(sum(plan.length for plan in plans), 2),
            "bytes": sum(guess(plan, film.form)[0] for plan in plans),
            "copied": all(plan.copied for plan in plans),
            "width": plans[0].width, "height": plans[0].height, "files": len(plans),
            "starts": [round(source.part.start, 3) for plan in plans for source in plan.sources],
        }  # fmt: skip

    def start(self, call: Call) -> Reply:
        film = clean_film(call.data)
        plans = self._plans(film)
        folder = call.text("folder", 64)
        check_folder(self.context, folder, sum(guess(plan, film.form)[1] for plan in plans))
        wanted = {
            key: call.data[key]
            for key in ("parts", "format", "side", "together", "quick")
            if key in call.data
        }
        params = {"film": wanted, "folder": folder, "details": call.data.get("details") is True}
        first = plans[0].sources[0].file.name
        title = f"Editing “{first}”" if len(film.parts) == 1 else f"Editing {len(film.parts)} parts"
        return {"job": self.context.submit("film", params, title=title, total=len(plans)).snapshot()}

    def run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        film = clean_film(params["film"])
        delivery = Delivery.open(self.context, job, params["folder"], INSIDE)
        films = [film] if film.together else [replace(film, parts=(part,)) for part in film.parts]
        often = Counter(part.ref for part in film.parts)
        rows = []
        for number, one in enumerate(films):
            job.check()
            row = new_row()
            with attempt(job, row) as work:
                (plan,) = self._plans(one, job)
                source = plan.sources[0]
                name = Path(source.file.name).stem
                if not film.together and often[source.part.ref] > 1:
                    name += f", part {number + 1}"
                row["name"] = name
                job.progress(done=number, current=name)
                delivery.check_room(guess(plan, film.form)[1])
                made = make_film(self.ffmpeg, job, plan, work, film.form, params["details"],
                                 lambda part, number=number: job.progress(done=number, part=part))  # type: ignore[misc]  # fmt: skip
                job.check()
                size = made.stat().st_size
                name = delivery.add(made, f"{name}{made.suffix}")
                row |= {"name": name, "state": "done", "after": size, "note": SAME if plan.copied else ""}
            rows.append(row)
        return conclude(delivery, rows, INSIDE)

    # --- Single pictures ---

    def still(self, call: Call) -> Reply:
        """Save the picture that is shown. It is a film of one short part, so its shape is checked the same way."""
        form = call.text("format", 4)
        if form not in STILLS:
            raise Problem("Choose a format.")
        film = clean_film({"parts": [call.data.get("part")], "format": "mp4"})
        (plan,) = self._plans(film)
        folder = call.text("folder", 64)
        check_folder(self.context, folder, 0)
        params = {"part": call.data["part"], "format": form, "folder": folder}
        title = f"Saving a picture of “{plan.sources[0].file.name}”"
        return {"job": self.context.submit("still", params, title=title, total=1).snapshot()}

    def run_still(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        delivery = Delivery.open(self.context, job, params["folder"], INSIDE)
        row = new_row()
        with attempt(job, row) as work:
            (plan,) = self._plans(clean_film({"parts": [params["part"]], "format": "mp4"}), job)
            source = plan.sources[0]
            minutes, seconds = divmod(source.part.start, 60)
            row["name"] = f"{Path(source.file.name).stem} {int(minutes)}m{seconds:04.1f}s"
            target = work / f"result.{params['format']}"
            make_still(self.ffmpeg, job, source, target)
            size = target.stat().st_size
            name = delivery.add(target, f"{row['name']}{target.suffix}")
            row |= {"name": name, "state": "done", "after": size}
        return conclude(delivery, [row], INSIDE)
