# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The formats that the Converter writes, and how."""

from __future__ import annotations

from dataclasses import dataclass

from veil.core.errors import Problem
from veil.core.media.ffmpeg import FFmpeg, Info, threads

COPIED = "Only the wrapping was changed, so nothing was lost."


@dataclass(frozen=True)
class Format:
    name: str
    help: str
    quality: int = 0  # Of a picture.


FORMATS = {
    "mp4": Format("MP4", "Plays almost everywhere. The best choice for phones, TVs and messages."),
    "webm": Format("WebM", "A free format for websites. Small files, but it takes much longer to make."),
    "mkv": Format("MKV", "Keeps picture and sound exactly as they are. For video players on computers."),
    "mp3": Format("MP3", "Plays on every device, also on old ones."),
    "m4a": Format("M4A", "Sounds a little better than MP3 at the same size. Made for phones."),
    "opus": Format("Opus", "The smallest files with good sound. For newer devices."),
    "flac": Format("FLAC", "Keeps every detail of the sound. Large files."),
    "wav": Format("WAV", "Not compressed at all. For editing sound. Very large files."),
    "jpg": Format("JPG", "Opens everywhere. The best choice for photos.", 92),
    "png": Format("PNG", "Keeps every detail and see-through parts. Good for drawings and screenshots.", 100),
    "webp": Format("WebP", "Smaller than JPG, and can be see-through. Opens in every browser.", 88),
    "avif": Format("AVIF", "The smallest files. For new browsers and phones.", 70),
}
_SOUND = ("mp3", "m4a", "opus", "flac", "wav")
BY_KIND: dict[str, tuple[str, ...]] = {
    "video": ("mp4", "webm", "mkv", *_SOUND),
    "audio": _SOUND,
    "image": ("jpg", "png", "webp", "avif"),
}
_SOUND_OPTIONS = {
    "mp3": ["-c:a", "libmp3lame", "-q:a", "2", "-ac", "2"],
    "m4a": ["-c:a", "aac", "-b:a", "192k", "-ac", "2", "-movflags", "+faststart"],
    "opus": ["-c:a", "libopus", "-b:a", "128k", "-ac", "2"],
    "flac": ["-c:a", "flac"],
    "wav": ["-c:a", "pcm_s16le"],
}
_BITS = {"mp3": 200_000, "m4a": 192_000, "opus": 128_000, "flac": 1_000_000, "wav": 1_536_000}
_OPUS_IN = {"opus", "vorbis"}


def guess(info: Info, name: str) -> int:
    """Return how many bytes the result needs at most, roughly."""
    if name in _BITS:
        return int(info.duration * _BITS[name] / 8)
    return int(info.size * 1.5)


def film_options(ffmpeg: FFmpeg, info: Info, name: str) -> tuple[list[str], str]:
    """Return the options for FFmpeg and a note for the user."""
    if name in _SOUND_OPTIONS:
        if not info.sound:
            raise Problem("This video has no sound.")
        return ["-map", "0:a:0", "-vn", *_SOUND_OPTIONS[name]], ""
    picture = info.picture
    if picture is None:
        raise Problem("This file has no picture.")
    if name == "mkv":
        return ["-map", "0:V", "-map", "0:a?", "-c", "copy"], COPIED
    common = ["-map", "0:V:0", "-map", "0:a:0?", "-threads", threads()]
    # H.264 needs even numbers.
    shown = ffmpeg.picture_filter(info, max(2, picture.width // 2 * 2), max(2, picture.height // 2 * 2))
    if name == "webm":
        keep_film, keep_sound = picture.codec in {"vp8", "vp9", "av1"}, info.sound in _OPUS_IN
        film = ["-c:v", "libvpx-vp9", "-crf", "31", "-b:v", "0", "-row-mt", "1", "-deadline", "good",
                "-cpu-used", "4", *shown]  # fmt: skip
        sound = ["-c:a", "libopus", "-b:a", "128k", "-ac", "2"]
    else:
        common += ["-movflags", "+faststart"]
        keep_film, keep_sound = (
            picture.codec == "h264" and picture.simple_colours,
            info.sound in {"aac", "mp3"},
        )
        film = ["-c:v", "libx264", "-preset", "medium", "-crf", "20", *shown]
        sound = ["-c:a", "aac", "-b:a", "192k", "-ac", "2"]
    parts = [*(["-c:v", "copy"] if keep_film else film), *(["-c:a", "copy"] if keep_sound else sound)]
    return [*common, *parts], COPIED if keep_film and (keep_sound or not info.sound) else ""
