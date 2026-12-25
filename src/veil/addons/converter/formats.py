# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The formats that the Converter writes, and how."""

from __future__ import annotations

from dataclasses import dataclass

from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.jobs import Job
from veil.core.media.animated import OUTPUTS, Moving
from veil.core.media.encoding import FILM, FILM_SOUND, SOUND, SOUND_BITS
from veil.core.media.ffmpeg import FFmpeg, Info
from veil.core.media.pictures import PICTURE_FORMATS, PictureFormat

COPIED = N("Only the wrapping was changed, so nothing was lost.")


@dataclass(frozen=True)
class Format:
    name: str
    help: str


FORMATS: dict[str, Format | PictureFormat] = {
    **PICTURE_FORMATS,
    "mp4": Format("MP4", N("Plays almost everywhere. The best choice for phones, TVs and messages.")),
    "webm": Format("WebM", N("A free format for websites. Small files, but it takes much longer to make.")),
    "mkv": Format("MKV", N("Keeps picture and sound exactly as they are. For video players on computers.")),
    "mp3": Format("MP3", N("Plays on every device, also on old ones.")),
    "m4a": Format("M4A", N("Sounds a little better than MP3 at the same size. Made for phones.")),
    "opus": Format("Opus", N("The smallest files with good sound. For newer devices.")),
    "flac": Format("FLAC", N("Keeps every detail of the sound. Large files.")),
    "wav": Format("WAV", N("Not compressed at all. For editing sound. Very large files.")),
}
_SOUND = ("mp3", "m4a", "opus", "flac", "wav")
MOVING = "moving"  # Pictures that move have formats of their own.
# A film without sound that plays like a picture, by itself and again and again.
FROM_FILM = ("gif", "webp", "apng")
STILL = {"jpg": "JPG", "png": "PNG", "avif": "AVIF"}
ONLY_FIRST = N("Only the first picture was kept, because this format does not move.")
BY_KIND: dict[str, tuple[str, ...]] = {
    "video": ("mp4", "webm", "mkv", *FROM_FILM, *_SOUND),
    "audio": _SOUND,
    "image": tuple(PICTURE_FORMATS),
    MOVING: (*OUTPUTS, *STILL),
}
EDGES = (0, 1280, 960, 720, 480, 320)
RATES = (0, 30, 25, 20, 15, 10, 5)
COLOURS = (256, 128, 64, 32)


@dataclass(frozen=True)
class Motion:
    """What somebody chose for results that move. 0 keeps the size or the frames as they are."""

    edge: int = 0
    rate: int = 0
    colours: int = 256
    dither: str = "fine"


def describe(kind: str, name: str) -> dict[str, str]:
    """One choice of the page."""
    if kind == MOVING and name in STILL:
        return {
            "id": name,
            "name": STILL[name],
            "help": t("Only the first picture. The result does not move."),
        }
    if name in OUTPUTS and (kind == MOVING or (name in FROM_FILM and kind == "video")):
        text = (
            t("A moving picture without sound. {help}", help=OUTPUTS[name].help)
            if kind == "video"
            else OUTPUTS[name].help
        )
        return {"id": name, "name": OUTPUTS[name].name, "help": text}
    return {"id": name, "name": FORMATS[name].name, "help": FORMATS[name].help}


def format_for_moving(chosen: dict[str, object]) -> str:
    """Return the format for pictures that move. Whoever only chose one for pictures gets the nearest that moves."""
    if chosen.get(MOVING) is not None:
        return str(chosen[MOVING])
    name = str(chosen.get("image"))
    return {"png": "apng"}.get(name, name)


def guess_moving(found: Moving, name: str, motion: Motion) -> int:
    """Return how many bytes the result needs at most, roughly."""
    scale = min(1.0, motion.edge / max(found.width, found.height)) if motion.edge else 1.0
    points = found.width * found.height * found.frames * scale**2
    return int(min(points * {"apng": 3, "gif": 1}.get(name, 0.3), 20 * found.size + 10**6))


_OPUS_IN = {"opus", "vorbis"}


def guess(info: Info, name: str) -> int:
    """Return how many bytes the result needs at most, roughly."""
    if name in SOUND_BITS:
        return int(info.duration * SOUND_BITS[name] / 8)
    return int(info.size * 1.5)


def film_options(job: Job, ffmpeg: FFmpeg, info: Info, name: str) -> tuple[list[str], str]:
    """Return the options for FFmpeg and a note for the user."""
    if name in SOUND:
        if not info.sound:
            raise Problem("This video has no sound.")
        return ["-map", "0:a:0", "-vn", *SOUND[name]], ""
    picture = info.picture
    if picture is None:
        raise Problem("This file has no picture.")
    if name == "mkv":
        return ["-map", "0:V", "-map", "0:a?", "-c", "copy"], COPIED
    common = ["-map", "0:V:0", "-map", "0:a:0?", "-threads", job.threads()]
    # H.264 needs even numbers.
    shown = ffmpeg.picture_filter(info, max(2, picture.width // 2 * 2), max(2, picture.height // 2 * 2))
    if name == "webm":
        keep_film, keep_sound = picture.codec in {"vp8", "vp9", "av1"}, info.sound in _OPUS_IN
    else:
        common += ["-movflags", "+faststart"]
        keep_film, keep_sound = (
            picture.codec == "h264" and picture.simple_colours,
            info.sound in {"aac", "mp3"},
        )
    film = ["-c:v", "copy"] if keep_film else [*FILM[name], *shown]
    parts = [*film, *(["-c:a", "copy"] if keep_sound else FILM_SOUND[name])]
    return [*common, *parts], COPIED if keep_film and (keep_sound or not info.sound) else ""
