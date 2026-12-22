# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Runs FFmpeg on checked files of this computer, and on nothing else.

A file can look like a video and be a list of other files or addresses to open. So
FFmpeg may only use the ways to read listed here: no network, no playlists.
"""

from __future__ import annotations

import json
import math
import os
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.jobs import Job, Stopped
from veil.core.process import ProcessError

ONLY_FILES = ("-protocol_whitelist", "file", "-format_whitelist",
              "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mpegts,mp3,aac,flac,wav,ogg")  # fmt: skip
PROBE_TIMEOUT = 20.0
MAX_REMEMBERED = 500
MAX_SIDE = 16384
UNREADABLE = "This file could not be read. It may be damaged."
# Films in HDR look grey on normal screens unless their brightness is converted.
_TONE_MAP = "zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv"
_HDR = {"smpte2084", "arib-std-b67"}
_SHOWN = (
    "format=duration,bit_rate:stream=codec_type,codec_name,width,height,pix_fmt,avg_frame_rate,bit_rate,"
    "sample_aspect_ratio,color_transfer,duration,channels:stream_disposition=attached_pic:stream_side_data=rotation"
)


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


@dataclass(frozen=True)
class Info:
    duration: float
    size: int
    picture: Picture | None
    sound: str  # The codec, or an empty text.
    sound_bits: int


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
        )  # fmt: skip
    return Info(duration, size, picture, str(sound.get("codec_name", "")), int(sound_bits))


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
        options = ["-hide_banner", "-v", "error", *ONLY_FILES, "-of", "json", "-show_entries", _SHOWN]
        try:
            result = self._context.run(
                job, self._program("ffprobe"), [*options, "-i", _file(path)], timeout=PROBE_TIMEOUT
            )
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

    def _has_filter(self, name: str) -> bool:
        result = self._context.run(
            None, self._program("ffmpeg"), ["-hide_banner", "-v", "error", "-filters"], timeout=PROBE_TIMEOUT
        )
        return name.encode() in result.output.split()

    def picture_filter(self, info: Info, width: int, height: int) -> list[str]:
        """Return options for this size and colours that every player knows."""
        steps = [f"scale={width}:{height}:flags=lanczos", "setsar=1", "format=yuv420p"]
        if info.picture and info.picture.hdr and self._has_filter("zscale"):
            steps.insert(0, _TONE_MAP)
        return ["-vf", ",".join(steps)]

    def write(
        self,
        job: Job,
        source: Path | Sequence[Path],
        target: Path | None,
        options: Sequence[str],
        *,
        duration: float,
        tell: Callable[[float], None],
        limit: int = 0,
    ) -> None:
        """Make ``target`` from one or more files. Without a target, only the measurements of ``options`` are made.

        ``options`` come from Veil's own code. Raises TooLarge once the result has more than ``limit`` bytes.
        """
        progress = _Progress(job, duration, tell, limit)
        sources = [source] if isinstance(source, Path) else source
        inputs = [part for path in sources for part in (*ONLY_FILES, "-i", _file(path))]
        command = [
            "-hide_banner", "-nostdin", "-v", "error", "-progress", "pipe:1", "-stats_period", "0.5",
            *inputs, "-sn", "-dn", *options,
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
            raise Problem("Only a part of this file could be read. It may be damaged.")


def threads() -> str:
    """Leave one core for the rest of the computer."""
    return str(max(1, min(16, (os.cpu_count() or 2) - 1)))
