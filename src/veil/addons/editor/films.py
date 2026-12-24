# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Makes films from their recipe with FFmpeg.

Each part becomes a file with the same size, rate and codec. Then the parts are put after each
other without encoding the picture again. So only one file is open at a time, however many parts
there are, and videos of different phones fit together. The sound stays uncompressed until the
end, because compressed sound would click at every cut. If it is cleaned, that happens to the
sound of the whole film, with the same code as in the sound editor.

If the pictures can stay as they are, they are only copied. That is quick and loses nothing.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from veil.addons.editor.cleaning import Tell, drop, improve, tempo
from veil.addons.editor.film_recipe import MAX_RATE, SOUNDS, Film, Part
from veil.addons.editor.sound_recipe import Look
from veil.core.errors import Problem
from veil.core.inputs import InputFile
from veil.core.jobs import Job
from veil.core.media.encoding import FILM, FILM_SOUND, SOUND, SOUND_BITS
from veil.core.media.ffmpeg import Cut, FFmpeg, Info, Picture, threads
from veil.core.media.listening import Listening
from veil.core.media.metadata import metadata_options

SOUND_RATE = 48000
SAME = "Only cut. The picture is exactly as before."
_PLAIN_SOUND = ["-c:a", "pcm_s16le"]
_PLAIN_SOUND_BITS = SOUND_RATE * 32
_BITS_PER_POINT = 0.1  # What x264 usually needs with this quality, see Compressor.
_KEEPS = {"mp4": {"h264"}, "webm": {"vp8", "vp9", "av1"}}
_KEEPS_SOUND = {"mp4": {"aac", "mp3"}, "webm": {"opus", "vorbis"}}
_SOUND_COPY = {"mp3": "mp3", "m4a": "aac", "opus": "opus"}
_JOINING = 0.05  # The part of the time that joining takes.
_CLEANING = 0.2  # And cleaning the sound.


@dataclass(frozen=True)
class Source:
    """A part together with the file it comes from."""

    part: Part
    file: InputFile
    info: Info

    @property
    def picture(self) -> Picture:
        if self.info.picture is None:
            raise Problem(f"“{self.file.name}” has no picture.")
        return self.info.picture

    @property
    def heard(self) -> bool:
        return bool(self.info.sound) and self.part.volume > 0


@dataclass(frozen=True)
class Plan:
    """What is going to happen, before it happens."""

    sources: tuple[Source, ...]
    copied: bool
    width: int
    height: int
    rate: float
    sound: bool

    @property
    def length(self) -> float:
        return sum(source.part.length for source in self.sources)


def sources_of(film: Film, files: Mapping[str, tuple[InputFile, Info]]) -> list[Source]:
    """Bring parts and files together. A part cannot be longer than its file."""
    found = []
    for part in film.parts:
        file, info = files[part.ref]
        if not info.duration:
            raise Problem(f"The length of “{file.name}” is unknown, so it cannot be cut.")
        # The page knows the length from the browser, which rounds it differently.
        end = min(part.end, info.duration)
        if end - part.start < min(0.05, part.end - part.start):
            raise Problem(f"One of the parts lies behind the end of “{file.name}”.")
        found.append(Source(replace(part, end=end), file, info))
    return found


def _fits(sources: Sequence[Source], film: Film) -> bool:
    """Whether the pictures can be copied as they are, apart from where the cuts are."""
    first = sources[0].picture
    return (
        film.side == 0
        and all(source.part.plain for source in sources)
        and first.codec in _KEEPS[film.form]
        and (film.form == "webm" or first.simple_colours)
        and (
            len(sources) == 1
            or (bool(first.setup) and {source.picture.setup for source in sources} == {first.setup})
        )
    )


def _at_key_frames(
    ffmpeg: FFmpeg, sources: Sequence[Source], quick: bool, job: Job | None
) -> list[Source] | None:
    """Move each beginning to the last place where a copy can start. Without ``quick``, it must be there already."""
    moved = []
    for source in sources:
        place = ffmpeg.key_frame(source.file.path, source.part.start, job) if source.part.start else 0.0
        if place is None or (not quick and source.part.start - place > 0.5 / source.picture.rate):
            return None
        moved.append(replace(source, part=replace(source.part, start=place)))
    return moved


def make_plan(ffmpeg: FFmpeg, film: Film, sources: Sequence[Source], job: Job | None = None) -> Plan:
    sound = any(source.heard for source in sources)
    if film.form in SOUNDS:
        if not sound:
            raise Problem("There is no sound in this video, or it is switched off.")
        return Plan(tuple(sources), False, 0, 0, 0.0, True)
    first = sources[0]
    _left, _top, width, height = first.part.size(first.picture.width, first.picture.height)
    rate = min(MAX_RATE, max(source.picture.rate for source in sources))
    if _fits(sources, film) and (moved := _at_key_frames(ffmpeg, sources, film.quick, job)) is not None:
        return Plan(tuple(moved), True, first.picture.width, first.picture.height, rate, sound)
    if film.side:
        scale = min(1.0, film.side / min(width, height))
        width, height = (max(2, round(side * scale / 2) * 2) for side in (width, height))
    return Plan(tuple(sources), False, width, height, rate, sound)


def guess(plan: Plan, film: Film) -> tuple[int, int]:
    """Return roughly how large the result gets, and how many bytes the work needs on the way."""
    form = film.form
    plain_sound = int(plan.length * _PLAIN_SOUND_BITS / 8) if plan.sound else 0
    if film.look != Look():
        plain_sound *= 4  # Joined, and then cleaned with 24 bits.
    if form in SOUNDS:
        result = int(plan.length * SOUND_BITS[form] / 8)
        return result, result + plain_sound
    if plan.copied:
        result = sum(int(source.info.size * (source.part.end - source.part.start) / source.info.duration)
                     for source in plan.sources)  # fmt: skip
    else:
        points = plan.width * plan.height
        bits = points * 30 * (plan.rate / 30) ** 0.6 * _BITS_PER_POINT * (2_073_600 / points) ** 0.25
        result = int(plan.length * (bits + (192_000 if plan.sound else 0)) / 8)
    return result, result * 2 + plain_sound


def _sound_filter(source: Source, length: float) -> str:
    """The sound of a part, exactly as long as its pictures. A part without sound gets silence."""
    end = f"atrim=end_sample={round(length * SOUND_RATE)}"
    if not source.heard:
        return f"anullsrc=r={SOUND_RATE}:cl=stereo,{end}[a]"
    volume = source.part.volume / 100
    steps = [
        f"aresample={SOUND_RATE}:async=1:first_pts=0",
        *tempo(source.part.speed),
        *([f"volume={volume:.2f}"] if volume != 1 else []),
        *(["alimiter=level=disabled"] if volume > 1 else []),
        # FFmpeg would make one channel quieter by itself when it puts it on both sides.
        *(["pan=stereo|c0=c0|c1=c0"] if source.info.channels == 1 else []),
        "aformat=sample_fmts=s16:channel_layouts=stereo", "apad", end,
    ]  # fmt: skip
    return f"[0:a:0]{','.join(steps)}[a]"


def _shape_filter(ffmpeg: FFmpeg, source: Source) -> list[str]:
    """Flip, turn and crop. The original first gets square points."""
    picture, shape = source.picture, source.part.shape
    left, top, width, height = source.part.size(picture.width, picture.height)
    turned = {90: ["transpose=1"], 180: ["hflip", "vflip"], 270: ["transpose=2"]}
    return [
        *ffmpeg.normal_colours(source.info),
        f"scale={picture.width}:{picture.height}",
        "setsar=1",
        *(["hflip"] if shape["mirror"] else []),
        *turned.get(shape["turn"], []),
        f"crop={width}:{height}:{left}:{top}",
    ]


def _picture_filter(ffmpeg: FFmpeg, source: Source, plan: Plan, frames: int) -> str:
    """The pictures of a part in the size of the film, with black bars where it has another shape."""
    size = f"{plan.width}:{plan.height}"
    steps = [
        *_shape_filter(ffmpeg, source),
        f"scale={size}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos",
        f"pad={size}:(ow-iw)/2:(oh-ih)/2:black",
        "setsar=1",
        f"setpts=PTS/{source.part.speed:.6f}",
        f"fps={plan.rate:.6f}:start_time=0",
        # A file may end a little earlier than it says. Its last picture then stays.
        "tpad=stop=-1:stop_mode=clone",
        f"trim=end_frame={frames}",
        "format=yuv420p",
    ]
    return f"[0:V:0]{','.join(steps)}[v]"


def _cut(source: Source) -> Cut:
    return Cut(source.file.path, source.part.start, source.part.end - source.part.start)


def _make_part(
    ffmpeg: FFmpeg, job: Job, plan: Plan, source: Source, target: Path, form: str, tell: Tell
) -> None:
    length, options, filters = source.part.length, [], []
    if form in SOUNDS or plan.copied:
        if plan.copied:
            options += ["-map", "0:V:0", "-c:v", "copy"]
    else:
        frames = max(1, math.floor(length * plan.rate + 0.5))
        length = frames / plan.rate
        filters.append(_picture_filter(ffmpeg, source, plan, frames))
        options += ["-map", "[v]", *FILM[form], "-threads", threads()]
    if plan.sound:
        filters.append(_sound_filter(source, length))
        options += ["-map", "[a]", *_PLAIN_SOUND]
    graph = ["-filter_complex", ";".join(filters)] if filters else []
    ffmpeg.write(
        job, _cut(source), target, [*graph, *options, "-map_metadata", "-1"], duration=length, tell=tell
    )


def _details(ffmpeg: FFmpeg, job: Job, film: Film, first: Source, number: int) -> list[str]:
    """What the film says about itself. ``number`` is the input with the first original."""
    tags = ffmpeg.about(first.file.path, job)["raw"] if film.details.keep else {}
    options = metadata_options(film.details, film.form, number, sound=bool(first.info.sound), tags=tags)
    if film.form == "mp4" and not film.details.keep:
        # Cameras and programs hide notes between the pictures. No player needs them.
        options += ["-bsf:v", "filter_units=remove_types=6"]
    return options


def _copy_one(ffmpeg: FFmpeg, job: Job, plan: Plan, film: Film, target: Path, tell: Tell) -> bool:
    """Write a film of one part in a single step, if that is possible."""
    first, form = plan.sources[0], film.form
    if len(plan.sources) != 1 or film.look != Look():
        return False
    unchanged = first.part.speed == 1 and first.part.volume == 100
    if form in SOUNDS and unchanged and _SOUND_COPY.get(form) == first.info.sound:
        options = ["-map", "0:a:0", "-c:a", "copy", *(["-movflags", "+faststart"] if form == "m4a" else [])]
    elif plan.copied:
        options = ["-map", "0:V:0", "-c:v", "copy", *(["-movflags", "+faststart"] if form == "mp4" else [])]
        if plan.sound and unchanged and first.info.sound in _KEEPS_SOUND[form]:
            options += ["-map", "0:a:0", "-c:a", "copy"]
        elif plan.sound:
            volume = f"volume={first.part.volume / 100:.2f}"
            options += ["-map", "0:a:0", *FILM_SOUND[form], "-af", volume]
    else:
        return False
    options += _details(ffmpeg, job, film, first, 0)
    ffmpeg.write(job, _cut(first), target, options, duration=plan.length, tell=tell)
    return True


def make_film(ffmpeg: Listening, job: Job, plan: Plan, folder: Path, film: Film, tell: Tell) -> Path:
    """Write a film into ``folder`` and return it."""
    form = film.form
    target = folder / f"result.{form}"
    if _copy_one(ffmpeg, job, plan, film, target, tell):
        ffmpeg.check_result(job, target, plan.length)
        return target
    parts, done = [], 0.0
    cleaned = plan.sound and film.look != Look()
    last = _JOINING + (_CLEANING if cleaned else 0.0)
    for number, source in enumerate(plan.sources, 1):
        part, share = folder / f"part-{number:03}.mkv", source.part.length / plan.length * (1 - last)
        _make_part(ffmpeg, job, plan, source, part, form,
                   lambda now, done=done, share=share: tell(done + now * share))  # type: ignore[misc]  # fmt: skip
        parts.append(part)
        done += share
    more: list[Path] = []
    sound = ["-map", "0:a:0"]
    if cleaned:
        # Loudness and noise belong to the whole film, so its sound is put together first.
        middle = folder / "middle.mkv"
        ffmpeg.join(job, parts, middle, ["-map", "0:a:0", "-c:a", "copy"], duration=plan.length,
                    tell=lambda now: tell(1 - last))  # fmt: skip
        middle, _length, steps = improve(
            ffmpeg, job, middle, film.look, SOUND_RATE, plan.length,
            lambda now: tell(1 - last + now * _CLEANING),
        )  # fmt: skip
        # The cleaned sound ends with the pictures, whatever a filter did.
        steps += ["apad", f"atrim=end_sample={round(plan.length * SOUND_RATE)}"]
        more.append(middle)
        sound = ["-map", "1:a:0", "-af", ",".join(steps), "-ar", str(SOUND_RATE)]
    if form in SOUNDS:
        options = [*sound, *SOUND[form]]
    else:
        options = ["-map", "0:v:0", "-c:v", "copy", *([*sound, *FILM_SOUND[form]] if plan.sound else [])]
        options += ["-movflags", "+faststart"] if form == "mp4" else []
    first = plan.sources[0]
    options += _details(ffmpeg, job, film, first, len(more) + 1)
    if film.details.keep:
        more.append(first.file.path)
    ffmpeg.join(job, parts, target, options, duration=plan.length, more=more,
                tell=lambda now: tell(1 - _JOINING + now * _JOINING))  # fmt: skip
    ffmpeg.check_result(job, target, plan.length)
    for path in [*parts, *(more[:1] if cleaned else [])]:
        drop(job, path)
    return target


def make_still(ffmpeg: FFmpeg, job: Job, source: Source, target: Path) -> None:
    """Save one picture of a video in its full size, turned and cropped like the video."""
    graph = f"[0:V:0]{','.join(_shape_filter(ffmpeg, source))}[v]"
    quality = (
        ["-c:v", "mjpeg", "-q:v", "2", "-pix_fmt", "yuvj420p"] if target.suffix == ".jpg" else ["-c:v", "png"]
    )
    options = ["-filter_complex", graph, "-map", "[v]", "-frames:v", "1", *quality, "-update", "1",
               "-map_metadata", "-1"]  # fmt: skip
    ffmpeg.write(
        job, Cut(source.file.path, source.part.start, 5), target, options, duration=1, tell=lambda now: None
    )
