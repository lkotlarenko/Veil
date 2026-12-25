# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Makes edited sounds from their recipe with FFmpeg.

First every part is written out without compression, with edges that do not click. Then the parts are put
after each other, cleaned and changed. Loudness and fades come last, because only then it is known how long
and how loud the whole sound is. So only one file is open at a time, and nothing is kept in memory.

A single part without any change is only copied. That is quick and loses nothing.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from veil.addons.editor.cleaning import LOSSLESS, Tell, drop, improve
from veil.addons.editor.sound_recipe import Look, Piece, Song
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.inputs import InputFile
from veil.core.jobs import Job
from veil.core.media.encoding import SOUND, SOUND_BITS
from veil.core.media.ffmpeg import Cut, Info
from veil.core.media.listening import Listening
from veil.core.media.metadata import metadata_options

COPIED = N("Only cut. The sound is exactly as before.")
RATES = (44100, 48000, 96000)  # Others become 48000.
EDGE = 0.004  # Seconds. A cut in the middle of a wave would click.
WAVE_RATE = 8000
WAVE_STEP = 0.02  # Seconds for each point of the picture of a sound.
MOST_POINTS = 720_000  # Four hours. Longer sounds have fewer points for each second.
QUIET = -64.0  # Decibels. The lowest point.
_COPY = {"mp3": "mp3", "m4a": "aac", "opus": "opus"}  # FLAC would keep telling its old length.


@dataclass(frozen=True)
class Source:
    piece: Piece
    file: InputFile
    info: Info


@dataclass(frozen=True)
class Plan:
    sources: tuple[Source, ...]
    look: Look
    form: str
    rate: int
    channels: int
    deep: bool  # 24 bits instead of 16, where nothing is lost.
    copied: bool

    @property
    def length(self) -> float:
        """About how long the result gets."""
        return sum(source.piece.length for source in self.sources) / self.look.speed


def sources_of(song: Song, files: Mapping[str, tuple[InputFile, Info]]) -> list[Source]:
    found = []
    for piece in song.pieces:
        file, info = files[piece.ref]
        end = min(piece.end, info.duration)  # The browser rounds the length differently.
        if end - piece.start < min(0.04, piece.length):
            raise Problem(t("One of the parts lies behind the end of “{name}”.", name=file.name))
        found.append(Source(replace(piece, end=end), file, info))
    return found


def make_plan(song: Song, sources: Sequence[Source]) -> Plan:
    rates = {source.info.sound_rate for source in sources}
    rate = rates.pop() if len(rates) == 1 and rates <= set(RATES) else 48000
    if song.form == "opus" or (song.form in {"mp3", "m4a"} and rate > 48000):
        rate = 48000
    copied = (
        len(sources) == 1 and song.look == Look() and _COPY.get(song.form) == sources[0].info.sound
    )  # fmt: skip
    channels = 1 if song.look.mono or all(source.info.channels == 1 for source in sources) else 2
    deep = any(source.info.deep for source in sources)
    return Plan(tuple(sources), song.look, song.form, rate, channels, deep, copied)


def guess(plan: Plan) -> tuple[int, int]:
    """Return roughly how large the result gets, and how many bytes the work needs on the way."""
    whole = plan.rate * plan.channels * 3  # Bytes for each second without compression, with 24 bits.
    raw = plan.rate * plan.channels * (24 if plan.deep else 16)
    bits = {"wav": raw, "flac": raw * 0.6}.get(plan.form, SOUND_BITS[plan.form])
    result = int(plan.length * bits / 8)
    if plan.copied:
        return result, result
    before = sum(source.piece.length for source in plan.sources)
    return result, int(result + (before * 2 + plan.length) * whole)


def _write_part(ffmpeg: Listening, job: Job, plan: Plan, source: Source, target: Path, tell: Tell) -> None:
    piece = source.piece
    edge = min(EDGE, piece.length / 4)
    # One channel on both sides stays as loud as it is. FFmpeg would make it quieter by itself.
    both = plan.channels == 2 and source.info.channels == 1
    steps = [
        f"aresample={plan.rate}:async=1:first_pts=0",
        "pan=stereo|c0=c0|c1=c0" if both else f"aformat=channel_layouts={'mono' if plan.channels == 1 else 'stereo'}",
        *([f"afade=t=in:d={edge:.4f}"] if piece.start else []),
        *([f"afade=t=out:st={piece.length - edge:.4f}:d={edge:.4f}"] if piece.end < source.info.duration - 0.01 else []),
    ]  # fmt: skip
    options = ["-map", "0:a:0", "-af", ",".join(steps), *LOSSLESS, "-map_metadata", "-1"]
    cut = Cut(source.file.path, piece.start, piece.length)
    ffmpeg.write(job, cut, target, options, duration=piece.length, tell=tell)
    # Not compressed, so the size tells the length.
    if target.stat().st_size / (plan.rate * plan.channels * 3) < piece.length * 0.9 - 1:
        raise Problem("Only a part of this file could be read. It may be damaged.")


def _details(ffmpeg: Listening, job: Job, song: Song, source: Source, number: int) -> list[str]:
    """What the file says about itself. ``number`` is the input with the original."""
    tags = ffmpeg.about(source.file.path, job)["raw"] if song.details.keep else {}
    return metadata_options(song.details, song.form, number, tags=tags)


def make_song(ffmpeg: Listening, job: Job, song: Song, plan: Plan, folder: Path, tell: Tell) -> Path:
    """Write the sound into ``folder`` and return it."""
    target = folder / f"result.{plan.form}"
    first = plan.sources[0]
    start = ["-movflags", "+faststart"] if plan.form == "m4a" else []
    if plan.copied:
        cut = Cut(first.file.path, first.piece.start, first.piece.length)
        ffmpeg.write(job, cut, target, ["-map", "0:a:0", "-c:a", "copy", *start, *_details(ffmpeg, job, song, first, 0)],
                     duration=plan.length, tell=tell)  # fmt: skip
        ffmpeg.check_result(job, target, plan.length)
        return target
    parts, done, whole = [], 0.0, sum(source.piece.length for source in plan.sources)
    for number, source in enumerate(plan.sources, 1):
        part, share = folder / f"part-{number:03}.mkv", source.piece.length / whole * 0.4
        _write_part(ffmpeg, job, plan, source, part,
                    lambda now, done=done, share=share: tell(done + now * share))  # type: ignore[misc]  # fmt: skip
        parts.append(part)
        done += share
    middle = folder / "middle.mkv"
    ffmpeg.join(job, parts, middle, ["-map", "0:a:0", "-c:a", "copy"], duration=whole,
                tell=lambda now: tell(0.4 + now * 0.05))  # fmt: skip
    for part in parts:
        drop(job, part)
    middle, length, steps = improve(
        ffmpeg, job, middle, plan.look, plan.rate, plan.length, lambda now: tell(0.45 + now * 0.35)
    )
    coding = [*SOUND[plan.form]]
    if "-ac" in coding:
        coding[coding.index("-ac") + 1] = str(plan.channels)
    if plan.form == "flac":
        coding += ["-sample_fmt", "s32" if plan.deep else "s16"]
    elif plan.form == "wav" and plan.deep:
        coding = LOSSLESS
    ffmpeg.write(
        job, [middle, first.file.path] if song.details.keep else middle, target,
        ["-map", "0:a:0", *(["-af", ",".join(steps)] if steps else []), "-ar", str(plan.rate), *coding, *start,
         *_details(ffmpeg, job, song, first, 1)],
        duration=length, tell=lambda now: tell(0.8 + now * 0.2),
    )  # fmt: skip
    drop(job, middle)
    ffmpeg.check_result(job, target, length)
    return target
