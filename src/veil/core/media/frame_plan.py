# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which frames a new moving picture shows, in which order and for how long. Pure functions, without any picture.

A plan never changes. Every function returns a new one.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from veil.core.i18n import number_text, t
from veil.core.media.animated_files import FOREVER, MAX_FRAMES, MAX_SIDE

STORED = 655_350  # And that a file of any kind can hold.
MAX_PLAYS = 1000
MAX_SOURCES = 200


class PlanError(ValueError):
    """The plan is not possible. The text is for people."""


@dataclass(frozen=True)
class Step:
    """One picture of the result: which file, which of its frames, and for how many milliseconds."""

    source: int
    frame: int
    delay: int


@dataclass(frozen=True)
class Shape:
    """What happens to the picture of every frame, in this order: crop, turn, mirror, resize.

    ``crop`` is left, top, width and height as parts of the picture. ``turn`` is 0, 90, 180 or 270 degrees to the
    right. ``edge`` limits the longer side. ``width`` and ``height`` are an exact size instead; frames with another
    form are placed in the middle of it. ``even`` is for films, which need even numbers.
    """

    crop: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 1.0)
    turn: int = 0
    mirror: bool = False  # Left and right change places.
    flip: bool = False  # Top and bottom change places.
    edge: int = 0
    width: int = 0
    height: int = 0
    even: bool = False

    def cut(self, width: int, height: int) -> tuple[int, int, int, int]:
        """The part that stays, in points."""
        left, top, wide, high = self.crop
        x, y = min(round(left * width), width - 1), min(round(top * height), height - 1)
        return x, y, min(width, max(x + 1, x + round(wide * width))), min(height, max(y + 1, y + round(high * height)))  # fmt: skip

    def size(self, width: int, height: int) -> tuple[int, int]:
        """How large the result gets if the first frame has this size."""
        x, y, right, below = self.cut(width, height)
        wide, high = right - x, below - y
        if self.turn in {90, 270}:
            wide, high = high, wide
        if self.width and self.height:
            wide, high = self.width, self.height
        elif self.edge and max(wide, high) > self.edge:
            scale = self.edge / max(wide, high)
            wide, high = max(1, round(wide * scale)), max(1, round(high * scale))
        if self.even:
            wide, high = max(2, wide // 2 * 2), max(2, high // 2 * 2)
        return wide, high

    def check(self) -> None:
        left, top, wide, high = self.crop
        good = 0 <= left < 1 and 0 <= top < 1 and 0 < wide <= 1 - left + 1e-6 and 0 < high <= 1 - top + 1e-6
        sides = (self.edge, self.width, self.height)
        if not good or self.turn not in {0, 90, 180, 270} or any(not 0 <= side <= MAX_SIDE for side in sides):
            raise PlanError("This crop or size is not possible.")
        if bool(self.width) != bool(self.height):
            raise PlanError("Enter a width and a height.")


@dataclass(frozen=True)
class FramePlan:
    steps: tuple[Step, ...]
    plays: int = FOREVER  # How often the result is shown. 0 is for ever.
    shape: Shape = field(default_factory=Shape)

    @property
    def length(self) -> int:
        """Milliseconds for one round."""
        return sum(step.delay for step in self.steps)

    def task(self) -> dict[str, Any]:
        """What the helper needs to know, as plain values."""
        return {
            "steps": [[step.source, step.frame, step.delay] for step in self.steps],
            "plays": self.plays,
            "shape": vars(self.shape) | {"crop": list(self.shape.crop)},
        }


def _with(plan: FramePlan, steps: Sequence[Step]) -> FramePlan:
    if not steps:
        raise PlanError("At least one frame has to stay.")
    if len(steps) > MAX_FRAMES:
        raise PlanError(t("A moving picture can have up to {most} frames.", most=number_text(MAX_FRAMES)))
    return replace(plan, steps=tuple(steps))


def with_plays(plan: FramePlan, plays: int) -> FramePlan:
    if not 0 <= plays <= MAX_PLAYS:
        raise PlanError(t("Choose up to {most} rounds, or no end.", most=number_text(MAX_PLAYS)))
    return replace(plan, plays=plays)


def keep_every(plan: FramePlan, every: int) -> FramePlan:
    """Leave frames out to make the file smaller. Those that stay are shown longer, so the speed is the same."""
    if every < 1:
        raise PlanError("Choose which frames stay.")
    steps = []
    for place in range(0, len(plan.steps), every):
        group = plan.steps[place : place + every]
        steps.append(replace(group[0], delay=sum(step.delay for step in group)))
    return _with(plan, steps)


def limit_rate(plan: FramePlan, shortest: int) -> FramePlan:
    """Leave out frames until each is shown for at least so many milliseconds. The whole time stays the same."""
    steps: list[Step] = []
    for step in plan.steps:
        if steps and steps[-1].delay < shortest:
            steps[-1] = replace(steps[-1], delay=steps[-1].delay + step.delay)
        else:
            steps.append(step)
    if len(steps) > 1 and steps[-1].delay < shortest:
        last = steps.pop()
        steps[-1] = replace(steps[-1], delay=steps[-1].delay + last.delay)
    return _with(plan, steps)


def storable(plan: FramePlan) -> FramePlan:
    """Times over 65 seconds are only kept in hundredths, because PNG and GIF have two bytes for a time."""
    return _with(
        plan,
        [
            replace(step, delay=min(round(step.delay / 10) * 10, STORED)) if step.delay > 65535 else step
            for step in plan.steps
        ],
    )


def in_hundredths(plan: FramePlan) -> FramePlan:
    """GIF counts in hundredths of a second. Move the ends of the frames to them, so that no time adds up."""
    plan = limit_rate(plan, 20)
    ends, total = [], 0
    for step in plan.steps:
        total += step.delay
        ends.append(round(total / 10) * 10)
    return _with(
        plan,
        [
            replace(step, delay=end - before)
            for step, end, before in zip(plan.steps, ends, [0, *ends], strict=False)
        ],
    )


def check(plan: FramePlan, frames: Sequence[int]) -> None:
    """Compare a plan with the files that it uses. ``frames`` says how many each of them has."""
    if not plan.steps or len(plan.steps) > MAX_FRAMES or not 0 <= plan.plays <= 65535:
        raise PlanError(t("A moving picture can have up to {most} frames.", most=number_text(MAX_FRAMES)))
    if len(frames) > MAX_SOURCES:
        raise PlanError(t("Use up to {most} files at once.", most=MAX_SOURCES))
    for step in plan.steps:
        if not 0 <= step.source < len(frames) or not 0 <= step.frame < frames[step.source] or step.delay < 1:
            raise PlanError("A frame of this moving picture does not exist.")
    plan.shape.check()
