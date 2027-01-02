# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Runs FFmpeg on checked files of this computer, and on nothing else.

A file can look like a video and be a list of other files or addresses to open. So
FFmpeg may only use the ways to read listed here: no network, no playlists.
"""

from __future__ import annotations

import json
import math
import re
from collections import OrderedDict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N
from veil.core.job import Job, Stopped
from veil.core.media.metadata import SOURCE, describe, web_source
from veil.core.process import ProcessError

ONLY_FILES = ("-protocol_whitelist", "file", "-format_whitelist",
              "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mpegts,mp3,aac,flac,wav,ogg")  # fmt: skip
# Moving pictures that Veil's own helper wrote for FFmpeg, and the colours for a GIF. No file of a user is ever read this way.
OWN_REEL = ("-protocol_whitelist", "file", "-format_whitelist", "apng,png_pipe")
PROBE_TIMEOUT = 20.0
TRY_TIMEOUT = 10.0
_TEST_CARD = ("-f", "lavfi", "-i", "testsrc2=s=256x256:r=30:d=0.1")
_LIKENESS = re.compile(rb"PSNR .*average:([0-9.]+|inf)")
SEEN = 20.0  # Decibels. A broken picture has less than 15.
# Files that Veil itself wrote, to put them into another one: names and chapters, subtitles, and a cover.
OWN_KINDS = ("ffmetadata", "srt", "jpeg_pipe")
MAX_REMEMBERED = 500
MAX_SIDE = 16384
NEAR = 0.002  # Seconds. Some containers round their times.
_OWN_PART = re.compile(r"part-[0-9]{3}\.mkv")
UNREADABLE = N("This file could not be read. It may be damaged.")
ONLY_A_PART = N("Only a part of this file could be read. It may be damaged.")
NOT_COMPLETE = N("The result was not complete, so Veil threw it away.")
# Films in HDR look grey on normal screens unless their brightness is converted.
_TONE_MAP = "zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv"
_SETUP = ("codec_name", "width", "height", "pix_fmt", "sample_aspect_ratio", "extradata_hash")
_SAYS_IT_ALWAYS = {"vp8", "vp9"}  # Every picture tells how to read it, so there is nothing to compare.
_HDR = {"smpte2084", "arib-std-b67"}
_TAGS = ("title", "artist", "album")
_SHOWN = (
    "format=duration,bit_rate,start_time:stream=codec_type,codec_name,width,height,pix_fmt,avg_frame_rate,bit_rate,"
    "sample_aspect_ratio,color_transfer,duration,channels,sample_rate,bits_per_sample,bits_per_raw_sample,extradata_hash"
    ":stream_disposition=attached_pic:stream_side_data=rotation:format_tags=title,artist,album,creation_time,comment,COMMENT:stream_tags=title,artist,album,comment,COMMENT"
)


_ABOUT = "stream=codec_type:format_tags:stream_tags:chapter=id:chapter_tags"


@dataclass(frozen=True)
class Picture:
    """The picture part of a video, as it is shown: turned the right way up and with square points."""

    codec: str
    width: int
    height: int
    rate: float
    bits: int  # Per second. An estimate if the file does not say it.
    simple_colours: bool
    hdr: bool
    setup: str = ""  # Pictures with the same one can follow each other without being encoded again.


@dataclass(frozen=True)
class Info:
    duration: float
    size: int
    picture: Picture | None
    sound: str  # The codec, or an empty text.
    sound_bits: int
    begins: float = 0.0  # Some files do not start at 0. Everything here counts from their first picture.
    sound_rate: int = 0  # Samples per second.
    channels: int = 0
    deep: bool = False  # More than 16 bits for each sample, without loss.
    tags: Mapping[str, str] = field(default_factory=dict)  # Title, artist and album, if the file has them.
    made: str = ""  # When a camera made it, in the words of the file.
    source: str = ""  # The page that it was downloaded from, if the file says so.


@dataclass(frozen=True)
class Cut:
    """A part of a file, in seconds from its beginning."""

    path: Path
    start: float
    length: float


def _number(value: object, default: float = 0.0) -> float:
    try:
        number = float(str(value))
    except ValueError:
        return default
    return number if math.isfinite(number) and number > 0 else default


def _ratio(value: object, separator: str, default: float) -> float:
    above, _, below = str(value).partition(separator)
    return _number(above) / _number(below, 1.0) if _number(above) and _number(below) else default


def _file(path: Path) -> str:
    if not path.is_absolute():
        raise ValueError("FFmpeg needs an absolute path.")
    return f"file:{path}"  # Nothing in the name can be taken for an address or an option.


def _open(item: Path | Cut) -> list[str]:
    """Return the options that open a file of a user. Times are numbers, so they can be nothing else."""
    if isinstance(item, Path):
        return [*ONLY_FILES, "-i", _file(item)]
    times = ["-ss", f"{float(item.start):.6f}", "-t", f"{float(item.length):.6f}"]
    return [*ONLY_FILES, *times, "-i", _file(item.path)]


def understand(answer: dict[str, Any], size: int) -> Info:
    """Turn the answer of ffprobe into facts. Every value may be missing or absurd."""
    streams = [item for item in answer.get("streams") or () if isinstance(item, dict)]
    whole = answer.get("format") or {}
    duration = _number(whole.get("duration")) or max(
        (_number(item.get("duration")) for item in streams), default=0.0
    )
    sound = next((item for item in streams if item.get("codec_type") == "audio"), {})
    video = next(
        (item for item in streams if item.get("codec_type") == "video"
         and not (item.get("disposition") or {}).get("attached_pic")), None,
    )  # fmt: skip
    total = size * 8 / duration if duration else 0.0
    sound_bits = _number(sound.get("bit_rate"), 128_000 if video else total) if sound else 0.0
    picture = None
    if video is not None:
        width = _number(video.get("width")) * _ratio(video.get("sample_aspect_ratio"), ":", 1.0)
        height = _number(video.get("height"))
        turned = next((item.get("rotation") for item in video.get("side_data_list") or ()), 0) or 0
        if abs(int(turned)) % 180 == 90:
            width, height = height, width
        if not (1 <= width <= MAX_SIDE and 1 <= height <= MAX_SIDE):
            raise Problem(UNREADABLE)
        picture = Picture(
            codec=str(video.get("codec_name", "")), width=round(width), height=round(height),
            rate=min(_ratio(video.get("avg_frame_rate"), "/", 30.0), 240.0),
            bits=int(_number(video.get("bit_rate"), max(total - sound_bits, 0.0))),
            simple_colours=video.get("pix_fmt") in {"yuv420p", "yuvj420p"},
            hdr=video.get("color_transfer") in _HDR,
            setup=" ".join(str(video.get(name)) for name in _SETUP) + f" {turned}"
            if video.get("extradata_hash") or video.get("codec_name") in _SAYS_IT_ALWAYS else "",
        )  # fmt: skip
    begins = _number(whole.get("start_time"))
    return Info(
        duration, size, picture, str(sound.get("codec_name", "")), int(sound_bits), begins,
        sound_rate=int(_number(sound.get("sample_rate"))), channels=int(_number(sound.get("channels"))),
        deep=max(_number(sound.get("bits_per_sample")), _number(sound.get("bits_per_raw_sample"))) > 16,
        tags={**_tags(sound), **_tags(whole)}, made=_tags(whole, ("creation_time",)).get("creation_time", ""),
        source=_source(whole) or _source(sound),
    )  # fmt: skip


def _source(part: Mapping[str, Any]) -> str:
    tags = part.get("tags")
    return next((found for name, value in tags.items() if str(name).lower() == SOURCE and (found := web_source(value))), "") if isinstance(tags, dict) else ""  # fmt: skip


def _tags(part: Mapping[str, Any], names: Sequence[str] = _TAGS) -> dict[str, str]:
    """Some kinds of files have their tags at the sound, and others at the whole file."""
    found = part.get("tags")
    named = {str(name).lower(): value for name, value in found.items()} if isinstance(found, dict) else {}
    return {
        name: text
        for name in names
        if isinstance(named.get(name), str) and (text := named[name].strip()[:200])
    }


class _Progress:
    """Reads what FFmpeg says about its progress, and stops it when the result gets too large."""

    def __init__(self, job: Job, duration: float, tell: Callable[[float], None], limit: int) -> None:
        self._job = job
        self._duration = duration
        self._tell = tell
        self._limit = limit
        self._rest = b""
        self._size = 0
        self.too_large = False

    def read(self, chunk: bytes) -> None:
        *lines, self._rest = (self._rest + chunk).split(b"\n")
        for line in lines:
            name, _, value = line.strip().partition(b"=")
            if name == b"out_time_us" and self._duration and value.isdigit():
                self._tell(min(1.0, int(value) / 1e6 / self._duration))
            elif name == b"total_size" and value.isdigit():
                size = int(value)
                if self._limit and size > self._limit:
                    self.too_large = True
                try:
                    self._job.check(max(0, size - self._size))
                except Stopped as exc:
                    self._job.stop(str(exc))
                self._size = max(size, self._size)


class TooLarge(Exception):
    """The result would be larger than allowed, so the work ended early."""


class FFmpeg:
    def __init__(self, context: AddonContext) -> None:
        self._context = context
        self._known: OrderedDict[tuple[str, int, int], Info] = OrderedDict()

    @property
    def ready(self) -> bool:
        return self._context.find_binary("ffmpeg") is not None

    def _program(self, name: str) -> Path:
        path = self._context.find_binary(name)
        if path is None:
            raise Problem("Videos and sound need FFmpeg. Set it up first.")
        return path

    def look_at(self, path: Path, job: Job | None = None) -> Info:
        """Return what is in a file. The newest answers are remembered."""
        stat = path.stat()
        key = (str(path), stat.st_mtime_ns, stat.st_size)
        if known := self._known.get(key):
            return known
        program = self._program("ffprobe")
        options = ["-hide_banner", "-v", "error", *ONLY_FILES, "-of", "json", "-show_data_hash", "SHA256",
                   "-show_entries", _SHOWN]  # fmt: skip
        try:
            result = self._context.run(job, program, [*options, "-i", _file(path)], timeout=PROBE_TIMEOUT)
            answer = json.loads(result.output)
        except (ProcessError, ValueError) as exc:
            raise Problem(UNREADABLE) from exc
        info = understand(answer, stat.st_size) if isinstance(answer, dict) else None
        if result.code != 0 or info is None or not (info.picture or info.sound):
            raise Problem(UNREADABLE)
        self._known[key] = info
        while len(self._known) > MAX_REMEMBERED:
            self._known.popitem(last=False)
        return info

    def about(self, path: Path, job: Job | None = None) -> dict[str, Any]:
        """Return everything a file says about itself, see ``metadata.describe``."""
        options = ["-hide_banner", "-v", "error", *ONLY_FILES, "-of", "json", "-show_entries", _ABOUT, "-show_chapters"]  # fmt: skip
        try:
            result = self._context.run(
                job, self._program("ffprobe"), [*options, "-i", _file(path)], timeout=PROBE_TIMEOUT
            )
            if result.truncated:
                raise Problem("This file has too many details to show them.")
            answer = json.loads(result.output)
        except (ProcessError, ValueError) as exc:
            if isinstance(exc, Problem):
                raise
            raise Problem(UNREADABLE) from exc
        if result.code != 0 or not isinstance(answer, dict):
            raise Problem(UNREADABLE)
        return describe(answer)

    def identity(self) -> str:
        """Tell this FFmpeg from another one, such as after an update."""
        path = self._program("ffmpeg")
        stat = path.stat()
        return f"{path}|{stat.st_mtime_ns}|{stat.st_size}"

    def encoders(self) -> set[str]:
        """The names of what this FFmpeg could write, whether or not this computer can."""
        options = ["-hide_banner", "-v", "error", "-encoders"]
        result = self._context.run(None, self._program("ffmpeg"), options, timeout=PROBE_TIMEOUT)
        lines = (line.split() for line in result.output.decode("utf-8", "replace").splitlines())
        return {words[1] for words in lines if len(words) > 1}

    def try_out(self, options: Sequence[str], path: Path) -> bool:
        """Whether these options of Veil can write a small picture, and what they write can be seen. Nothing is kept."""
        program, quiet = self._program("ffmpeg"), ["-hide_banner", "-nostdin"]
        try:
            command = [*quiet, "-v", "error", *_TEST_CARD, *options, "-y", _file(path)]
            if self._context.run(None, program, command, timeout=TRY_TIMEOUT).code != 0:
                return False
            command = [*quiet, *ONLY_FILES, "-i", _file(path), *_TEST_CARD, "-lavfi",
                       "[0:v]format=yuv420p[a];[1:v]format=yuv420p[b];[a][b]psnr", "-f", "null", "-"]  # fmt: skip
            result = self._context.run(None, program, command, timeout=TRY_TIMEOUT)
            found = _LIKENESS.search(result.errors)
            return result.code == 0 and found is not None and float(found[1]) > SEEN
        except ProcessError:
            return False
        finally:
            path.unlink(missing_ok=True)

    def has_filter(self, name: str) -> bool:
        result = self._context.run(
            None, self._program("ffmpeg"), ["-hide_banner", "-v", "error", "-filters"], timeout=PROBE_TIMEOUT
        )
        return name.encode() in result.output.split()

    def picture_filter(self, info: Info, width: int, height: int) -> list[str]:
        """Return options for this size and colours that every player knows."""
        steps = [
            *self.normal_colours(info),
            f"scale={width}:{height}:flags=lanczos",
            "setsar=1",
            "format=yuv420p",
        ]
        return ["-vf", ",".join(steps)]

    def normal_colours(self, info: Info) -> list[str]:
        """Return the filter that a film in HDR needs before anything else."""
        hdr = info.picture is not None and info.picture.hdr
        return [_TONE_MAP] if hdr and self.has_filter("zscale") else []

    def write(
        self,
        job: Job,
        source: Path | Cut | Sequence[Path | Cut],
        target: Path | None,
        options: Sequence[str],
        *,
        duration: float,
        tell: Callable[[float], None],
        limit: int = 0,
        subtitles: bool = False,
        own: Sequence[tuple[str, Path]] = (),
    ) -> None:
        """Make ``target`` from one or more files. Without a target, only the measurements of ``options`` are made.

        ``options`` come from Veil's own code. Subtitles are left out unless ``subtitles`` allows them. Raises TooLarge once the result has more than ``limit`` bytes.
        ``own`` are files that Veil itself wrote, each with one of OWN_KINDS. They are the next inputs.
        """
        sources = [source] if isinstance(source, (Path, Cut)) else source
        inputs = [option for item in sources for option in _open(item)]
        for kind, path in own:
            if kind not in OWN_KINDS:
                raise ValueError("Veil does not write files of this kind.")
            inputs += [
                "-protocol_whitelist",
                "file",
                "-format_whitelist",
                kind,
                "-f",
                kind,
                "-i",
                _file(path),
            ]
        self._write(
            job, inputs, target, options, duration=duration, tell=tell, limit=limit, subtitles=subtitles
        )

    def join(self, job: Job, parts: Iterable[Path], target: Path, options: Sequence[str], *,
             duration: float, tell: Callable[[float], None], more: Sequence[Path | Cut] = ()) -> None:  # fmt: skip
        """Put files after each other that Veil itself made in one folder, all with the same settings.

        The files in ``more`` are opened as usual and become the next inputs.

        FFmpeg reads the order from a list. No file of a user may ever be one, so only this list is allowed.
        """
        names = [path.name for path in parts]
        if not names or not all(_OWN_PART.fullmatch(name) for name in names):
            raise ValueError("Only parts that Veil made can be joined.")
        order = target.with_name("parts.ffconcat")
        order.write_text("ffconcat version 1.0\n" + "".join(f"file {name}\n" for name in names), "ascii")
        inputs = ["-protocol_whitelist", "file", "-format_whitelist", "concat,matroska,webm",
                  "-f", "concat", "-safe", "1", "-i", _file(order)]  # fmt: skip
        inputs += [option for item in more for option in _open(item)]
        self._write(job, inputs, target, options, duration=duration, tell=tell)

    def draw(self, job: Job, reel: Path, target: Path, options: Sequence[str], *, duration: float,
             tell: Callable[[float], None], limit: int = 0, colours: Path | None = None) -> None:  # fmt: skip
        """Make ``target`` from a moving picture that Veil itself wrote as PNG, see animated.py."""
        inputs = [*OWN_REEL, "-f", "apng", "-i", _file(reel)]
        if colours is not None:
            inputs += [*OWN_REEL, "-f", "png_pipe", "-i", _file(colours)]
        self._write(job, inputs, target, options, duration=duration, tell=tell, limit=limit)

    def write_small(self, sources: Sequence[Cut], target: Path, options: Sequence[str], *, timeout: float, limit: int, job: Job | None = None) -> None:  # fmt: skip
        """Make a small file from moments of a video, so quickly that it needs no job and tells no progress."""
        inputs = [option for item in sources for option in ["-threads", "2", *_open(item)]]
        command = ["-hide_banner", "-nostdin", "-v", "error", *inputs, "-sn", "-dn", *options, "-fs", str(limit), "-n", _file(target)]  # fmt: skip
        try:
            result = self._context.run(job, self._program("ffmpeg"), command, timeout=timeout)
        except ProcessError as exc:
            if job is not None:
                job.check()
            raise Problem(UNREADABLE) from exc
        if result.code != 0 or not target.is_file():
            raise Problem(UNREADABLE)

    def frame(self, path: Path, at: float, edge: int) -> bytes:
        """Return one picture of a video as JPG, not larger than ``edge``."""
        shape = (
            f"scale=w='min({edge},iw*sar)':h='min({edge},ih)':force_original_aspect_ratio=decrease,setsar=1"
        )
        options = ["-hide_banner", "-nostdin", "-v", "error", *_open(Cut(path, at, 5)), "-an", "-sn", "-dn",
                   "-frames:v", "1", "-vf", f"{shape},format=yuvj420p", "-c:v", "mjpeg", "-q:v", "5",
                   "-threads", "2", "-f", "image2pipe", "pipe:1"]  # fmt: skip
        try:
            result = self._context.run(None, self._program("ffmpeg"), options, timeout=PROBE_TIMEOUT)
        except ProcessError as exc:
            raise Problem(UNREADABLE) from exc
        if result.code != 0 or result.truncated or not result.output.startswith(b"\xff\xd8"):
            raise Problem(UNREADABLE)
        return result.output

    def key_frame(self, path: Path, at: float, job: Job | None = None) -> float | None:
        """Return the last place before ``at`` where a video can be cut without encoding it again."""
        begins = self.look_at(path, job).begins
        options = ["-hide_banner", "-v", "error", *ONLY_FILES, "-select_streams", "V:0", "-of", "csv=p=0",
                   "-show_entries", "packet=pts_time,flags",
                   "-read_intervals", f"{begins + at:.6f}%{begins + at + 0.5:.6f}"]  # fmt: skip
        try:
            result = self._context.run(
                job, self._program("ffprobe"), [*options, "-i", _file(path)], timeout=PROBE_TIMEOUT
            )
        except ProcessError:
            return None
        places = []
        for line in result.output.decode("ascii", "replace").splitlines():
            time, _, flags = line.partition(",")
            try:
                if "K" in flags and float(time) - begins <= at + NEAR:
                    places.append(max(0.0, float(time) - begins))
            except ValueError:
                continue
        return max(places, default=None)

    def _write(self, job: Job, inputs: Sequence[str], target: Path | None, options: Sequence[str], *,
               duration: float, tell: Callable[[float], None], limit: int = 0, subtitles: bool = False) -> None:  # fmt: skip
        progress = _Progress(job, duration, tell, limit)
        command = [
            "-hide_banner", "-nostdin", "-v", "error", "-progress", "pipe:1", "-stats_period", "0.5",
            *inputs, *([] if subtitles else ["-sn"]), "-dn", *options,
            *(["-f", "null", "-"] if target is None else ["-n", _file(target)]),
        ]  # fmt: skip
        withdraw: list[Callable[[], None]] = []

        def watch(chunk: bytes) -> None:
            progress.read(chunk)
            if progress.too_large:
                for stop in withdraw:
                    stop()

        try:
            result = self._context.run(
                job, self._program("ffmpeg"), command, timeout=job.handler.timeout, watch=watch,
                on_start=lambda process: withdraw.append(process.stop),
            )  # fmt: skip
        except ProcessError as exc:
            job.check()
            raise Problem(UNREADABLE) from exc
        if progress.too_large or (limit and target and target.exists() and target.stat().st_size > limit):
            raise TooLarge
        if result.code != 0:
            raise Problem(UNREADABLE)

    def check_result(self, job: Job, target: Path, duration: float) -> None:
        """Refuse a result that ends much too early, which happens with damaged files."""
        made = self.look_at(target, job)
        if duration > 2 and made.duration < duration * 0.9 - 1:
            raise Problem(ONLY_A_PART)

    def check_copy(self, job: Job, target: Path, source: Path, info: Info, *, sound: bool) -> None:
        """Look closely at a file that may take the place of ``source``: it needs the same parts and the same length,
        and pictures from its beginning, its middle and its end can be shown."""
        self.check_result(job, target, info.duration)
        made = self.look_at(target, job)
        lost = (info.picture is not None and made.picture is None) or (
            sound and bool(info.sound) and not made.sound
        )
        longer = info.duration > 0 and made.duration > info.duration * 1.1 + 2
        if lost or longer or target.stat().st_size == 0:
            raise Problem(NOT_COMPLETE)
        if made.picture is None:
            return
        for share in (0.0, 0.5, 0.9):
            job.check()
            at = made.duration * share
            try:
                self.frame(target, at, 64)
            except Problem:
                # The picture of some films really ends before their sound.
                if self.has_picture(source, at):
                    raise Problem(NOT_COMPLETE) from None

    def has_picture(self, path: Path, at: float) -> bool:
        try:
            return bool(self.frame(path, at, 64))
        except Problem:
            return False
