# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Makes one file smaller, looks closely at the result, and finds out why something did not work."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from veil.addons.compressor.filming import STEPPED_IN, Film, Filmer
from veil.addons.compressor.formats import Encoder, Encoders
from veil.addons.compressor.plan import COPY, MEGABYTE, NO_SOUND, STEPS, Motion, Wishes, motion_of, stronger
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.inputs import InputFile
from veil.core.job import Job
from veil.core.media.animated import AnimatedPictures, Moving
from veil.core.media.animated import Options as MovingOptions
from veil.core.media.ffmpeg import NOT_COMPLETE, ONLY_A_PART, FFmpeg, Info, TooLarge
from veil.core.media.frame_plan import Shape, limit_rate
from veil.core.media.pictures import PictureOptions, ask_for_picture, write_picture
from veil.core.media.work import DAMAGED, Failed, Made, NotNeeded
from veil.core.workers import WorkerPool

SMALL_ALREADY = N("It is small already, so the original stays.")
TOO_SMALL = N("This file could not be made that small. Choose a larger size.")
NO_ENCODER = N("This computer cannot write this format at the moment, so every video would fail.")
WRONG_SOUND = N("The sound of this video does not fit into the new file.")

Tell = Callable[[float], None]


class Maker:
    def __init__(self, ffmpeg: FFmpeg, encoders: Encoders, filmer: Filmer, pictures: WorkerPool, animated: AnimatedPictures) -> None:  # fmt: skip
        self._ffmpeg, self._encoders, self._filmer = ffmpeg, encoders, filmer
        self._pictures, self._animated = pictures, animated

    def make(self, job: Job, file: InputFile, folder: Path, wishes: Wishes, limit: int, tell: Tell) -> Made:
        """Write a file with up to ``limit`` bytes into ``folder``, or say why there is none. It was looked at."""
        target = wishes.target * MEGABYTE
        if target:
            if file.size <= target:
                raise NotNeeded(SMALL_ALREADY)
            limit = min(limit, target)
        if file.kind != "image":
            return self._film(job, file, folder, wishes, limit, tell)
        try:
            found = self._animated.look(file.path, job) if self._animated.can_move(file.name) else None
            if found:
                return self._make_moving(job, file, found, folder, wishes, limit, tell)
            return self._still(job, file, folder, wishes, limit)
        except Failed:
            raise
        except Problem as exc:
            raise Failed(str(exc), DAMAGED) from exc

    # --- Videos and sound ---

    def _film(self, job: Job, file: InputFile, folder: Path, wishes: Wishes, limit: int, tell: Tell) -> Made:
        try:
            info = self._ffmpeg.look_at(file.path, job)
        except Problem as exc:
            raise Failed(str(exc), DAMAGED) from exc
        try:
            film = self._write(job, file, info, folder, wishes, limit, tell)
        except TooLarge:
            if wishes.target:
                raise Failed(TOO_SMALL, "target", "size") from None
            raise NotNeeded(SMALL_ALREADY, stronger(wishes)) from None
        return Made(film.path, film.path.suffix, t(film.note) if film.note else "")

    def _write(self, job: Job, file: InputFile, info: Info, folder: Path, wishes: Wishes, limit: int, tell: Tell) -> Film:  # fmt: skip
        target = min(limit, wishes.target * MEGABYTE)
        before = job.size
        try:
            film = self._filmer.write(job, file.path, info, folder / "result", wishes, tell, limit=limit, target=target)  # fmt: skip
        except Problem as exc:
            job.check()
            raise self._why(file, info, wishes, exc) from exc
        try:
            self._ffmpeg.check_copy(
                job, film.path, file.path, info, sound=wishes.sound != NO_SOUND and not target
            )
        except Problem as exc:
            job.check()
            if film.encoder is None or not film.encoder.family:
                raise Failed(str(exc), DAMAGED if str(exc) == t(ONLY_A_PART) else "result", "" if str(exc) == t(ONLY_A_PART) else "again") from exc  # fmt: skip
            # Some graphics cards write something else than a video, and do not say so.
            self._encoders.distrust(film.encoder)
            film.path.unlink(missing_ok=True)
            job.forget_bytes(job.size - before)
            again = self._write(job, file, info, folder, replace(wishes, graphics=False), limit, tell)
            return replace(again, note=STEPPED_IN)
        return film

    def _why(self, file: InputFile, info: Info, wishes: Wishes, problem: Problem) -> Failed:
        """FFmpeg only says that something went wrong. So try out what could be the reason."""
        if info.picture is not None:
            if not self._encoders.works(Encoder(wishes.codec)):
                return Failed(
                    t(NO_ENCODER), "encoder", "format" if wishes.codec != "h264" else "", always=True
                )
            if not self._ffmpeg.has_picture(file.path, info.duration / 2):
                return Failed(str(problem), DAMAGED)
            if wishes.sound == COPY and info.sound:
                return Failed(t(WRONG_SOUND), "sound", "sound")
        return Failed(str(problem), "work", "again")

    # --- Pictures ---

    def _still(self, job: Job, file: InputFile, folder: Path, wishes: Wishes, limit: int) -> Made:
        data = self.picture(file, wishes, job)
        if len(data) > limit:
            if wishes.target:
                raise Failed(TOO_SMALL, "target", "size")
            raise NotNeeded(SMALL_ALREADY, stronger(wishes))
        path = folder / "result"
        job.check(len(data))
        path.write_bytes(data)
        try:
            ask_for_picture(self._pictures, {"path": str(path), "edge": 64, "square": True}, job)
        except Problem as exc:
            raise Failed(t(NOT_COMPLETE), "result", "again") from exc
        return Made(path, _picture_ending(data))

    def picture(self, file: InputFile, wishes: Wishes, job: Job | None = None) -> bytes:
        """If nothing else was chosen: JPG for photos, WebP for everything that may be see-through."""
        ending = Path(file.name).suffix.lower()
        photo = ending in {".jpg", ".jpeg", ".heic", ".heif", ".bmp"}
        return write_picture(
            self._pictures, file.path,
            PictureOptions(
                ("jpg" if photo else "webp") if wishes.picture == "auto" else wishes.picture,
                wishes.picture_quality, wishes.edge, keep_details=wishes.details, limit=wishes.target * MEGABYTE,
            ),
            job,
        )  # fmt: skip

    # --- Pictures that move ---

    def _make_moving(self, job: Job, file: InputFile, found: Moving, folder: Path, wishes: Wishes, limit: int,
                     tell: Callable[[float], None]) -> Made:  # fmt: skip
        """A GIF stays a GIF, because it is often wanted where nothing else moves. The others become WebP."""
        if not wishes.target:
            try:
                return self._write_moving(job, file, found, folder, motion_of(wishes), limit, tell)
            except TooLarge:
                raise NotNeeded(SMALL_ALREADY, stronger(wishes)) from None
        # What is much too large anyway is not tried out.
        steps = [step for step in STEPS[:-1] if step.guess(found) < 4 * limit]
        for step in (*steps, STEPS[-1]):
            try:
                return self._write_moving(job, file, found, folder, step, limit, tell)
            except TooLarge:
                continue
        raise Failed(TOO_SMALL, "target", "size")

    def _write_moving(self, job: Job, file: InputFile, found: Moving, folder: Path, motion: Motion, limit: int,
                      tell: Callable[[float], None]) -> Made:  # fmt: skip
        plan = limit_rate(found.plan(), motion.shortest)
        plan = replace(plan, shape=Shape(edge=motion.longer_side(found)))
        chosen = MovingOptions(
            "gif" if found.kind == "gif" else "webp", quality=motion.quality, colours=motion.colours,
            dither=motion.dither, limit=limit,
        )  # fmt: skip
        result = self._animated.write(job, [file.path], plan, chosen, folder, tell=tell)
        job.check(result.stat().st_size)
        made = self._animated.look(result, job)
        if made is None or made.length < found.length * 0.9 - 100:
            raise Failed(t(NOT_COMPLETE), "result", "again")
        return Made(result, result.suffix)


def _picture_ending(data: bytes) -> str:
    if data[4:8] == b"ftyp":
        return ".avif"
    return ".jpg" if data.startswith(b"\xff\xd8") else ".webp"
