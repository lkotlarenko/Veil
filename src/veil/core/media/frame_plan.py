# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which frames a new moving picture shows, in which order and for how long. Pure functions, without any picture.

A plan never changes. Every function returns a new one, so a page can take a step back by keeping the old one.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from veil.core.i18n import number_text, t
from veil.core.media.animated_files import FOREVER, MAX_FRAMES, MAX_SIDE, TOO_SHORT

LONGEST = 60_000  # Milliseconds that one frame may stay.
STORED = 655_350  # And that a file of any kind can hold.
SHORTEST = TOO_SHORT + 1  # Browsers show everything below for much longer.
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


def of_pictures(count: int, delay: int = 500) -> FramePlan:
    """One frame from each of so many files."""
    return FramePlan(tuple(Step(source, 0, _delay(delay)) for source in range(count)))


def _delay(value: float) -> int:
    return max(SHORTEST, min(round(value), LONGEST))


def _places(plan: FramePlan, places: Collection[int] | None) -> set[int]:
    """The chosen places. None means all of them."""
    if places is None:
        return set(range(len(plan.steps)))
    if not places or any(not 0 <= place < len(plan.steps) for place in places):
        raise PlanError("Choose at least one frame.")
    return set(places)


def _with(plan: FramePlan, steps: Sequence[Step]) -> FramePlan:
    if not steps:
        raise PlanError("At least one frame has to stay.")
    if len(steps) > MAX_FRAMES:
        raise PlanError(t("A moving picture can have up to {most} frames.", most=number_text(MAX_FRAMES)))
    return replace(plan, steps=tuple(steps))


def trim(plan: FramePlan, first: int, last: int) -> FramePlan:
    """Keep the frames from ``first`` to ``last``, both included."""
    if not 0 <= first <= last < len(plan.steps):
        raise PlanError("Choose a first and a last frame.")
    return _with(plan, plan.steps[first : last + 1])


def delete(plan: FramePlan, places: Collection[int]) -> FramePlan:
    gone = _places(plan, places)
    return _with(plan, [step for place, step in enumerate(plan.steps) if place not in gone])


def duplicate(plan: FramePlan, places: Collection[int]) -> FramePlan:
    """Show the chosen frames twice, each copy right behind its frame."""
    twice = _places(plan, places)
    return _with(plan, [step for place, step in enumerate(plan.steps) for _ in range(1 + (place in twice))])


def move(plan: FramePlan, places: Collection[int], to: int) -> FramePlan:
    """Put the chosen frames together in front of the frame that is at ``to`` now. The end is ``len(plan.steps)``."""
    chosen = _places(plan, places)
    if not 0 <= to <= len(plan.steps):
        raise PlanError("Choose a place for the frames.")
    before = [step for place, step in enumerate(plan.steps) if place < to and place not in chosen]
    after = [step for place, step in enumerate(plan.steps) if place >= to and place not in chosen]
    return _with(plan, [*before, *(plan.steps[place] for place in sorted(chosen)), *after])


def set_delay(plan: FramePlan, delay: float, places: Collection[int] | None = None) -> FramePlan:
    chosen = _places(plan, places)
    return _with(
        plan,
        [
            replace(step, delay=_delay(delay)) if place in chosen else step
            for place, step in enumerate(plan.steps)
        ],
    )


def set_rate(plan: FramePlan, rate: float) -> FramePlan:
    """The same number of frames each second for all. The time of 30 a second is 33 and 34 milliseconds in turns."""
    if not 0 < rate <= 1000 / SHORTEST:
        raise PlanError("Choose between 1 and 90 frames each second.")
    ends = [round((place + 1) * 1000 / rate) for place in range(len(plan.steps))]
    return _with(
        plan,
        [
            replace(step, delay=_delay(end - before))
            for step, end, before in zip(plan.steps, ends, [0, *ends], strict=False)
        ],
    )


def change_speed(plan: FramePlan, factor: float, places: Collection[int] | None = None) -> FramePlan:
    """2 is twice as fast."""
    if not 0.1 <= factor <= 10:
        raise PlanError("Choose a speed between 0.1 and 10.")
    chosen = _places(plan, places)
    return _with(
        plan,
        [
            replace(step, delay=_delay(step.delay / factor)) if place in chosen else step
            for place, step in enumerate(plan.steps)
        ],
    )


def reverse(plan: FramePlan) -> FramePlan:
    return _with(plan, plan.steps[::-1])


def boomerang(plan: FramePlan) -> FramePlan:
    """Forth and back. The first and the last frame are not shown twice in a row, also when it starts again."""
    return _with(plan, [*plan.steps, *plan.steps[-2:0:-1]])


def with_plays(plan: FramePlan, plays: int) -> FramePlan:
    if not 0 <= plays <= MAX_PLAYS:
        raise PlanError(t("Choose up to {most} rounds, or no end.", most=number_text(MAX_PLAYS)))
    return replace(plan, plays=plays)


def join(first: FramePlan, second: FramePlan) -> FramePlan:
    """Show the second one after the first one. Their steps already name different files."""
    return _with(first, [*first.steps, *second.steps])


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
