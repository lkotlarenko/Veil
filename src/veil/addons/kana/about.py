# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What Veil knows about this addon before somebody opens it."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from veil.core.database import Migration
from veil.core.described import Described, Later
from veil.core.i18n import N
from veil.core.measures import Measure
from veil.core.notifications.notes import Topic

if TYPE_CHECKING:
    from veil.core.contract import Addon


STREAK = "streak"  # The topic of the reminder, and its key.


def _tables() -> Sequence[Migration]:
    from veil.addons.kana.progress import MIGRATIONS

    return MIGRATIONS


class AboutKana(Described):
    migrations = Later(4, _tables)
    notifies = (
        Topic(
            STREAK, N("Practice reminder"), N("If you have not practised yet, on the days that you choose. It says what waits for a review, and how many days in a row you have."),
            settings=("remind_at", "remind_days"),
        ),
    )  # fmt: skip
    tells_figures = True
    measures = (
        Measure("answers", N("Answers")),
        Measure("points", N("Points from lessons")),
        Measure("right", N("Right answers"), "%", 100, mean=True),
        Measure("speed", N("Fastest typing, characters in a minute"), mean=True),
    )
    can_search = True

    @classmethod
    def load(cls) -> type[Addon]:
        from veil.addons.kana.addon import KanaAddon

        return KanaAddon
