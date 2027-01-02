# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Writes videos and sound as somebody wished. If the graphics card fails, the processor does the work."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from veil.addons.compressor.formats import ENDINGS, KEEPS_SOUND, Encoder, Encoders
from veil.addons.compressor.plan import (
    COPY,
    MEGABYTE,
    NO_SOUND,
    Size,
    TargetPlan,
    Wishes,
    plan_target,
    shrink,
    sound_bits_of,
)
from veil.core.errors import Problem
from veil.core.i18n import N
from veil.core.job import Job
from veil.core.media.encoding import AAC
from veil.core.media.ffmpeg import Cut, FFmpeg, Info, Picture, TooLarge
from veil.core.media.metadata import source_options

ATTEMPTS = 3
STEPPED_IN = N("The graphics card could not write this video, so the processor did it.")

Tell = Callable[[float], None]


@dataclass(frozen=True)
class Film:
    """A finished video or sound, and what wrote it."""

    path: Path
    encoder: Encoder | None
    size: Size | None
    note: str = ""


def slower(picture: Picture, wishes: Wishes) -> list[str]:
    """The filter that leaves out pictures of a video with more of them than wanted."""
    return [f"fps={wishes.max_rate}"] if wishes.max_rate and picture.rate > wishes.max_rate + 0.01 else []


def picture_of(info: Info) -> Picture:
    if info.picture is None:
        raise Problem("Only videos can be checked.")
    return info.picture


class Filmer:
    def __init__(self, ffmpeg: FFmpeg, encoders: Encoders) -> None:
        self._ffmpeg = ffmpeg
        self._encoders = encoders

    def write(self, job: Job, source: Path | Cut, info: Info, stem: Path, wishes: Wishes, tell: Tell,
              limit: int = 0, target: int = 0) -> Film:  # fmt: skip
        """Write ``source`` next to ``stem``. ``target`` is the wanted size in bytes, also of a part. May raise TooLarge."""
        duration = source.length if isinstance(source, Cut) else info.duration
        if info.picture is None:
            return self._write_sound(job, source, info, stem, wishes, tell, limit)
        encoder = self._encoders.choose(wishes.codec, wishes.graphics)
        path = stem.with_suffix(ENDINGS[wishes.codec])
        plan = plan_target(info, target, wishes) if target else None
        written = job.size
        try:
            size = self._write_film(job, source, info, path, wishes, encoder, plan, duration, tell, limit)
            return Film(path, encoder, size)
        except Problem:
            if not encoder.family:
                raise
        job.check()
        path.unlink(missing_ok=True)
        job.forget_bytes(job.size - written)
        plain = Encoder(wishes.codec)
        size = self._write_film(job, source, info, path, wishes, plain, plan, duration, tell, limit)
        self._encoders.distrust(encoder)  # The video itself is fine.
        return Film(path, plain, size, STEPPED_IN)

    def reference(self, info: Info, wishes: Wishes) -> list[str]:
        """The filters that the original gets as well before it is compared with a result."""
        return [*slower(picture_of(info), wishes), *self._ffmpeg.normal_colours(info)]

    # --- Options ---

    def _picture(self, info: Info, wishes: Wishes, encoder: Encoder, size: Size) -> list[str]:
        steps = [*self.reference(info, wishes), f"scale={size.width}:{size.height}:flags=lanczos", "setsar=1",
                 encoder.colours()]  # fmt: skip
        return [*encoder.before(), "-map", "0:V:0", "-vf", ",".join(steps)]

    @staticmethod
    def _sound(info: Info, wishes: Wishes, ending: str, bits: int) -> list[str]:
        if not info.sound or (info.picture and wishes.sound == NO_SOUND) or not bits:
            return ["-an"]
        if info.picture and wishes.sound == COPY and info.sound in KEEPS_SOUND[ending]:
            return ["-map", "0:a:0", "-c:a", "copy"]
        opus = ending in {".webm", ".opus"} or wishes.sound == "opus"
        most = 192_000 if wishes.sound == COPY else wishes.sound_bits
        return [
            "-map",
            "0:a:0",
            *(["-c:a", "libopus"] if opus else AAC),
            "-b:a",
            str(min(bits, most)),
            "-ac",
            "2",
        ]

    @staticmethod
    def _common(wishes: Wishes, threads: str, ending: str, info: Info) -> list[str]:
        quick = ["-movflags", "+faststart"] if ending in {".mp4", ".m4a"} else []
        return [
            "-map_metadata",
            "0" if wishes.details else "-1",
            "-map_chapters",
            "-1",
            "-threads",
            threads,
            # Not every kind of file keeps it in the same place, so it is written anew.
            *(source_options(info.source, ending[1:]) if wishes.details else []),
            *quick,
        ]

    # --- Work ---

    def _write_sound(self, job: Job, source: Path | Cut, info: Info, stem: Path, wishes: Wishes, tell: Tell,
                     limit: int) -> Film:  # fmt: skip
        ending = ".opus" if wishes.sound == "opus" else ".m4a"
        path = stem.with_suffix(ending)
        bits = (
            plan_target(info, wishes.target * MEGABYTE, wishes).sound_bits
            if wishes.target
            else sound_bits_of(info, wishes)
        )
        sound = [
            "-map",
            "0:a:0",
            "-vn",
            *(["-c:a", "libopus"] if ending == ".opus" else AAC),
            "-b:a",
            str(bits),
            "-ac",
            "2",
        ]
        self._ffmpeg.write(job, source, path, [*sound, *self._common(wishes, job.threads(), ending, info)],
                           duration=info.duration, tell=tell, limit=limit)  # fmt: skip
        return Film(path, None, None)

    def _write_film(self, job: Job, source: Path | Cut, info: Info, path: Path, wishes: Wishes, encoder: Encoder,
                    plan: TargetPlan | None, duration: float, tell: Tell, limit: int) -> Size:  # fmt: skip
        threads = job.threads()
        size = encoder.fit(plan.size if plan and plan.size else shrink(picture_of(info), wishes.short_side))
        picture = self._picture(info, wishes, encoder, size)
        sound = self._sound(
            info, wishes, path.suffix, plan.sound_bits if plan else sound_bits_of(info, wishes)
        )
        rest = [*sound, *self._common(wishes, threads, path.suffix, info)]
        if plan is None:
            self._ffmpeg.write(job, source, path, [*picture, *encoder.with_quality(wishes.quality, threads), *rest],
                               duration=duration, tell=tell, limit=limit)  # fmt: skip
            return size
        self._to_size(
            job, source, path, picture, encoder, plan.picture_bits, rest, threads, duration, tell, limit
        )
        return size

    def _to_size(self, job: Job, source: Path | Cut, path: Path, picture: list[str], encoder: Encoder, bits: int,
                 rest: list[str], threads: str, duration: float, tell: Tell, limit: int) -> None:  # fmt: skip
        """Measure the film once, then write it with exactly the bits there are. Try again if it is too large."""
        first = 0.4 if encoder.two_passes else 0.0
        if encoder.two_passes:
            options = [*picture, *encoder.with_bits(bits, threads), *_pass(job, path, encoder, 1, threads)]
            self._ffmpeg.write(job, source, None, [*options, "-an", "-threads", threads], duration=duration,
                               tell=lambda part: tell(part * first))  # fmt: skip
        for _ in range(ATTEMPTS):
            options = [*picture, *encoder.with_bits(bits, threads)]
            if encoder.two_passes:
                options += _pass(job, path, encoder, 2, threads)
            written = job.size
            try:
                self._ffmpeg.write(job, source, path, [*options, *rest], duration=duration,
                                   tell=lambda part: tell(first + part * (1 - first)), limit=limit)  # fmt: skip
                return
            except TooLarge:
                path.unlink(missing_ok=True)
                job.forget_bytes(job.size - written)
                bits = int(bits * 0.88)
        raise TooLarge


def _pass(job: Job, path: Path, encoder: Encoder, number: int, threads: str) -> list[str]:
    """The options for the first or second look at a video. The measurements lie next to the result."""
    log = path.with_name("measurements")
    if encoder.name == "libx265":
        # x265 splits its options at colons, and the paths of Windows have one. FFmpeg works inside the folder of the job.
        inside = log.relative_to(job.folder).as_posix()
        return ["-x265-params", f"log-level=error:pools={threads}:pass={number}:stats={inside}"]
    return ["-pass", str(number), "-passlogfile", str(log)]
