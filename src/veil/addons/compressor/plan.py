# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Decides how strongly a file is compressed, and guesses its size before the work starts."""

from __future__ import annotations

from dataclasses import dataclass

from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.media.animated import Moving
from veil.core.media.ffmpeg import Info, Picture

MEGABYTE = 1_000_000
MIN_TARGET, MAX_TARGET = 1, 4000
MUXING = 0.97  # A part of the size goes into the container.
MIN_PICTURE_BITS = 90_000
SOUND_STEPS = (128_000, 96_000, 64_000, 48_000, 32_000)
SHORT_SIDES = (1080, 720, 540, 360, 240)
BITS_PER_POINT = 0.045  # Below this, a smaller picture looks better than a blurred one.


@dataclass(frozen=True)
class Preset:
    crf: int
    short_side: int  # Of a video. 0 keeps the size.
    max_rate: int
    sound_bits: int
    edge: int  # The longer side of a picture. 0 keeps the size.
    quality: int
    bits_per_point: float  # What x264 usually needs with this crf.


PRESETS = {
    "small": Preset(28, 720, 30, 96_000, 1920, 70, 0.045),
    "balanced": Preset(25, 1080, 60, 128_000, 3200, 80, 0.06),
    "high": Preset(21, 0, 120, 192_000, 0, 88, 0.1),
}


@dataclass(frozen=True)
class Motion:
    """How a moving picture becomes smaller."""

    scale: float  # Of the longer side.
    edge: int  # The longest that side may be. 0 has no limit.
    shortest: int  # Milliseconds for each frame. Some of a faster picture are left out.
    colours: int  # Of a GIF.
    quality: int  # Of a WebP.
    dither: str = "pattern"

    def longer_side(self, found: Moving) -> int:
        longer = max(found.width, found.height)
        return max(MIN_EDGE, round(min(longer * self.scale, self.edge or longer)))

    def guess(self, found: Moving) -> int:
        """The size of the result, roughly. How much frames differ from each other is not known here."""
        scale = min(1.0, self.longer_side(found) / max(found.width, found.height))
        kept = min(1.0, found.length / found.frames / self.shortest)
        colours = {256: 0.95, 128: 0.8, 64: 0.65}.get(self.colours, 0.5)
        share = colours if found.kind == "gif" else 0.25 if found.kind == "png" else 0.5 + self.quality / 200
        return int(found.size * scale**1.8 * kept**0.8 * share)


MIN_EDGE = 64
MOTIONS = {
    "small": Motion(1, 480, 66, 64, 60),
    "balanced": Motion(1, 800, 40, 128, 75),
    "high": Motion(1, 0, 20, 256, 86),
}
# For a certain size, one after the other until the file is small enough.
STEPS = (
    MOTIONS["high"], Motion(1, 0, 40, 128, 78), Motion(0.8, 0, 50, 128, 72), Motion(0.65, 0, 66, 64, 68),
    Motion(0.5, 0, 66, 64, 60), Motion(0.4, 0, 80, 64, 55), Motion(0.3, 0, 100, 32, 50), Motion(0.2, 0, 125, 32, 45),
)  # fmt: skip


@dataclass(frozen=True)
class Size:
    width: int
    height: int


def shrink(picture: Picture, short_side: int) -> Size:
    """Return even numbers, as H.264 needs them. Nothing becomes larger."""
    scale = min(1.0, short_side / min(picture.width, picture.height)) if short_side else 1.0
    return Size(*(max(2, round(side * scale / 2) * 2) for side in (picture.width, picture.height)))


@dataclass(frozen=True)
class TargetPlan:
    picture_bits: int
    sound_bits: int
    size: Size | None


def plan_target(info: Info, target: int) -> TargetPlan:
    """Divide a wanted size between picture and sound."""
    if info.duration <= 0:
        raise Problem("The length of this file is unknown, so it cannot get a certain size.")
    total = target * 8 * MUXING / info.duration
    if info.picture is None:
        sound = min(int(total), 192_000)
        if sound < SOUND_STEPS[-1]:
            raise Problem(too_long(info, SOUND_STEPS[-1]))
        return TargetPlan(0, sound, None)
    sound = 0
    if info.sound:
        sound = next((step for step in SOUND_STEPS if step <= total * 0.2), SOUND_STEPS[-1])
    bits = int(total - sound)
    if bits < MIN_PICTURE_BITS:
        raise Problem(too_long(info, MIN_PICTURE_BITS + sound))
    rate = min(info.picture.rate, 30.0)
    for side in SHORT_SIDES:
        size = shrink(info.picture, side)
        if bits / (size.width * size.height * rate) >= BITS_PER_POINT:
            break
    return TargetPlan(bits, sound, size)


def too_long(info: Info, bits: int) -> str:
    smallest = max(1, round(bits * info.duration / 8 / MUXING / MEGABYTE + 0.5))
    return t("This file is too long for this size. It needs at least {smallest} MB.", smallest=smallest)


def guess(info: Info, preset: Preset) -> int:
    """Guess the size after compressing. Films differ a lot, so this is only a rough number."""
    sound = min(info.sound_bits, preset.sound_bits) if info.sound else 0
    bits = 0.0
    if picture := info.picture:
        size = shrink(picture, preset.short_side)
        points = size.width * size.height
        rate = min(picture.rate, preset.max_rate)
        bits = points * 30 * (rate / 30) ** 0.6 * preset.bits_per_point * (2_073_600 / points) ** 0.25
        smaller = (points / (picture.width * picture.height)) ** 0.75
        bits = min(bits, picture.bits * smaller * 0.9) if picture.bits else bits
    return min(info.size, int((bits + sound) * info.duration / 8 / MUXING))
