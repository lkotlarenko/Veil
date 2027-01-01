# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Suggestions from what somebody wrote down. They only exist for those who asked for them in the settings.

All of this is general knowledge for healthy adults, and the page says so. The numbers come from the World Health
Organization (a body mass index from 18.5 to 24.9), from usual guidance for losing weight slowly (up to one kilogram a
week), for drinking (about 30 ml for each kilogram) and for sleep (7 to 9 hours). Nothing here names an illness, and
whatever could be one leads to a doctor. Nothing is sent anywhere.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from veil.addons.health.checked import MARKS, SLEEP, WATER, WEIGHT
from veil.addons.health.diary import DAY, Diary
from veil.core.i18n import many, number_text, t

WEEK = 7
OLD = 90  # Days after which a weight says little about today.
LOW, HIGH = 18.5, 24.9  # The body mass index of the reference range for adults.
HEIGHTS = (120.0, 230.0)  # In centimetres. Outside of this, the range is not made for anybody.
GENTLE = 1.0  # Kilograms a week.
STEADY = 0.2
FIRST_STEP = 0.95  # Five percent less already does good.
WATER_PER_KILO, WATER_LEAST, WATER_MOST = 30, 1500, 3500
ENOUGH_SLEEP, MUCH_SLEEP = 7.0, 9.0
POUND, INCH = 0.45359237, 2.54


@dataclass
class Tip:
    id: str
    icon: str
    title: str
    lines: list[str]
    # What could be a goal: the measure with its lowest and highest value.
    goal: tuple[str, float | None, float | None] | None = None
    add: str = ""  # A measure that is missing for this.
    care: bool = False  # Something that a doctor should look at.


@dataclass(frozen=True)
class Known:
    """Everything that a suggestion can look at."""

    today: date
    height: float | None
    weights: Mapping[date, float]
    sleep: Mapping[date, float]
    checked: Sequence[date]
    drunk: Mapping[date, float]
    water_goal: float
    water_streak: int
    weight_goal: tuple[float | None, float | None]
    habits: Sequence[Mapping[str, Any]] = field(default_factory=tuple)

    def week(self, values: Mapping[date, float], back: int = 0) -> list[float]:
        """The values of seven days that end ``back`` days before today."""
        end = self.today - timedelta(days=back)
        return [value for day, value in values.items() if end - timedelta(days=WEEK) < day <= end]

    @property
    def weight(self) -> float | None:
        """The average of the last week, or the last value if it is not too old."""
        if week := self.week(self.weights):
            return sum(week) / len(week)
        last = max(self.weights, default=None)
        return self.weights[last] if last and (self.today - last).days <= OLD else None

    @property
    def change(self) -> float | None:
        """Kilograms a week: the average of the last seven days against the seven days before."""
        now, before = self.week(self.weights), self.week(self.weights, WEEK)
        return sum(now) / len(now) - sum(before) / len(before) if len(now) > 1 and len(before) > 1 else None


def known(diary: Diary, habits: Sequence[Mapping[str, Any]]) -> Known:
    today = diary.today()
    height = diary.newest().get("height")
    first = today - timedelta(days=OLD)
    marks = {what: diary.daily(what, date(1900, 1, 1), today) for what in MARKS}
    return Known(
        today, height["value"] if height else None, diary.daily(WEIGHT, first, today), marks[SLEEP],
        sorted({day for days in marks.values() for day in days}), diary.daily(WATER, first, today), diary.water_goal(today),
        diary.water_streak()["now"], diary.goal(WEIGHT, today), [habit for habit in habits if not habit["archived"]],
    )  # fmt: skip


class Advice:
    """Writes the suggestions in the units that the person uses."""

    def __init__(self, known: Known, *, pounds: bool, ounces: bool) -> None:
        self._known, self._pounds, self._ounces = known, pounds, ounces

    def all(self) -> list[Tip]:
        tips = (self._range(), self._trend(), self._water(), self._sleep(), self._going())
        return [tip for tip in tips if tip is not None]

    def _kilos(self, value: float, digits: int = 1) -> str:
        return (
            f"{number_text(value / POUND, digits)} lb" if self._pounds else f"{number_text(value, digits)} kg"
        )

    def _drink(self, value: float) -> str:
        return f"{number_text(round(value / 29.5735295625))} fl oz" if self._ounces else f"{number_text(round(value / 1000, 2), 2)} l"  # fmt: skip

    # --- Weight ---

    def _reference(self) -> tuple[float, float] | None:
        height = self._known.height
        if height is None or not HEIGHTS[0] <= height <= HEIGHTS[1]:
            return None
        square = (height / 100) ** 2
        return LOW * square, HIGH * square

    def _range(self) -> Tip | None:
        weight, title = self._known.weight, t("Your weight range")
        if self._known.height is None:
            return Tip("range", "ruler", title, [t("Write down your height once, and Health shows the usual weight range for it.")], add="height")  # fmt: skip
        reference = self._reference()
        if reference is None:
            return None
        low, high = reference
        height = self._known.height
        tall = f"{number_text(height / INCH, 1)} in" if self._pounds else f"{number_text(height, 1)} cm"
        lines = [t("For adults who are {height} tall, the usual reference range is {low} to {high}.", height=tall, low=self._kilos(low), high=self._kilos(high))]  # fmt: skip
        if weight is None:
            return Tip("range", "scale", title, [*lines, t("Write down your weight to see where you are.")], add=WEIGHT)  # fmt: skip
        said, goal, care = self._kilos(weight), (WEIGHT, round(low, 1), round(high, 1)), False
        if weight < low:
            lines.append(t("Your average of {weight} is below it. That can have many reasons. Please talk to a doctor about it.", weight=said))  # fmt: skip
            care = True
        elif weight <= high:
            lines.append(
                t("Your average of {weight} is inside of it. There is nothing to change.", weight=said)
            )
        else:
            step = max(high, weight * FIRST_STEP)
            goal = (WEIGHT, round(low, 1), round(step, 1))
            lines.append(t("Your average of {weight} is above it. If you want to change that, a small first step is enough: around {step} already does your body good.", weight=said, step=self._kilos(step)))  # fmt: skip
        lines.append(t("The range knows nothing about your muscles, your age or your build."))
        return Tip("range", "scale", title, lines, goal, care=care)

    def _trend(self) -> Tip | None:
        change, weight, reference = self._known.change, self._known.weight, self._reference()
        if weight is None:
            return None
        title = t("How your weight changes")
        if change is None:
            return Tip("trend", "chart-line", title, [t("With at least two weights in each of two weeks, Health shows here how it changes. The average of a week says more than a single day.")])  # fmt: skip
        amount = self._kilos(abs(change))
        if abs(change) < STEADY:
            return Tip("trend", "chart-line", title, [t("Your weight is steady. Ups and downs from day to day are mostly water.")])  # fmt: skip
        lines = [t("You gained about {amount} in a week.", amount=amount) if change > 0 else t("You lost about {amount} in a week.", amount=amount)]  # fmt: skip
        care = False
        if change < 0 and reference and weight < reference[0]:
            lines.append(t("You are already below the usual range. Please talk to a doctor soon."))
            care = True
        elif abs(change) > GENTLE:
            lines.append(t("That is fast. Up to {gentle} a week is gentle on the body, and lasts better. If you did not mean to, please talk to a doctor.", gentle=self._kilos(GENTLE, 0 if not self._pounds else 1)))  # fmt: skip
            care = True
        elif change < 0:
            lines.append(t("That is a gentle pace, one that people can keep."))
            lines += self._until(weight, change)
        return Tip("trend", "chart-line", title, lines, care=care)

    def _until(self, weight: float, change: float) -> list[str]:
        """How long it would take until the goal, if somebody has one that is not below the usual range."""
        high, reference = self._known.weight_goal[1], self._reference()
        if high is None or high >= weight or (reference and high < reference[0]):
            return []
        weeks = round((weight - high) / -change)
        return [many(weeks, "Like this, you reach {goal} in about one week.", "Like this, you reach {goal} in about {n} weeks.", goal=self._kilos(high))] if 0 < weeks <= 104 else []  # fmt: skip

    # --- Water, sleep, and keeping at it ---

    def _water(self) -> Tip:
        title, weight = t("Enough to drink"), self._known.weight
        if weight is None:
            return Tip("water", "glass-water", title, [t("With your weight, Health can suggest how much to drink in a day.")], add=WEIGHT)  # fmt: skip
        aim = min(WATER_MOST, max(WATER_LEAST, round(weight * WATER_PER_KILO / 100) * 100))
        lines = [t("For your weight, about {aim} a day is a good aim. You need more when it is hot or when you do sports.", aim=self._drink(aim))]  # fmt: skip
        week = self._known.week(self._known.drunk)
        reached = sum(value >= self._known.water_goal for value in week)
        if len(week) >= 4 and reached < 2:
            lines.append(t("Your goal of {goal} was hard to reach lately. A smaller one that you do reach helps more, for example {next}.", goal=self._drink(self._known.water_goal), next=self._drink(self._next_step(week))))  # fmt: skip
        elif reached:
            lines.append(many(reached, "You reached your goal on one of the last seven days.", "You reached your goal on {n} of the last seven days."))  # fmt: skip
        lines.append(t("With an illness of the heart or the kidneys, ask your doctor how much is right."))
        return Tip("water", "glass-water", title, lines, (WATER, float(aim), None))

    @staticmethod
    def _next_step(week: Sequence[float]) -> float:
        return round((sum(week) / len(week) + 200) / 100) * 100

    def _sleep(self) -> Tip:
        week, title = self._known.week(self._known.sleep), t("Your sleep")
        if len(week) < 3:
            return Tip("sleep", "moon", title, [t("Write down your sleep on a few days, and Health looks at the average here. Most adults need 7 to 9 hours.")])  # fmt: skip
        mean = sum(week) / len(week)
        lines = [t("You slept {hours} hours a night on average this week. Most adults need 7 to 9.", hours=number_text(round(mean, 1), 1))]  # fmt: skip
        if mean < ENOUGH_SLEEP:
            lines.append(t("Going to bed a quarter of an hour earlier for some days is an easy start. A fixed time helps, too."))  # fmt: skip
        elif mean > MUCH_SLEEP:
            lines.append(t("If you still feel tired, tell your doctor about it."))
        else:
            lines.append(t("That is just right."))
        if max(week) - min(week) >= 3:
            lines.append(t("Your nights differ a lot. The body likes to go to bed and get up at about the same time."))  # fmt: skip
        return Tip("sleep", "moon", title, lines)

    def _going(self) -> Tip:
        lines = []
        days, day = set(self._known.checked), self._known.today
        if day not in days:
            day -= DAY  # Today is not over yet.
        run = 0
        while day in days:
            run, day = run + 1, day - DAY
        if run > 1:
            lines.append(t("You wrote down {n} days in a row.", n=number_text(run)))
        if self._known.water_streak > 1:
            lines.append(t("You drank enough on {n} days in a row.", n=number_text(self._known.water_streak)))
        if self._known.habits:
            best = max(self._known.habits, key=lambda habit: int(habit["days"]))
            if best["days"] > 1:
                lines.append(t("“{habit}”: {n} days. Every one of them counts.", habit=best["name"], n=number_text(best["days"])))  # fmt: skip
        if not lines:
            lines.append(t("Start small: ten seconds in the evening are enough. A missed day is no failure, just go on."))  # fmt: skip
        return Tip("going", "flame", t("Keeping at it"), lines)
