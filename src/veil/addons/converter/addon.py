# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Changes the format of videos, sound and pictures. The originals stay as they are."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from veil.addons.converter.about import AboutConverter
from veil.addons.converter.formats import (
    BY_KIND,
    COLOURS,
    EDGES,
    FROM_FILM,
    MOVING,
    ONLY_FIRST,
    RATES,
    STILL,
    Motion,
    describe,
    film_options,
    format_for_moving,
    guess,
    guess_moving,
)
from veil.core.contract import Addon, AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.inputs import InputFile
from veil.core.job import Job, JobHandler
from veil.core.media.animated import DITHERS, FILM_LENGTH, OUTPUTS, AnimatedPictures, Options
from veil.core.media.ffmpeg import FFmpeg
from veil.core.media.frame_plan import Shape, limit_rate
from veil.core.media.metadata import source_options
from veil.core.media.pictures import PICTURE_FORMATS, PictureOptions, picture_workers, write_picture
from veil.core.media.work import FileTool, Made
from veil.core.routes import Call, Reply, Route

KINDS = ("image", "video", "audio")
FILM_EDGE, FILM_RATE = 480, 15  # A film as a moving picture gets very large without a limit.
FFMPEG_NEEDED = N("Videos and sound need FFmpeg. Set it up first.")


class ConverterAddon(AboutConverter, Addon):
    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        self.ffmpeg = FFmpeg(context)
        self.pictures = picture_workers(2)
        self.animated = AnimatedPictures(self.ffmpeg)
        self.tool = FileTool(
            context, "convert", N("Converting {what}"), "Converted", KINDS, self._make, resume=True
        )

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "formats", self.formats),
            Route("POST", "look", self.look),
            Route("POST", "start", self.start),
        )

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {self.tool.kind: self.tool.handler()}

    def close(self) -> None:
        self.pictures.close()
        self.animated.close()

    def formats(self, call: Call) -> Reply:
        return {
            "formats": {kind: [describe(kind, name) for name in names] for kind, names in BY_KIND.items()},
            "edges": EDGES, "rates": RATES, "colours": COLOURS, "film": {"edge": FILM_EDGE, "rate": FILM_RATE, "seconds": int(FILM_LENGTH)},
        }  # fmt: skip

    def look(self, call: Call) -> Reply:
        """Tell which of the chosen pictures move."""
        files = self.context.inputs.open_all(call.data.get("files"), KINDS)
        moving = [
            file.ref for file in files if file.kind == "image" and self.animated.moves(file.path, file.name)
        ]
        return {"moving": moving}

    def start(self, call: Call) -> Reply:
        files = self.context.inputs.open_all(call.data.get("files"), KINDS)
        chosen = call.data.get("formats")
        if not isinstance(chosen, dict):
            raise Problem("Choose a format.")
        moving = {file.ref: found for file in files if file.kind == "image" and (found := self.animated.moves(file.path, file.name))}  # fmt: skip
        formats: dict[str, str] = {}
        for kind in {MOVING if file.ref in moving else file.kind for file in files}:
            formats[kind] = format_for_moving(chosen) if kind == MOVING else str(chosen.get(kind))
            if formats[kind] not in BY_KIND[kind]:
                raise Problem("Choose a format.")
        motion = {kind: vars(self._motion(call, kind)) for kind in (MOVING, "video")}
        needed = 0
        for file in files:
            if found := moving.get(file.ref):
                if (
                    formats[MOVING] in OUTPUTS
                    and OUTPUTS[formats[MOVING]].needs_ffmpeg
                    and not self.ffmpeg.ready
                ):
                    raise Problem(FFMPEG_NEEDED)
                needed += guess_moving(found, formats[MOVING], Motion(**motion[MOVING]))
                continue
            if file.kind == "image":
                needed += file.size * 2
                continue
            if not self.ffmpeg.ready:
                raise Problem(FFMPEG_NEEDED)
            try:
                needed += guess(self.ffmpeg.look_at(file.path), formats[file.kind])
            except Problem:
                continue  # The job explains which file is damaged.
        options = {"formats": formats, "motion": motion, "details": call.data.get("details") is not False}
        return {"job": self.tool.submit(call, options, needed).snapshot()}

    @staticmethod
    def _motion(call: Call, kind: str) -> Motion:
        """What somebody chose for results that move. Everything may be missing."""
        usual = Motion(FILM_EDGE, FILM_RATE) if kind == "video" else Motion()
        choices = call.data.get("motion")
        chosen = choices.get(kind) if isinstance(choices, dict) else None
        if chosen is None:
            return usual
        if not isinstance(chosen, dict):
            raise Problem("Choose a size.")
        motion = Motion(
            chosen.get("edge", usual.edge), chosen.get("rate", usual.rate),
            chosen.get("colours", usual.colours), chosen.get("dither", usual.dither),
        )  # fmt: skip
        numbers = ((motion.edge, EDGES), (motion.rate, RATES), (motion.colours, COLOURS))
        if any(type(value) is not int or value not in known for value, known in numbers):
            raise Problem("Choose one of the sizes and speeds.")
        if not isinstance(motion.dither, str) or motion.dither not in DITHERS:
            raise Problem("Choose the dithering.")
        return motion

    def _make(self, job: Job, file: InputFile, folder: Path, options: dict[str, Any],
              tell: Callable[[float], None]) -> Made:  # fmt: skip
        if file.kind == "image":
            found = self.animated.look(file.path, job) if self.animated.can_move(file.name) else None
            if found:
                return self._make_moving(job, file, folder, options, tell)
            return self._write_picture(job, file, folder, options["formats"].get(file.kind, "jpg"), options)
        name = options["formats"][file.kind]
        if file.kind == "video" and name in FROM_FILM:
            return self._film_to_moving(job, file, folder, name, Motion(**options["motion"]["video"]), tell)
        path = folder / f"result.{name}"
        info = self.ffmpeg.look_at(file.path, job)
        command, note = film_options(job, self.ffmpeg, info, name)
        details = ["-map_metadata", "0" if options["details"] else "-1"]
        if options["details"]:
            details += source_options(info.source, name)
        self.ffmpeg.write(job, file.path, path, [*command, *details], duration=info.duration, tell=tell)
        self.ffmpeg.check_result(job, path, info.duration)
        return Made(path, path.suffix, note)

    def _write_picture(self, job: Job, file: InputFile, folder: Path, name: str, options: dict[str, Any]) -> Made:  # fmt: skip
        data = write_picture(
            self.pictures,
            file.path,
            PictureOptions(name, PICTURE_FORMATS[name].quality, keep_details=options["details"]),
            job,
        )
        return self._keep(job, folder, data, name)

    @staticmethod
    def _keep(job: Job, folder: Path, data: bytes, name: str, note: str = "") -> Made:
        job.check(len(data))
        path = folder / f"result.{name}"
        path.write_bytes(data)
        return Made(path, path.suffix, note)

    # --- Pictures that move ---

    def _make_moving(self, job: Job, file: InputFile, folder: Path, options: dict[str, Any],
                     tell: Callable[[float], None]) -> Made:  # fmt: skip
        """Moving pictures stay moving. If somebody chose a format that cannot, the result says so."""
        name = options["formats"].get(MOVING) or format_for_moving(options["formats"])
        if name in STILL:
            return self._keep(
                job, folder, self.animated.frame(file.path, form=name, job=job), name, ONLY_FIRST
            )
        return self._write_moving(job, file.path, folder, name, Motion(**options["motion"][MOVING]), tell)

    def _film_to_moving(self, job: Job, file: InputFile, folder: Path, name: str, motion: Motion,
                        tell: Callable[[float], None]) -> Made:  # fmt: skip
        info = self.ffmpeg.look_at(file.path, job)
        edge = motion.edge or (max(info.picture.width, info.picture.height) if info.picture else 0)
        reel = self.animated.film_reel(job, file.path, folder, edge=edge, rate=motion.rate or 30, tell=lambda part: tell(part * 0.4))  # fmt: skip
        try:
            made = self._write_moving(job, reel, folder, name, motion, lambda part: tell(0.4 + part * 0.6))
        finally:
            reel.unlink(missing_ok=True)
        if info.duration > FILM_LENGTH + 0.5:
            return Made(made.path, made.ending, t("Only the first {film_length} seconds were used. Cut the video first to choose another part.", film_length=format(FILM_LENGTH, '.0f')))  # fmt: skip
        return made

    def _write_moving(self, job: Job, path: Path, folder: Path, name: str, motion: Motion,
                      tell: Callable[[float], None]) -> Made:  # fmt: skip
        found = self.animated.look(path, job)
        if found is None:
            raise Problem("This video is too short to become a moving picture.")
        plan = replace(found.plan(), shape=Shape(edge=motion.edge))
        if motion.rate:
            plan = limit_rate(plan, 1000 // motion.rate)
        chosen = Options(name, colours=motion.colours, dither=motion.dither)
        result = self.animated.write(job, [path], plan, chosen, folder, tell=tell)
        job.check(result.stat().st_size)
        return Made(result, result.suffix)
