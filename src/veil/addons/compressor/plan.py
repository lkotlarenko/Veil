# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Decides how strongly a file is compressed, and guesses its size before the work starts."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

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
BEST, WORST = 14, 38  # The scale of the quality: the CRF of H.264. The other formats are translated from it.
COPY, NO_SOUND = "copy", "none"
SOUNDS = ("aac", "opus", COPY, NO_SOUND)
SOUND_BITS = {"aac": 160_000, "opus": 112_000}
PICTURES = ("auto", "jpg", "webp", "avif")
CODECS = ("h264", "hevc", "av1", "vp9")
NEEDED = {"h264": 1.0, "hevc": 0.7, "av1": 0.6, "vp9": 0.7}  # Bits for the same picture, roughly.
MIN_SIDE, MAX_SIDE = 120, 4320
MAX_RATE = 240


@dataclass(frozen=True)
class Wishes:
    """Everything that somebody chose for a group of files."""

    preset: str = "balanced"
    target: int = 0  # Megabytes. 0 stands for a quality.
    details: bool = True
    codec: str = "h264"
    quality: int = 25  # See BEST and WORST.
    short_side: int = 1080  # Of a video. 0 keeps the size.
    max_rate: int = 60  # 0 keeps all pictures of a video.
    sound: str = "aac"
    sound_bits: int = 128_000
    graphics: bool = False  # Let the graphics card do it.
    picture: str = "auto"
    edge: int = 3200  # The longer side of a picture. 0 keeps the size.
    picture_quality: int = 80


PRESETS = {
    "small": Wishes("small", quality=28, short_side=720, max_rate=30, sound_bits=96_000, edge=1920, picture_quality=70),
    "balanced": Wishes(),
    "high": Wishes("high", quality=18, short_side=0, max_rate=0, sound_bits=192_000, edge=0, picture_quality=90),
    "archive": Wishes("archive", codec="hevc", quality=20, short_side=0, max_rate=0, sound=COPY, edge=0,
                      picture_quality=88),
    "target": Wishes("target", max_rate=30, quality=21, short_side=0, edge=0, picture_quality=88),
}  # fmt: skip


def own_wishes(quality: int, short_side: int, **others: Any) -> Wishes:
    """What somebody set by hand. Pictures follow the quality and the size that were meant for videos."""
    return Wishes(
        "custom", quality=quality, short_side=short_side, edge=round(short_side * 8 / 3),
        picture_quality=max(40, min(95, round(90 - (quality - 18) * 2))), **others,
    )  # fmt: skip


FIXES = ("again", "stronger", "format", "sound", "size")


def stronger(wishes: Wishes) -> str:
    """The fix for a file that did not get smaller, if there is one."""
    return "stronger" if not wishes.target and (wishes.quality < WORST or wishes.picture_quality > 40) else ""


def with_fix(wishes: Wishes, fix: str) -> Wishes:
    """The settings after somebody chose what should be different for a file that did not work."""
    if fix == "stronger":
        return replace(wishes, preset="custom", quality=min(WORST, wishes.quality + 5), picture_quality=max(40, wishes.picture_quality - 15))  # fmt: skip
    if fix == "format":
        return replace(wishes, codec="h264")
    if fix == "sound":
        return replace(wishes, sound="aac", sound_bits=SOUND_BITS["aac"])
    if fix == "size":
        return replace(PRESETS["small"], details=wishes.details)
    return wishes


def check_fixes(given: object) -> dict[str, str]:
    """What a page sent: one fix for some of the files."""
    if given is None:
        return {}
    if not isinstance(given, dict) or not all(
        isinstance(ref, str) and fix in FIXES for ref, fix in given.items()
    ):
        raise Problem("Choose what should be different this time.")
    return dict(given)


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


def motion_of(wishes: Wishes) -> Motion:
    """How a picture that moves gets smaller."""
    if wishes.preset in MOTIONS:
        return MOTIONS[wishes.preset]
    kind = "high" if wishes.quality <= 22 else "balanced" if wishes.quality <= 27 else "small"
    return replace(MOTIONS[kind], edge=wishes.edge)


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


def plan_target(info: Info, target: int, wishes: Wishes = PRESETS["target"]) -> TargetPlan:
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
    if info.sound and wishes.sound == COPY and info.sound_bits <= total * 0.4:
        sound = info.sound_bits
    elif info.sound and wishes.sound != NO_SOUND:
        sound = next((step for step in SOUND_STEPS if step <= total * 0.2), SOUND_STEPS[-1])
    bits = int(total - sound)
    if bits < MIN_PICTURE_BITS:
        raise Problem(too_long(info, MIN_PICTURE_BITS + sound))
    rate = min(info.picture.rate, wishes.max_rate or MAX_RATE)
    size = shrink(info.picture, wishes.short_side)
    for side in SHORT_SIDES:
        if wishes.short_side and side > wishes.short_side:
            continue
        size = shrink(info.picture, side)
        if bits / (size.width * size.height * rate) >= BITS_PER_POINT * NEEDED[wishes.codec]:
            break
    return TargetPlan(bits, sound, size)


def too_long(info: Info, bits: int) -> str:
    smallest = max(1, round(bits * info.duration / 8 / MUXING / MEGABYTE + 0.5))
    return t("This file is too long for this size. It needs at least {smallest} MB.", smallest=smallest)


def sound_bits_of(info: Info, wishes: Wishes) -> int:
    if not info.sound or (wishes.sound == NO_SOUND and info.picture):
        return 0
    return (
        info.sound_bits
        if wishes.sound == COPY and info.picture
        else min(max(info.sound_bits, 32_000), wishes.sound_bits)
    )


def guess(info: Info, wishes: Wishes) -> int:
    """Guess the size after compressing. Films differ a lot, so this is only a rough number."""
    bits = 0.0
    if picture := info.picture:
        size = shrink(picture, wishes.short_side)
        points = size.width * size.height
        rate = min(picture.rate, wishes.max_rate or MAX_RATE)
        for_point = (
            0.06 * 2 ** ((25 - wishes.quality) / 6) * NEEDED[wishes.codec] * (1.4 if wishes.graphics else 1)
        )
        bits = points * 30 * (rate / 30) ** 0.6 * for_point * (2_073_600 / points) ** 0.25
        smaller = (points / (picture.width * picture.height)) ** 0.75
        bits = min(bits, picture.bits * smaller * 0.9) if picture.bits else bits
    return min(info.size, int((bits + sound_bits_of(info, wishes)) * info.duration / 8 / MUXING))
