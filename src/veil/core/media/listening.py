# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finds out things about a sound that are not written in its file: how loud it is, and where."""

from __future__ import annotations

import json
import math
import re
import secrets
from collections.abc import Callable, Sequence
from pathlib import Path

from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.job import Job
from veil.core.media.ffmpeg import UNREADABLE, Cut, FFmpeg, TooLarge, _open, _Progress
from veil.core.process import ProcessError, ProcessResult
from veil.core.transcription import LONGEST, RATE, SAMPLE, Transcript, check_length

_LOUDNESS = re.compile(rb"\{[^{}]*\"input_i\"[^{}]*\}")
MEASURED = ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")
_LEVEL = "lavfi.astats.Overall.RMS_level"
NO_SPEECH = "no_speech"
NOTHING = -90.0  # Decibels. Quieter than any recording, so it was put there by a computer.
MOST_LEVELS = 1_000_000  # More than a day.


def _on_time(rate: int) -> str:
    """Let plain samples begin with the file. Without this, sound that begins after the picture, or has a gap, moves forward:
    samples have no times, so FFmpeg would only write down one after the other."""
    return f"aresample={int(rate)}:async=1:first_pts=0"


class Listening(FFmpeg):
    def _listen(self, job: Job, options: Sequence[str], watch: Callable[[bytes], None]) -> ProcessResult:
        command = ["-hide_banner", "-nostdin", "-nostats", *options]
        try:
            result = self._context.run(
                job, self._program("ffmpeg"), command, timeout=job.handler.timeout, watch=watch
            )
        except ProcessError as exc:
            job.check()
            raise Problem(UNREADABLE) from exc
        job.check()
        return result

    def loudness(
        self, job: Job, path: Path, target: float, tell: Callable[[float], None]
    ) -> dict[str, float] | None:
        """Measure how loud a sound is, as the filter loudnorm wants to know it. Return None for silence."""
        progress = _Progress(job, self.look_at(path, job).duration, tell, 0)
        options = ["-progress", "pipe:1", "-stats_period", "0.5", *_open(path),
                   "-map", "0:a:0", "-af", f"loudnorm=I={target:.1f}:TP=-1.5:LRA=11:print_format=json",
                   "-f", "null", "-"]  # fmt: skip
        result = self._listen(job, options, progress.read)
        found = _LOUDNESS.findall(result.errors)
        if result.code != 0 or not found:
            raise Problem(UNREADABLE)
        try:
            said = json.loads(found[-1])
            values = {name: float(said[name]) for name in MEASURED}
        except (ValueError, KeyError, TypeError) as exc:
            raise Problem(UNREADABLE) from exc
        return values if all(math.isfinite(value) for value in values.values()) else None

    def samples(self, job: Job, path: Path, rate: int, longest: float, take: Callable[[bytes], None]) -> None:
        """Read a sound from its beginning to its end. ``take`` gets it in pieces: one channel, 16 bits, little-endian."""
        options = ["-v", "error", *_open(Cut(path, 0, longest)), "-map", "0:a:0",
                   "-af", _on_time(rate), "-ac", "1", "-c:a", "pcm_s16le", "-f", "s16le", "pipe:1"]  # fmt: skip
        result = self._listen(job, options, take)
        if result.code != 0 and not result.output:
            raise Problem(UNREADABLE)

    def check_speech(self, path: Path, name: str, job: Job | None = None) -> float:
        """Return how long a sound is that shall be written down, or explain why that is not possible."""
        info = self.look_at(path, job)
        if not info.sound:
            raise Problem(t("There is no sound in “{name}”.", name=name))
        check_length(info.duration)
        return info.duration

    def write_down(
        self, job: Job, path: Path, model: str, language: str, *, english: bool = False
    ) -> Transcript:
        """Return what is said in a sound or a video. ``job.progress`` tells which part of it is done.

        The plain samples are in the folder of the job and never stay there.
        """
        transcriber = self._context.transcriber
        transcriber.check(model, language)
        with transcriber.turn(job):
            job.progress(current="Preparing the sound")
            seconds = self.check_speech(path, path.name, job) or LONGEST
            sound, longest = job.folder / f"speech-{secrets.token_hex(8)}.pcm", (LONGEST + 1) * RATE * SAMPLE
            if not job.engine.has_space(min(longest, math.ceil(seconds + 1) * RATE * SAMPLE)):
                raise Problem("There is not enough free disk space.")
            try:
                options = [
                    "-map",
                    "0:a:0",
                    "-af",
                    _on_time(RATE),
                    "-ac",
                    "1",
                    "-c:a",
                    "pcm_s16le",
                    "-f",
                    "s16le",
                ]
                try:
                    self._write(job, _open(path), sound, options, duration=seconds,
                                tell=lambda part: job.progress(part=part * 0.05), limit=longest)  # fmt: skip
                except TooLarge:
                    check_length(LONGEST + 1)
                job.progress(current="Writing down what is said", part=0.05)
                found = transcriber.write_down(job, sound, model, language, lambda part: job.progress(part=0.05 + part * 0.95), english=english)  # fmt: skip
            finally:
                if sound.exists():
                    job.forget_bytes(sound.stat().st_size)
                    sound.unlink()
        if not found.segments:
            raise Problem("Veil heard no speech in this sound.", code=NO_SPEECH)
        return found

    def quiet_level(self, job: Job, path: Path, filters: Sequence[str]) -> float | None:
        """Return how loud the quietest places are, in decibels: what is left when nobody speaks.

        ``filters`` come from Veil's own code and are used before listening.
        """
        levels: list[float] = []
        rest = b""

        def read(chunk: bytes) -> None:
            nonlocal rest
            *lines, rest = (rest + chunk).split(b"\n")
            for line in lines:
                name, _, value = line.strip().partition(b"=")
                if name.decode("ascii", "replace") == _LEVEL and len(levels) < MOST_LEVELS:
                    try:
                        level = float(value)
                    except ValueError:
                        continue
                    if level > NOTHING:
                        levels.append(level)

        steps = [*filters, "asetnsamples=n=4800", "astats=metadata=1:reset=1:measure_perchannel=none:measure_overall=RMS_level",
                 f"ametadata=mode=print:key={_LEVEL}:file=-"]  # fmt: skip
        result = self._listen(
            job,
            ["-v", "error", *_open(path), "-map", "0:a:0", "-af", ",".join(steps), "-f", "null", "-"],
            read,
        )
        if result.code != 0:
            raise Problem(UNREADABLE)
        return sorted(levels)[len(levels) // 20] if levels else None
