# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The formats of a video, and the parts of this computer that can write them.

FFmpeg lists encoders for graphics cards that are not in this computer. So each of them has to write one small
picture before Veil offers it. The answers are remembered for a day.
"""

from __future__ import annotations

import json
import secrets
import sys
import threading
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from veil.addons.compressor.plan import CODECS, Size
from veil.core.media.ffmpeg import FFmpeg
from veil.security.files import write_private

PROCESSOR = {"h264": "libx264", "hevc": "libx265", "av1": "libsvtav1", "vp9": "libvpx-vp9"}
ENDINGS = {"h264": ".mp4", "hevc": ".mp4", "av1": ".mp4", "vp9": ".webm"}
# What may be put into each kind of file without encoding it again.
KEEPS_SOUND = {".mp4": {"aac", "mp3", "opus", "ac3", "eac3", "alac", "flac"}, ".webm": {"opus", "vorbis"}}
REMEMBERED = 24 * 3600.0
MOST_DEVICES = 4
CARDS = Path("/dev/dri")
_FAMILIES = {
    "linux": ("nvenc", "vaapi", "qsv"),
    "win32": ("nvenc", "amf", "qsv"),
    "darwin": ("videotoolbox",),
}
_LISTED = {"nvenc": ("h264", "hevc", "av1"), "vaapi": ("h264", "hevc", "av1"), "qsv": ("h264", "hevc", "av1"),
           "amf": ("h264", "hevc", "av1"), "videotoolbox": ("h264", "hevc")}  # fmt: skip


def crf(codec: str, quality: int) -> int:
    """The number that the program for this format needs for the same quality as H.264 with ``quality``."""
    return {
        "h264": quality,
        "hevc": quality + 1,
        "av1": round(quality * 1.7 - 4),
        "vp9": round(quality * 1.7 - 3),
    }[codec]


@dataclass(frozen=True)
class Encoder:
    """What writes a format. ``family`` is empty for the processor, and ``device`` only needed on Linux."""

    codec: str
    family: str = ""
    device: str = ""

    @property
    def name(self) -> str:
        return f"{self.codec}_{self.family}" if self.family else PROCESSOR[self.codec]

    @property
    def two_passes(self) -> bool:
        return not self.family

    def fit(self, size: Size) -> Size:
        """Some cards write AV1 only in blocks, and would leave a strange border on other sizes."""
        if self.codec != "av1" or self.family not in {"vaapi", "amf"}:
            return size
        if (size.width % 64 == 0 and size.height % 16 == 0) or min(size.width, size.height) < 128:
            return size
        shape = size.width / size.height
        widths = range(size.width // 64 * 64, max(64, int(size.width * 0.85)) - 1, -64)
        found = [
            Size(width, min(size.height // 16, max(1, round(width / shape / 16))) * 16) for width in widths
        ]
        return min(
            found or [Size(size.width // 64 * 64, size.height // 16 * 16)],
            key=lambda item: 2 * abs(item.width / item.height / shape - 1) + 1 - item.width / size.width,
        )

    def before(self) -> list[str]:
        """The options that open the card."""
        if self.family != "vaapi":
            return []
        return ["-init_hw_device", f"vaapi=card:{self.device}", "-filter_hw_device", "card"]

    def colours(self) -> str:
        """The last steps of the filter: colours that every player knows, in the memory where they are needed."""
        return {"": "format=yuv420p", "vaapi": "format=nv12,hwupload"}.get(self.family, "format=nv12")

    def with_quality(self, quality: int, threads: str) -> list[str]:
        """``quality`` is the CRF of H.264. The numbers for the others were compared with VMAF, see docs/BENCHMARKS.md."""
        if not self.family:
            extra = ["-b:v", "0"] if self.codec == "vp9" else []
            return [*self._common(threads), "-crf", str(crf(self.codec, quality)), *extra]
        fine = str(max(10, min(220, round(quality * 7.6 - 45))))  # AV1 counts up to 255 here.
        plain = str(quality + {"h264": 2, "hevc": 6, "av1": 4}[self.codec])
        how = {
            "vaapi": ["-rc_mode", "CQP", "-global_quality", fine if self.codec == "av1" else plain],
            "amf": ["-rc", "cqp", *(option for kind in "ip" for option in (f"-qp_{kind}", fine if self.codec == "av1" else plain))],
            "nvenc": ["-rc", "vbr", "-cq", str(round(quality * 1.5 + 1)) if self.codec == "av1" else str(quality + 2), "-b:v", "0"],
            "qsv": ["-global_quality", str(quality + {"h264": 1, "hevc": 3, "av1": 4}[self.codec])],
            "videotoolbox": ["-q:v", str(max(20, min(90, round(112 - quality * 2.1))))],
        }  # fmt: skip
        return [*self._common(threads), *how[self.family]]

    def with_bits(self, bits: int, threads: str) -> list[str]:
        """Options for so many bits per second."""
        if not self.family:
            return [*self._common(threads), "-b:v", str(bits)]
        how = {"vaapi": ["-rc_mode", "VBR"], "amf": ["-rc", "vbr_peak"], "nvenc": ["-rc", "vbr"]}.get(
            self.family, []
        )
        return [
            *self._common(threads),
            *how,
            "-b:v",
            str(bits),
            "-maxrate",
            str(int(bits * 1.4)),
            "-bufsize",
            str(bits * 2),
        ]

    def _common(self, threads: str) -> list[str]:
        usual = {
            "libx264": ["-preset", "medium"], "libx265": ["-preset", "medium"], "libsvtav1": ["-preset", "7"],
            "libvpx-vp9": ["-row-mt", "1", "-deadline", "good", "-cpu-used", "4"],
        }.get(self.name) or {"nvenc": ["-preset", "p5", "-tune", "hq"], "amf": ["-quality", "quality"],
                             "qsv": ["-preset", "slow"]}.get(self.family, [])  # fmt: skip
        own = {
            "libsvtav1": ["-svtav1-params", f"lp={min(6, int(threads))}"],
            "libx265": ["-x265-params", f"log-level=error:pools={threads}"],
        }.get(self.name, [])
        # Players of Apple only know HEVC by this name.
        named = ["-tag:v", "hvc1"] if self.codec == "hevc" else []
        if named and self.family == "vaapi":
            named += [
                "-bsf:v",
                "extract_extradata",
            ]  # Without it, the file describes another video than the one in it.
        return ["-c:v", self.name, *usual, *own, *named]


class Encoders:
    """Knows which formats can be written on this computer."""

    def __init__(self, ffmpeg: FFmpeg, memory: Path, now: Callable[[], float] = time.time) -> None:
        self._ffmpeg = ffmpeg
        self._memory = memory
        self._now = now
        self._lock = threading.Lock()
        self._known: tuple[str, list[str], dict[str, Encoder]] | None = None

    def formats(self) -> list[str]:
        """The formats that the processor can write."""
        return self._look()[1]

    def cards(self) -> dict[str, Encoder]:
        """For each format, what in the graphics card can write it."""
        return self._look()[2]

    def choose(self, codec: str, graphics: bool) -> Encoder:
        return (self.cards().get(codec) if graphics else None) or Encoder(codec)

    def distrust(self, encoder: Encoder) -> None:
        """A card failed with a real video. Do not offer it again until it is tried out anew."""
        with self._lock:
            if self._known and self._known[2].get(encoder.codec) == encoder:
                key, formats, cards = self._known
                self._known = key, formats, {codec: item for codec, item in cards.items() if item != encoder}
                self._write()

    def _look(self) -> tuple[str, list[str], dict[str, Encoder]]:
        with self._lock:
            key = self._ffmpeg.identity()
            if self._known is None or self._known[0] != key:
                self._known = self._read(key) or self._try_all(key)
                self._write()
            return self._known

    def _try_all(self, key: str) -> tuple[str, list[str], dict[str, Encoder]]:
        listed = self._ffmpeg.encoders()
        formats = [codec for codec in CODECS if PROCESSOR[codec] in listed]
        wanted = [encoder for encoder in candidates() if encoder.name in listed]
        with ThreadPoolExecutor(4, "encoders") as pool:
            works = list(pool.map(self.works, wanted))
        cards: dict[str, Encoder] = {}
        for encoder, good in zip(wanted, works, strict=True):
            if good:
                cards.setdefault(encoder.codec, encoder)
        return key, formats, cards

    def works(self, encoder: Encoder) -> bool:
        """Let it write a small video, with the same options as for a real one."""
        options = [
            *encoder.before(),
            "-vf",
            encoder.colours(),
            *encoder.with_quality(25, "1"),
        ]
        path = self._memory.with_name(f"{encoder.name}-{secrets.token_hex(4)}.mp4")
        return self._ffmpeg.try_out(options, path)

    # --- Memory ---

    def _read(self, key: str) -> tuple[str, list[str], dict[str, Encoder]] | None:
        try:
            if self._memory.stat().st_size > 10_000:
                return None
            data = json.loads(self._memory.read_text("utf-8"))
            if data["key"] != key or not 0 <= self._now() - data["time"] < REMEMBERED:
                return None
            real = {encoder.codec + encoder.family + encoder.device: encoder for encoder in candidates()}
            cards = {encoder.codec: encoder for name in data["cards"] if (encoder := real.get(name))}
            return key, [codec for codec in CODECS if codec in data["formats"]], cards
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _write(self) -> None:
        if self._known is None:
            return
        key, formats, cards = self._known
        data = {"key": key, "time": self._now(), "formats": formats,
                "cards": [card.codec + card.family + card.device for card in cards.values()]}  # fmt: skip
        write_private(self._memory, json.dumps(data).encode())


def candidates(platform: str = sys.platform, cards: Path = CARDS) -> Sequence[Encoder]:
    """Every encoder that a computer like this one could have, the best ones first."""
    try:
        devices = sorted(str(path) for path in cards.glob("renderD[0-9]*") if path.name[7:].isdigit())[
            :MOST_DEVICES
        ]
    except OSError:
        devices = []
    return [
        Encoder(codec, family, device)
        for family in _FAMILIES.get(platform, ())
        for codec in _LISTED[family]
        for device in (devices if family == "vaapi" else [""])
    ]
