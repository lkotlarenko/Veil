# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Turns the measurements of a quality check into a verdict and a suggestion."""

from __future__ import annotations

import json
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Any

from veil.addons.compressor.plan import BEST, MAX_TARGET, WORST, Wishes

VMAF, SSIM = "vmaf", "ssim"
# The worst value for each rating, from 0 to 100 for VMAF.
RATINGS = (("transparent", 95.0), ("excellent", 90.0), ("good", 80.0), ("noticeable", 70.0), ("poor", 0.0))
# SSIM uses another scale. These are the values that such videos usually have.
_SAME = ((0.0, 0.0), (0.85, 60.0), (0.90, 70.0), (0.94, 80.0), (0.97, 90.0), (0.985, 95.0), (1.0, 100.0))
TOO_POOR, TOO_POOR_ONCE, MORE_THAN_ENOUGH, WORTH_IT = 80.0, 65.0, 96.0, 0.95
AIM = 90.0
FOR_ONE_STEP = 2.0  # So much better gets a video with each step of the quality, roughly.
_SSIM_LINE = re.compile(rb"^n:(\d+) .*All:([0-9.]+)", re.MULTILINE)
_PSNR_LINE = re.compile(rb"^n:(\d+) .*psnr_avg:([0-9.]+|inf)", re.MULTILINE)
BEST_PSNR = 100.0  # For pictures that are exactly the same.


@dataclass(frozen=True)
class Marks:
    """One number for each picture that was compared, and which picture that was."""

    numbers: tuple[int, ...]
    values: tuple[float, ...]


def read_vmaf(data: bytes) -> Marks:
    """Read what libvmaf wrote. Raises ValueError if it is something else."""
    try:
        frames = json.loads(data)["frames"]
        pairs = [(int(frame["frameNum"]), float(frame["metrics"]["vmaf"])) for frame in frames]
    except (KeyError, TypeError) as exc:
        raise ValueError("Not a report of VMAF.") from exc
    return _marks((number, min(100.0, max(0.0, value))) for number, value in pairs)


def read_ssim(data: bytes) -> Marks:
    return _marks((int(number) - 1, min(1.0, float(value))) for number, value in _SSIM_LINE.findall(data))


def read_psnr(data: bytes) -> Marks:
    return _marks(
        (int(number) - 1, min(BEST_PSNR, float(value))) for number, value in _PSNR_LINE.findall(data)
    )


def _marks(pairs: Any) -> Marks:
    good = [(number, value) for number, value in pairs if math.isfinite(value)]
    if not good:
        raise ValueError("Nothing was measured.")
    return Marks(tuple(number for number, _ in good), tuple(value for _, value in good))


def like_vmaf(ssim: float) -> float:
    """Where an SSIM belongs on the scale from 0 to 100, so that both get the same words."""
    for (low, start), (high, end) in pairwise(_SAME):
        if ssim <= high:
            return start + (end - start) * (max(ssim, low) - low) / (high - low)
    return 100.0


def summary(values: Sequence[float]) -> dict[str, float]:
    """The mean, the lowest value, and the one that 95 of 100 pictures reach."""
    ordered = sorted(values)
    fifth = ordered[min(len(ordered) - 1, int(len(ordered) * 0.05))]
    return {"mean": sum(ordered) / len(ordered), "lowest": ordered[0], "fifth": fifth}


def rating(score: float) -> str:
    return next(name for name, least in RATINGS if score >= least)


def advise(mean: float, lowest: float, before: int, after: int, wishes: Wishes) -> dict[str, Any]:
    """Say whether the settings are good, and which ones would be better. The scale is that of VMAF.

    ``kind`` is ``poor``, ``useless`` (hardly smaller), ``wasteful`` (better than anybody sees) or ``good``.
    """
    small = after < before * WORTH_IT
    if mean < TOO_POOR or lowest < TOO_POOR_ONCE:
        if not small:
            return {"kind": "useless", "better": {}}
        return {"kind": "poor", "better": _better(max(AIM - mean, 72 - lowest, 4.0), wishes)}
    if not small:
        smaller = _smaller(mean, wishes) if mean > MORE_THAN_ENOUGH else {}
        return {"kind": "useless", "better": smaller}
    if mean > MORE_THAN_ENOUGH + 1 and after > before * 0.6 and wishes.preset not in {"high", "archive"}:
        return {"kind": "wasteful", "better": _smaller(mean, wishes)}
    return {"kind": "good", "better": {}}


def _better(missing: float, wishes: Wishes) -> dict[str, int]:
    if wishes.target:
        # Ten points more need about half as many bits again.
        return {
            "target": min(
                MAX_TARGET, max(wishes.target + 1, round(wishes.target * min(3.0, 1 + missing / 20)))
            )
        }
    quality = max(BEST, wishes.quality - max(2, math.ceil(missing / FOR_ONE_STEP)))
    if quality < wishes.quality and (wishes.quality > 20 or not wishes.short_side):
        return {"quality": quality}
    # The quality is high already, so the smaller picture is what costs the details.
    larger = {480: 720, 720: 1080}.get(wishes.short_side, 0)
    return {"short_side": larger} if wishes.short_side else {}


def _smaller(mean: float, wishes: Wishes) -> dict[str, int]:
    if wishes.target:
        return {"target": max(1, round(wishes.target * 0.7))} if wishes.target > 1 else {}
    quality = min(WORST, wishes.quality + max(2, min(6, round((mean - 93) / FOR_ONE_STEP) + 1)))
    return {"quality": quality} if quality > wishes.quality else {}
