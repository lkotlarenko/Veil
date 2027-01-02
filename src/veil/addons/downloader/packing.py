# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Puts the parts of a video into one file, together with its names, chapters, subtitles and cover."""

from __future__ import annotations

import base64
import re
import struct
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from veil.addons.downloader.choice import Choice
from veil.addons.downloader.fetch import Loaded
from veil.core.errors import Problem
from veil.core.job import Job
from veil.core.media.encoding import AAC
from veil.core.media.ffmpeg import Info
from veil.core.media.metadata import SOURCE
from veil.core.media.pictures import PictureOptions, write_picture
from veil.core.subtitles import parse, write
from veil.core.workers import WorkerPool

CODECS = {"m4a": "aac", "mp3": "mp3", "opus": "opus"}
MAKES = {
    "m4a": [*AAC, "-b:a", "192k"], "mp3": ["-c:a", "libmp3lame", "-q:a", "2"], "opus": ["-c:a", "libopus", "-b:a", "160k"],
}  # fmt: skip
IN_MP4 = {"h264", "hevc", "av1", "vp9"}
IN_WEBM = {"vp8", "vp9", "av1"}
WORDS = {"mp4": "mov_text", "mkv": "srt", "webm": "webvtt"}
COVER_EDGE = 1400
TAGS = ("title", "artist", "album", "album_artist", "genre", "track", "disc", "date")
# Files name languages with three letters. Others stay as the website calls them.
LANGUAGES = {
    "ar": "ara", "cs": "ces", "da": "dan", "de": "deu", "el": "ell", "en": "eng", "es": "spa", "fi": "fin", "fr": "fra", "he": "heb",
    "hi": "hin", "hu": "hun", "id": "ind", "it": "ita", "ja": "jpn", "ko": "kor", "nl": "nld", "no": "nor", "pl": "pol", "pt": "por",
    "ro": "ron", "ru": "rus", "sv": "swe", "th": "tha", "tr": "tur", "uk": "ukr", "vi": "vie", "zh": "zho",
}  # fmt: skip
_SPECIAL = re.compile(r"([=;#\\\n])")


@dataclass
class Extras:
    """Files that Veil wrote for FFmpeg, in the order of its inputs."""

    details: Path | None = None
    words: list[tuple[Path, str]] = field(default_factory=list)
    cover: Path | None = None

    @property
    def own(self) -> list[tuple[str, Path]]:
        found = [("ffmetadata", self.details)] if self.details else []
        found += [("srt", path) for path, _language in self.words]
        return [*found, *([("jpeg_pipe", self.cover)] if self.cover else [])]


def _line(name: str, value: str) -> str:
    return f"{name}={_SPECIAL.sub(lambda found: chr(92) + found[1], value)}\n"


def picture_tag(jpeg: bytes) -> str:
    """A cover as Ogg files want it: the picture block of FLAC, written as text."""
    kind = b"image/jpeg"
    block = struct.pack(">II", 3, len(kind)) + kind + struct.pack(">IIIIII", 0, 0, 0, 24, 0, len(jpeg)) + jpeg
    return base64.b64encode(block).decode("ascii")


def write_details(
    target: Path, tags: Mapping[str, str], chapters: Sequence[tuple[float, float, str]]
) -> Path:
    """Write names and chapters in the format of FFmpeg. Nothing in them can be mistaken for another line."""
    lines = [";FFMETADATA1\n", *(_line(name, value) for name, value in tags.items() if value)]
    for start, end, title in chapters:
        lines += [
            "[CHAPTER]\nTIMEBASE=1/1000\n",
            f"START={round(start * 1000)}\nEND={round(end * 1000)}\n",
            _line("title", title),
        ]
    target.write_text("".join(lines), "utf-8", newline="\n")
    return target


def prepare(job: Job, pool: WorkerPool, folder: Path, loaded: Loaded, choice: Choice,
            names: Mapping[str, str] | None = None, square: bool = True) -> Extras:  # fmt: skip
    """Read everything that came with the video, and write it anew. What cannot be read is left out.

    ``names`` are the better names of a song, and ``square`` keeps only the middle of its picture.
    """
    extras = Extras()
    tags: dict[str, str] = {}
    if choice.cover:
        told = loaded.details if names is None else names
        tags = {name: value for name in TAGS if (value := told.get(name, "")) and value != "0"}
        tags.setdefault("title", loaded.title)
        if loaded.cover:
            try:
                options = PictureOptions(
                    "jpg", 88, COVER_EDGE, keep_details=False, square=square and bool(choice.sound)
                )
                jpeg = write_picture(pool, loaded.cover, options, job)
            except Problem:
                jpeg = b""
            if jpeg and choice.sound == "opus":
                tags["METADATA_BLOCK_PICTURE"] = picture_tag(jpeg)
            elif jpeg:
                extras.cover = folder / "cover.jpg"
                extras.cover.write_bytes(jpeg)
    if loaded.source:  # So that somebody finds the page again, even after the file was moved or made smaller.
        tags[SOURCE] = loaded.source
    chapters = loaded.chapters if choice.chapters else ()
    if tags or chapters:
        extras.details = write_details(folder / "details.txt", tags, chapters)
    for path, language, ending in loaded.words:
        try:
            text = write(parse(path.read_bytes(), ending), ".srt")
        except Problem:
            continue
        target = folder / f"words{len(extras.words)}.srt"
        target.write_text(text, "utf-8", newline="\n")
        extras.words.append((target, language))
    return extras


def _container(choice: Choice, infos: Sequence[Info]) -> tuple[str, list[str]]:
    """Return the ending for a video and what happens to its sound. The picture is never changed."""
    picture, sound = infos[0].picture, infos[-1].sound
    if picture is None:
        raise Problem("There is no video on this page, only sound. Choose sound instead.")
    fits = picture.codec in IN_MP4
    if fits and choice.container == "mp4" and sound not in {"", "aac", "mp3"}:
        return "mp4", MAKES["m4a"]
    if fits and choice.container != "mkv" and sound in {"", "aac", "mp3"}:
        return "mp4", []
    if not choice.container and picture.codec in IN_WEBM and sound in {"", "opus", "vorbis"}:
        return "webm", []
    return "mkv", []


def plan(choice: Choice, infos: Sequence[Info], extras: Extras) -> tuple[str, list[str]]:
    """Return the ending and the options that put everything into one file, without loss where possible."""
    first = len(infos)  # The number of the first own file.
    words = first + (extras.details is not None)
    cover = words + len(extras.words)
    about = (
        ["-map_metadata", str(first), "-map_chapters", str(first)]
        if extras.details
        else ["-map_metadata", "-1", "-map_chapters", "-1"]
    )
    if choice.sound:
        sound = infos[-1].sound
        if not sound:
            raise Problem("This video has no sound.")
        options = [
            "-map",
            f"{first - 1}:a:0",
            *(["-c:a", "copy"] if sound == CODECS[choice.sound] else MAKES[choice.sound]),
        ]
        if extras.cover:
            options += ["-map", f"{cover}:v:0", "-c:v", "copy", "-disposition:v:0", "attached_pic"]
        if choice.sound == "mp3":
            options += ["-id3v2_version", "3"]
        return choice.sound, [*options, *about]
    ending, sounds = _container(choice, infos)
    picture = infos[0].picture
    options = ["-map", "0:V:0", "-map", f"{first - 1}:a:0?", "-c", "copy", *sounds]
    if ending == "mp4":
        options += [
            *(["-tag:v:0", "hvc1"] if picture and picture.codec == "hevc" else []),
            "-movflags",
            "+faststart",
        ]
    for number, (_path, language) in enumerate(extras.words):
        code = LANGUAGES.get(language.partition("-")[0].lower(), language)
        options += ["-map", f"{words + number}:s:0", f"-metadata:s:s:{number}", f"language={code}"]
    if extras.words:
        options += ["-c:s", WORDS[ending], "-disposition:s", "0"]
    if extras.cover and ending == "mp4":
        options += ["-map", f"{cover}:v:0", "-disposition:v:1", "attached_pic"]
    elif extras.cover and ending == "mkv":
        options += [
            "-attach",
            f"file:{extras.cover}",
            "-metadata:s:t:0",
            "mimetype=image/jpeg",
            "-metadata:s:t:0",
            "filename=cover.jpg",
        ]
    return ending, [*options, *about]
