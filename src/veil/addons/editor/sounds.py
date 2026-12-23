# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Makes edited sounds from their recipe with FFmpeg.

First every part is written out without compression, with edges that do not click. Then the parts are put
after each other, cleaned and changed. Loudness and fades come last, because only then it is known how long
and how loud the whole sound is. So only one file is open at a time, and nothing is kept in memory.

A single part without any change is only copied. That is quick and loses nothing.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from veil.addons.editor.sound_recipe import BANDS, LOUDNESS, Look, Piece, Song
from veil.core.errors import Problem
from veil.core.inputs import InputFile
from veil.core.jobs import Job
from veil.core.media.encoding import SOUND, SOUND_BITS
from veil.core.media.ffmpeg import Cut, Info
from veil.core.media.listening import Listening

COPIED = "Only cut. The sound is exactly as before."
RATES = (44100, 48000, 96000)  # Others become 48000.
EDGE = 0.004  # Seconds. A cut in the middle of a wave would click.
WAVE_RATE = 8000
WAVE_STEP = 0.02  # Seconds for each point of the picture of a sound.
MOST_POINTS = 720_000  # Four hours. Longer sounds have fewer points for each second.
QUIET = -64.0  # Decibels. The lowest point.
_PLAIN = ["-c:a", "pcm_s24le"]
_COPY = {"mp3": "mp3", "m4a": "aac", "opus": "opus"}  # FLAC would keep telling its old length.
_WIDTH = 1.1  # Of a band. The page uses the same formula, see sound-player.js.
Tell = Callable[[float], None]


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
            raise Problem(f"One of the parts lies behind the end of “{file.name}”.")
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


def _tempo(look: Look, rate: int) -> list[str]:
    if look.speed == 1:
        return []
    if look.tape:
        return [f"asetrate={round(rate * look.speed)}", f"aresample={rate}"]
    steps, speed = [], look.speed
    while speed > 2.0 or speed < 0.5:
        step = 2.0 if speed > 2.0 else 0.5
        steps.append(f"atempo={step}")
        speed /= step
    return [*steps, f"atempo={speed:.6f}"]


def _filter(look: Look) -> list[str]:
    """Take away what lies below the voice."""
    steps = [f"highpass=f={look.low}:poles=2"] * 2 if look.low else []
    if look.hum:
        steps += [f"bandreject=f={look.hum * times}:width_type=q:w=12" for times in (1, 2, 3, 4)]
    return steps


def _clean(look: Look, quiet: float | None, rate: int) -> list[str]:
    """Everything that does not need to know the whole sound. ``quiet`` is how loud the noise alone is."""
    steps = _filter(look)
    if quiet is not None:
        # The filter misses noise that is louder than its floor, and eats quiet voices if that is too high.
        steps.append(f"afftdn=nr={3 + look.noise * 0.27:.1f}:nf={max(-80.0, min(quiet + 5, -28.0)):.1f}")
    if look.high:
        steps += [f"lowpass=f={look.high}:poles=2"] * 2
    steps += [
        f"equalizer=f={band}:width_type=q:w={_WIDTH}:g={gain:.1f}"
        for band, gain in zip(BANDS, look.bands, strict=True)
        if gain and band < rate / 2
    ]
    return [*steps, *_tempo(look, rate)]


def _finish(look: Look, length: float, measured: Mapping[str, float] | None, rate: int) -> list[str]:
    """Loudness, volume and fades, in this order."""
    steps = []
    if measured is not None:
        said = ":".join(
            f"measured_{name}={measured[f'input_{key}']:.2f}"
            for name, key in (("I", "i"), ("TP", "tp"), ("LRA", "lra"), ("thresh", "thresh"))
        )
        steps += [f"loudnorm=I={LOUDNESS[look.loudness]:.1f}:TP=-1.5:LRA=11:{said}:offset={measured['target_offset']:.2f}:linear=true",
                  f"aresample={rate}"]  # fmt: skip
    if look.gain:
        steps.append(f"volume={look.gain:.1f}dB")
    if look.gain > 0 or any(gain > 0 for gain in look.bands):
        steps.append("alimiter=limit=0.95:level=disabled")
    if look.fade_in:
        steps.append(f"afade=t=in:d={min(look.fade_in, length):.2f}")
    if look.fade_out:
        fade = min(look.fade_out, length)
        steps.append(f"afade=t=out:st={max(0.0, length - fade):.3f}:d={fade:.2f}")
    return steps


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
    options = ["-map", "0:a:0", "-af", ",".join(steps), *_PLAIN, "-map_metadata", "-1"]
    cut = Cut(source.file.path, piece.start, piece.length)
    ffmpeg.write(job, cut, target, options, duration=piece.length, tell=tell)
    # Not compressed, so the size tells the length.
    if target.stat().st_size / (plan.rate * plan.channels * 3) < piece.length * 0.9 - 1:
        raise Problem("Only a part of this file could be read. It may be damaged.")


def _tag_options(song: Song, alone: bool) -> list[str]:
    """``alone`` tells that the original is the only file that is read. Otherwise it is the second one."""
    options = ["-map_metadata", ("0" if alone else "1") if song.keep_tags else "-1"]
    if song.keep_tags and not alone:  # Some kinds of files have their tags at the sound.
        options += ["-map_metadata:s:a:0", "1:s:a:0"]
    for name, value in song.tags.items():
        for place in ("-metadata", "-metadata:s:a:0") if song.form == "opus" else ("-metadata",):
            options += [place, f"{name}={value}"]
    return options


def make_song(ffmpeg: Listening, job: Job, song: Song, plan: Plan, folder: Path, tell: Tell) -> Path:
    """Write the sound into ``folder`` and return it."""
    target = folder / f"result.{plan.form}"
    first = plan.sources[0]
    start = ["-movflags", "+faststart"] if plan.form == "m4a" else []
    if plan.copied:
        cut = Cut(first.file.path, first.piece.start, first.piece.length)
        ffmpeg.write(job, cut, target, ["-map", "0:a:0", "-c:a", "copy", *start, *_tag_options(song, True)],
                     duration=plan.length, tell=tell)  # fmt: skip
        ffmpeg.check_result(job, target, plan.length)
        return target

    def drop(path: Path) -> None:
        size = path.stat().st_size
        path.unlink()
        job.forget_bytes(size)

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
        drop(part)
    quiet = ffmpeg.quiet_level(job, middle, _filter(plan.look)) if plan.look.noise else None
    if steps := _clean(plan.look, quiet, plan.rate):
        clean = folder / "clean.mkv"
        ffmpeg.write(job, middle, clean, ["-map", "0:a:0", "-af", ",".join(steps), "-ar", str(plan.rate), *_PLAIN],
                     duration=plan.length, tell=lambda now: tell(0.45 + now * 0.15))  # fmt: skip
        drop(middle)
        middle = clean
    length = ffmpeg.look_at(middle, job).duration
    measured = None
    if plan.look.loudness != "off":
        measured = ffmpeg.loudness(
            job, middle, LOUDNESS[plan.look.loudness], lambda now: tell(0.6 + now * 0.2)
        )
    steps = _finish(plan.look, length, measured, plan.rate)
    coding = [*SOUND[plan.form]]
    if "-ac" in coding:
        coding[coding.index("-ac") + 1] = str(plan.channels)
    if plan.form == "flac":
        coding += ["-sample_fmt", "s32" if plan.deep else "s16"]
    elif plan.form == "wav" and plan.deep:
        coding = _PLAIN
    ffmpeg.write(
        job, [middle, first.file.path] if song.keep_tags else middle, target,
        ["-map", "0:a:0", *(["-af", ",".join(steps)] if steps else []), "-ar", str(plan.rate), *coding, *start,
         *_tag_options(song, False)],
        duration=length, tell=lambda now: tell(0.8 + now * 0.2),
    )  # fmt: skip
    drop(middle)
    ffmpeg.check_result(job, target, length)
    return target
