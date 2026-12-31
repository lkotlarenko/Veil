# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The addresses and jobs for editing videos."""

from __future__ import annotations

import io
import threading
from collections import Counter, OrderedDict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from veil.addons.editor.film_recipe import FILMS, LONGEST, SOUNDS, Film, clean_film
from veil.addons.editor.films import SAME, Plan, guess, make_film, make_plan, make_still, sources_of
from veil.addons.editor.hearing import heard_file, window
from veil.addons.editor.recipe import number_between
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.inputs import MAX_FILES, InputFile
from veil.core.job import Job, JobHandler
from veil.core.media.ffmpeg import Info, Picture
from veil.core.media.listening import Listening
from veil.core.media.work import (
    MAX_BYTES,
    TIMEOUT,
    Delivery,
    attempt,
    check_folder,
    conclude,
    new_row,
    wanted_download,
)
from veil.core.media_types import type_for_name
from veil.core.routes import Call, FileReply, Reply, Route, StreamReply

KINDS = ("video",)
INSIDE = "Edited"
FRAME_EDGES = (160, 1280)  # For the timeline, and for videos that the browser cannot play.
KEPT_FRAMES = 200
FRAMES_AT_ONCE = 2
WRITTEN = ("srt", "vtt")  # Subtitles next to a finished video.
STILLS = {"jpg": "JPG", "png": "PNG"}
MAX_FILM_BODY = 128 * 1024  # 100 parts.
TRY = "film-try"
_WANTED = ("parts", "format", "side", "together", "quick", "look", "details", "tags")
_HEARD = ("parts", "look")
_SOUND_HELP = {
    "mp3": N("Plays everywhere."),
    "m4a": N("For phones."),
    "opus": N("Small files."),
    "wav": N("Not compressed."),
}


# Files with their beginning, end and speed, and the kind of subtitles. See SpeechDesk.subtitles.
Subtitles = Callable[[Iterable[tuple[InputFile, float, float, float]], str], str]


class FilmDesk:
    def __init__(self, context: AddonContext, subtitles: Subtitles) -> None:
        self.context = context
        self._subtitles = subtitles
        self.ffmpeg = Listening(context)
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
            Route("POST", "films/try", self.try_out, max_body=MAX_FILM_BODY),
            Route("GET", "films/heard", self.heard),
        )

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {
            "film": JobHandler(run=self.run, timeout=TIMEOUT, max_bytes=MAX_BYTES),
            "still": JobHandler(run=self.run_still, timeout=120),
            TRY: JobHandler(run=self.run_try, timeout=300.0, keep=300.0),
        }

    def _file(self, call: Call) -> InputFile:
        return self.context.inputs.open_all([call.text("file", 200)], KINDS)[0]

    def _look(self, file: InputFile, job: Job | None = None) -> tuple[Info, Picture]:
        info = self.ffmpeg.look_at(file.path, job)
        if info.picture is None:
            raise Problem(t("“{name}” has no picture.", name=file.name))
        if not info.duration:
            raise Problem(t("The length of “{name}” is unknown, so it cannot be cut.", name=file.name))
        return info, info.picture

    # --- For the page ---

    def options(self, call: Call) -> Reply:
        films = {"mp4": t("Plays almost everywhere."), "webm": t("For websites. Takes much longer to make.")}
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
            raise Problem(t("Choose up to {most} files at once.", most=MAX_FILES))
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
            "bytes": sum(guess(plan, film)[0] for plan in plans),
            "copied": all(plan.copied for plan in plans),
            "width": plans[0].width, "height": plans[0].height, "files": len(plans),
            "starts": [round(source.part.start, 3) for plan in plans for source in plan.sources],
        }  # fmt: skip

    def start(self, call: Call) -> Reply:
        film = clean_film(call.data)
        plans = self._plans(film)
        folder = call.text("folder", 64)
        check_folder(self.context, folder, sum(guess(plan, film)[1] for plan in plans))
        params = {
            "film": {key: call.data[key] for key in _WANTED if key in call.data},
            "folder": folder,
            "download": wanted_download(call),
        }
        params["subtitles"] = call.text("subtitles", 3)
        if params["subtitles"] not in ("", *WRITTEN):
            raise Problem("Choose a kind of subtitles.")
        first = plans[0].sources[0].file.name
        title = (
            t("Editing “{first}”", first=first)
            if len(film.parts) == 1
            else t("Editing {count} parts", count=len(film.parts))
        )
        return {"job": self.context.submit("film", params, title=title, total=len(plans)).snapshot()}

    def run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        film = clean_film({"details": params.get("details"), **params["film"]})  # Older jobs have it outside.
        delivery = Delivery.open(self.context, job, params["folder"], INSIDE, params.get("download", ""))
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
                delivery.check_room(guess(plan, film)[1])
                made = make_film(self.ffmpeg, job, plan, work, one,
                                 lambda part, number=number: job.progress(done=number, part=part))  # type: ignore[misc]  # fmt: skip
                job.check()
                size = made.stat().st_size
                name = delivery.add(made, f"{name}{made.suffix}")
                note = self._add_subtitles(delivery, plan, work, name, params.get("subtitles", ""))
                row |= {"name": name, "state": "done", "after": size,
                        "note": " ".join(filter(None, (SAME if plan.copied else "", note)))}  # fmt: skip
            rows.append(row)
        return conclude(delivery, rows, INSIDE)

    def _add_subtitles(self, delivery: Delivery, plan: Plan, work: Path, name: str, form: str) -> str:
        """Put subtitles next to a finished video, with the same name, so that players find them."""
        if not form:
            return ""
        parts = [(one.file, one.part.start, one.part.end, one.part.speed) for one in plan.sources]
        text = self._subtitles(parts, form)
        if not text:
            return t("There are no subtitles, because no speech was written down for this video.")
        made = work / f"subtitles.{form}"
        made.write_text(text, encoding="utf-8", newline="\n")
        delivery.add(made, f"{Path(name).stem}.{form}")
        return t("The subtitles are next to it.")

    # --- Hearing the changes of the sound before ---

    def try_out(self, call: Call) -> Reply:
        """Make the sound of a few seconds with all changes. ``at`` is a time of the finished film."""
        given = {key: call.data[key] for key in _HEARD if key in call.data}
        film = clean_film({**given, "format": "wav"})
        at = number_between(call.data.get("at", 0), 0, LONGEST)
        parts = [
            {**call.data["parts"][number], "from": start, "to": end}
            for number, start, end in window([(part.start, part.end, part.speed) for part in film.parts], at)
        ]
        film = clean_film({**given, "parts": parts, "format": "wav"})
        (plan,) = self._plans(film)
        check_folder(self.context, "", guess(plan, film)[1])
        params = {"film": {**given, "parts": parts, "format": "wav"}}
        return {"job": self.context.submit(TRY, params, title="Preparing a few seconds", total=1).snapshot()}

    def run_try(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        film = clean_film(params["film"])
        # A few seconds in the middle neither begin nor end the sound.
        film = replace(film, look=replace(film.look, fade_in=0.0, fade_out=0.0))
        delivery = Delivery.open(self.context, job, "", INSIDE)
        row = new_row()
        with attempt(job, row) as work:
            (plan,) = self._plans(film, job)
            made = make_film(self.ffmpeg, job, plan, work, film, lambda part: job.progress(done=0, part=part))
            delivery.add(made, "heard.wav")
            row["state"] = "done"
        return conclude(delivery, [row], INSIDE)

    def heard(self, call: Call) -> Reply:
        return heard_file(self.context, call, TRY)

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
        params = {
            "part": call.data["part"],
            "format": form,
            "folder": folder,
            "download": wanted_download(call),
        }
        title = t("Saving a picture of “{name}”", name=plan.sources[0].file.name)
        return {"job": self.context.submit("still", params, title=title, total=1).snapshot()}

    def run_still(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        delivery = Delivery.open(self.context, job, params["folder"], INSIDE, params.get("download", ""))
        row = new_row()
        with attempt(job, row) as work:
            (plan,) = self._plans(clean_film({"parts": [params["part"]], "format": "mp4"}), job)
            source = plan.sources[0]
            minutes, seconds = divmod(source.part.start, 60)
            row["name"] = t(
                "{stem} {minutes}m{seconds}s",
                stem=Path(source.file.name).stem,
                minutes=int(minutes),
                seconds=format(seconds, "04.1f"),
            )
            target = work / f"result.{params['format']}"
            make_still(self.ffmpeg, job, source, target)
            size = target.stat().st_size
            name = delivery.add(target, f"{row['name']}{target.suffix}")
            row |= {"name": name, "state": "done", "after": size}
        return conclude(delivery, [row], INSIDE)
