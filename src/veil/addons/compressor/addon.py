# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Makes videos, pictures and sound smaller. The originals stay as they are."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from veil.addons.compressor.plan import (
    MAX_TARGET,
    MEGABYTE,
    MIN_TARGET,
    PRESETS,
    guess,
    plan_target,
    shrink,
)
from veil.core.contract import Accepts, Addon, AddonContext, Call, Capabilities, Reply, Route
from veil.core.errors import Problem
from veil.core.inputs import InputFile
from veil.core.jobs import Job, JobHandler
from veil.core.media.ffmpeg import FFmpeg, Info, TooLarge, threads
from veil.core.media.pictures import PictureOptions, picture_workers, write_picture
from veil.core.media.work import FileTool, Made, NotNeeded

KINDS = ("image", "video", "audio")
WORTH_IT = 0.97  # A result must save at least three per cent.
SMALL_ALREADY = "It is small already, so the original stays."
ATTEMPTS = 3
SAMPLES = 4  # Pictures that are tried out for an estimate.


class CompressorAddon(Addon):
    id = "compressor"
    name = "Compressor"
    description = "Make videos, pictures and sound smaller for sharing."
    icon = "shrink"
    category = "media-tools"
    accepts = Accepts("Make smaller", KINDS)
    capabilities = Capabilities(
        input_files=True, shared_folders=True, required_binaries=("ffmpeg", "ffprobe")
    )

    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        self.ffmpeg = FFmpeg(context)
        self.pictures = picture_workers(2)
        self.tool = FileTool(context, "compress", "Compressing", "Compressed", KINDS, self._make)

    @property
    def routes(self) -> Sequence[Route]:
        return Route("POST", "estimate", self.estimate), Route("POST", "start", self.start)

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {self.tool.kind: self.tool.handler()}

    def close(self) -> None:
        self.pictures.close()

    # --- Requests ---

    @staticmethod
    def _options(call: Call) -> dict[str, Any]:
        preset, target = call.text("preset", 20), call.number("target", 0)
        if preset == "target":
            if not MIN_TARGET <= target <= MAX_TARGET:
                raise Problem(f"Choose a size between {MIN_TARGET} and {MAX_TARGET} MB.")
        elif preset not in PRESETS:
            raise Problem("Choose how small the files should become.")
        return {"preset": preset, "target": target, "details": call.data.get("details") is not False}

    def estimate(self, call: Call) -> Reply:
        """Guess the size of the results. Large batches are tried out in part."""
        files = self.context.inputs.open_all(call.data.get("files"), KINDS)
        options = self._options(call)
        guesses, problems = self._guess(files, options)
        return {"before": sum(file.size for file in files), "after": guesses, "problems": problems[:3]}

    def _guess(self, files: list[InputFile], options: dict[str, Any]) -> tuple[int, list[str]]:
        problems: list[str] = []
        target = options["target"] * MEGABYTE if options["preset"] == "target" else 0

        def one(file: InputFile) -> int | None:
            try:
                if file.kind == "image":
                    return min(file.size, len(self._picture(file, options)))
                info = self.ffmpeg.look_at(file.path)
                if target:
                    if target < file.size:
                        plan_target(info, target)
                    return min(file.size, target)
                return guess(info, PRESETS[options["preset"]])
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
        options = self._options(call)
        files = self.context.inputs.open_all(call.data.get("files"), KINDS)
        if any(file.kind != "image" for file in files) and not self.ffmpeg.ready:
            raise Problem("Videos and sound need FFmpeg. Set it up first.")
        # No result is ever larger than its original.
        return {"job": self.tool.submit(call, options, sum(file.size for file in files)).snapshot()}

    # --- Work ---

    def _make(self, job: Job, file: InputFile, folder: Path, options: dict[str, Any],
              tell: Callable[[float], None]) -> Made:  # fmt: skip
        limit = int(file.size * WORTH_IT)
        if options["preset"] == "target":
            if file.size <= options["target"] * MEGABYTE:
                raise NotNeeded(SMALL_ALREADY)
            limit = min(limit, options["target"] * MEGABYTE)
        if file.kind == "image":
            data = self._picture(file, options, job)
            if len(data) > limit:
                raise NotNeeded(SMALL_ALREADY)
            path = folder / "result"
            job.check(len(data))
            path.write_bytes(data)
            return Made(path, _picture_ending(data))
        info = self.ffmpeg.look_at(file.path, job)
        path = folder / ("result.mp4" if info.picture else "result.m4a")
        try:
            if options["preset"] == "target":
                self._to_target(job, file, info, path, options, limit, tell)
            else:
                self.ffmpeg.write(
                    job, file.path, path, self._film_options(info, options), duration=info.duration, tell=tell,
                    limit=limit,
                )  # fmt: skip
        except TooLarge:
            if options["preset"] == "target":
                raise Problem("This file could not be made that small. Choose a larger size.") from None
            raise NotNeeded(SMALL_ALREADY) from None
        self.ffmpeg.check_result(job, path, info.duration)
        return Made(path, path.suffix)

    def _picture(self, file: InputFile, options: dict[str, Any], job: Job | None = None) -> bytes:
        """JPG for photos, WebP for everything that may be see-through."""
        preset = PRESETS.get(options["preset"], PRESETS["high"])
        ending = Path(file.name).suffix.lower()
        photo = ending in {".jpg", ".jpeg", ".heic", ".heif", ".bmp"}
        return write_picture(
            self.pictures, file.path,
            PictureOptions(
                "jpg" if photo else "webp", preset.quality, preset.edge, keep_details=options["details"],
                limit=options["target"] * MEGABYTE if options["preset"] == "target" else 0,
            ),
            job,
        )  # fmt: skip

    @staticmethod
    def _common(options: dict[str, Any]) -> list[str]:
        return ["-map_metadata", "0" if options["details"] else "-1", "-map_chapters", "-1",
                "-threads", threads(), "-movflags", "+faststart"]  # fmt: skip

    def _film_options(self, info: Info, options: dict[str, Any]) -> list[str]:
        preset = PRESETS[options["preset"]]
        sound = ["-map", "0:a:0?", "-c:a", "aac", "-b:a", str(min(preset.sound_bits, max(info.sound_bits, 32_000))),
                 "-ac", "2"]  # fmt: skip
        if info.picture is None:
            return [*sound, "-vn", *self._common(options)]
        size = shrink(info.picture, preset.short_side)
        return ["-map", "0:V:0", "-c:v", "libx264", "-preset", "medium", "-crf", str(preset.crf),
                "-fpsmax", str(preset.max_rate), *self.ffmpeg.picture_filter(info, size.width, size.height), *sound,
                *self._common(options)]  # fmt: skip

    def _to_target(self, job: Job, file: InputFile, info: Info, path: Path, options: dict[str, Any], limit: int,
                   tell: Callable[[float], None]) -> None:  # fmt: skip
        """Measure the film once, then write it with exactly the bits there are. Try again if it is too large."""
        plan = plan_target(info, limit)
        if plan.size is None:
            sound = ["-map", "0:a:0", "-vn", "-c:a", "aac", "-b:a", str(plan.sound_bits), "-ac", "2"]
            self.ffmpeg.write(job, file.path, path, [*sound, *self._common(options)], duration=info.duration,
                              tell=tell, limit=limit)  # fmt: skip
            return
        bits = plan.picture_bits
        log = str(path.with_name("measurements"))
        for attempt in range(ATTEMPTS):
            film = ["-map", "0:V:0", "-c:v", "libx264", "-preset", "medium", "-b:v", str(bits), "-fpsmax", "30",
                    *self.ffmpeg.picture_filter(info, plan.size.width, plan.size.height), "-passlogfile", log]  # fmt: skip
            if attempt == 0:
                self.ffmpeg.write(job, file.path, None, [*film, "-pass", "1", "-an", "-threads", threads()],
                                  duration=info.duration, tell=lambda part: tell(part * 0.4))  # fmt: skip
            sound = ["-map", "0:a:0?", "-c:a", "aac", "-b:a", str(plan.sound_bits), "-ac", "2"]
            try:
                self.ffmpeg.write(
                    job, file.path, path, [*film, "-pass", "2", *(sound if plan.sound_bits else ["-an"]),
                                           *self._common(options)],
                    duration=info.duration, tell=lambda part: tell(0.4 + part * 0.6), limit=limit,
                )  # fmt: skip
                return
            except TooLarge:
                path.unlink(missing_ok=True)
                bits = int(bits * 0.88)
        raise TooLarge


def _picture_ending(data: bytes) -> str:
    return ".jpg" if data.startswith(b"\xff\xd8") else ".webp"
