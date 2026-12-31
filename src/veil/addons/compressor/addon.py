# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Makes videos, pictures and sound smaller. The originals stay as they are."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

from veil.addons.compressor.about import AboutCompressor
from veil.addons.compressor.checking import PART, PLACES, SHORT, Checker
from veil.addons.compressor.filming import Filmer
from veil.addons.compressor.formats import Encoders, crf
from veil.addons.compressor.plan import (
    BEST,
    CODECS,
    MAX_RATE,
    MAX_SIDE,
    MAX_TARGET,
    MEGABYTE,
    MIN_SIDE,
    MIN_TARGET,
    PICTURES,
    PRESETS,
    SOUND_BITS,
    SOUNDS,
    STEPS,
    WORST,
    Motion,
    Wishes,
    guess,
    motion_of,
    own_wishes,
    plan_target,
)
from veil.core.contract import Addon, AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.inputs import InputFile
from veil.core.job import Job, JobHandler
from veil.core.media.animated import AnimatedPictures, Moving
from veil.core.media.animated import Options as MovingOptions
from veil.core.media.ffmpeg import FFmpeg, TooLarge
from veil.core.media.frame_plan import Shape, limit_rate
from veil.core.media.pictures import PictureOptions, picture_workers, write_picture
from veil.core.media.work import FileTool, Made, NotNeeded, check_folder
from veil.core.routes import Call, Reply, Route
from veil.security.files import private_folder

KINDS = ("image", "video", "audio")
WORTH_IT = 0.97  # A result must save at least three per cent.
SMALL_ALREADY = N("It is small already, so the original stays.")
TOO_SMALL = N("This file could not be made that small. Choose a larger size.")
SAMPLES = 4  # Pictures that are tried out for an estimate.


class CompressorAddon(AboutCompressor, Addon):
    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        self.ffmpeg = FFmpeg(context)
        self.pictures = picture_workers(2)
        self.animated = AnimatedPictures(self.ffmpeg)
        self.encoders = Encoders(self.ffmpeg, private_folder(context.cache) / "encoders.json")
        self.filmer = Filmer(self.ffmpeg, self.encoders)
        self.checker = Checker(context, self.ffmpeg, self.filmer)
        self.tool = FileTool(context, "compress", N("Compressing {what}"), "Compressed", KINDS, self._make)

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "ways", self.ways),
            Route("POST", "estimate", self.estimate),
            Route("POST", "start", self.start),
            Route("POST", "check", self.check_quality),
        )

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {self.tool.kind: self.tool.handler(), "check": self.checker.handler()}

    def close(self) -> None:
        self.pictures.close()
        self.animated.close()

    # --- Requests ---

    def ways(self, call: Call) -> Reply:
        """Say which formats this computer can write, and for which ones its graphics card can help."""
        numbers = {codec: [crf(codec, quality) for quality in range(BEST, WORST + 1)] for codec in CODECS}
        ready = self.ffmpeg.ready
        return {
            "formats": self.encoders.formats() if ready else list(CODECS),
            "graphics": sorted(self.encoders.cards()) if ready else [],
            "best": BEST,
            "crf": numbers,
        }

    @staticmethod
    def _wishes(call: Call) -> Wishes:
        """Read what somebody chose. A preset is complete, and everything else that was sent changes it."""
        preset, target = call.text("preset", 20), call.number("target", 0)
        details = call.data.get("details") is not False
        by_size = preset == "target" or (preset == "custom" and target != 0)
        if by_size and not MIN_TARGET <= target <= MAX_TARGET:
            raise Problem(
                t("Choose a size between {least} and {most} MB.", least=MIN_TARGET, most=MAX_TARGET)
            )
        if preset in PRESETS:
            return replace(PRESETS[preset], details=details, target=target if by_size else 0)
        if preset != "custom":
            raise Problem("Choose how small the files should become.")
        quality, side, rate = (
            call.number("quality", 25),
            call.number("short_side", 0),
            call.number("max_rate", 0),
        )
        codec, sound, picture = (call.text(name, 8) for name in ("codec", "sound", "picture"))
        if (
            not BEST <= quality <= WORST
            or codec not in CODECS
            or sound not in SOUNDS
            or picture not in PICTURES
        ):
            raise Problem("Choose how small the files should become.")
        if side and not MIN_SIDE <= side <= MAX_SIDE:
            raise Problem(t("Choose a height between {least} and {most}.", least=MIN_SIDE, most=MAX_SIDE))
        if not 0 <= rate <= MAX_RATE:
            raise Problem(t("Choose at most {most} pictures per second.", most=MAX_RATE))
        return own_wishes(
            quality, side, target=target, details=details, codec=codec, max_rate=rate, sound=sound,
            sound_bits=SOUND_BITS.get(sound, 128_000), graphics=call.data.get("graphics") is True, picture=picture,
        )  # fmt: skip

    def _check_format(self, wishes: Wishes) -> Wishes:
        """Every preset has to work with every FFmpeg. What somebody chose by hand is not changed in silence."""
        if wishes.codec in self.encoders.formats():
            return wishes
        if wishes.preset == "custom":
            raise Problem(
                "Your FFmpeg cannot write this format. Choose another one, or install FFmpeg again."
            )
        return replace(wishes, codec="h264")

    def estimate(self, call: Call) -> Reply:
        """Guess the size of the results. Large batches are tried out in part."""
        files = self.context.inputs.open_all(call.data.get("files"), KINDS)
        wishes = self._wishes(call)
        guesses, problems = self._guess(files, wishes)
        return {"before": sum(file.size for file in files), "after": guesses, "problems": problems[:3]}

    def _guess(self, files: list[InputFile], wishes: Wishes) -> tuple[int, list[str]]:
        problems: list[str] = []
        target = wishes.target * MEGABYTE

        def one(file: InputFile) -> int | None:
            try:
                if file.kind == "image":
                    if found := self.animated.moves(file.path, file.name):
                        return min(file.size, target or motion_of(wishes).guess(found))
                    return min(file.size, len(self._picture(file, wishes)))
                info = self.ffmpeg.look_at(file.path)
                if target:
                    if target < file.size:
                        plan_target(info, target, wishes)
                    return min(file.size, target)
                return guess(info, wishes)
            except Problem as exc:
                problems.append(f"{file.name}: {exc}")
                return None

        pictures = [file for file in files if file.kind == "image"]
        films = [file for file in files if file.kind != "image"]
        if films and not self.ffmpeg.ready:
            raise Problem("Videos and sound need FFmpeg. Set it up first.")
        step = max(1, len(pictures) // SAMPLES)
        tried = pictures if target else pictures[::step][:SAMPLES]
        if target:
            tried = [file for file in pictures if file.size > target][:SAMPLES]
        with ThreadPoolExecutor(4, "estimate") as pool:
            results = list(pool.map(one, [*tried, *films]))
        after = sum(size for size in results[len(tried) :] if size is not None)
        good = [(file.size, size) for file, size in zip(tried, results, strict=False) if size is not None]
        if target:
            after += sum(min(file.size, target) for file in pictures)
        elif good:
            share = sum(size for _, size in good) / max(1, sum(size for size, _ in good))
            after += int(sum(file.size for file in pictures) * share)
        return after, problems

    def start(self, call: Call) -> Reply:
        wishes = self._wishes(call)
        files = self.context.inputs.open_all(call.data.get("files"), KINDS)
        if any(file.kind != "image" for file in files):
            if not self.ffmpeg.ready:
                raise Problem("Videos and sound need FFmpeg. Set it up first.")
            wishes = self._check_format(wishes)
        # No result is ever larger than its original.
        return {"job": self.tool.submit(call, asdict(wishes), sum(file.size for file in files)).snapshot()}

    def check_quality(self, call: Call) -> Reply:
        """Try the settings with parts of one video, and compare them with the original."""
        file = self.context.inputs.open(call.text("file", 200))
        if file.kind != "video":
            raise Problem("Only videos can be checked.")
        if not self.ffmpeg.ready:
            raise Problem("Videos and sound need FFmpeg. Set it up first.")
        wishes = self._check_format(self._wishes(call))
        full = call.data.get("full") is True
        info = self.ffmpeg.look_at(file.path)
        if wishes.target and info.duration > 0:
            plan_target(info, wishes.target * MEGABYTE, wishes)
        needed = (
            file.size
            if full or info.duration <= SHORT
            else round(file.size * PART * len(PLACES) / info.duration)
        )
        check_folder(self.context, "", needed)
        params = {"file": file.ref, "wishes": asdict(wishes), "full": full}
        title = t("Checking the quality of {what}", what=f"“{file.name}”")
        return {"job": self.context.submit("check", params, title=title, total=1).snapshot()}

    # --- Work ---

    def _make(self, job: Job, file: InputFile, folder: Path, options: dict[str, Any],
              tell: Callable[[float], None]) -> Made:  # fmt: skip
        wishes = Wishes(**options)
        target = wishes.target * MEGABYTE
        limit = int(file.size * WORTH_IT)
        if target:
            if file.size <= target:
                raise NotNeeded(SMALL_ALREADY)
            limit = min(limit, target)
        if file.kind == "image":
            if self.animated.can_move(file.name) and (found := self.animated.look(file.path, job)):
                return self._make_moving(job, file, found, folder, wishes, limit, tell)
            data = self._picture(file, wishes, job)
            if len(data) > limit:
                raise NotNeeded(SMALL_ALREADY)
            path = folder / "result"
            job.check(len(data))
            path.write_bytes(data)
            return Made(path, _picture_ending(data))
        info = self.ffmpeg.look_at(file.path, job)
        try:
            film = self.filmer.write(
                job, file.path, info, folder / "result", wishes, tell, limit=limit, target=min(limit, target)
            )
        except TooLarge:
            if target:
                raise Problem(TOO_SMALL) from None
            raise NotNeeded(SMALL_ALREADY) from None
        self.ffmpeg.check_result(job, film.path, info.duration)
        return Made(film.path, film.path.suffix, t(film.note) if film.note else "")

    def _picture(self, file: InputFile, wishes: Wishes, job: Job | None = None) -> bytes:
        """If nothing else was chosen: JPG for photos, WebP for everything that may be see-through."""
        ending = Path(file.name).suffix.lower()
        photo = ending in {".jpg", ".jpeg", ".heic", ".heif", ".bmp"}
        return write_picture(
            self.pictures, file.path,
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
                raise NotNeeded(SMALL_ALREADY) from None
        # What is much too large anyway is not tried out.
        steps = [step for step in STEPS[:-1] if step.guess(found) < 4 * limit]
        for step in (*steps, STEPS[-1]):
            try:
                return self._write_moving(job, file, found, folder, step, limit, tell)
            except TooLarge:
                continue
        raise Problem(TOO_SMALL)

    def _write_moving(self, job: Job, file: InputFile, found: Moving, folder: Path, motion: Motion, limit: int,
                      tell: Callable[[float], None]) -> Made:  # fmt: skip
        plan = limit_rate(found.plan(), motion.shortest)
        plan = replace(plan, shape=Shape(edge=motion.longer_side(found)))
        chosen = MovingOptions(
            "gif" if found.kind == "gif" else "webp", quality=motion.quality, colours=motion.colours,
            dither=motion.dither, limit=limit,
        )  # fmt: skip
        result = self.animated.write(job, [file.path], plan, chosen, folder, tell=tell)
        job.check(result.stat().st_size)
        return Made(result, result.suffix)


def _picture_ending(data: bytes) -> str:
    if data[4:8] == b"ftyp":
        return ".avif"
    return ".jpg" if data.startswith(b"\xff\xd8") else ".webp"
