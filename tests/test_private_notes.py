# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Medicine, health and money: what a screen shows that everybody in the room can see."""

from __future__ import annotations

from functools import partial
from types import SimpleNamespace
from typing import cast

import pytest

from tests.conftest import Screen
from tests.helpers import wait_for
from veil.app import Application
from veil.core.job import SUCCEEDED, Job
from veil.core.notifications.notes import Note
from veil.core.notifications.tasks import TaskNews

WORDS = {"meds": "Medicine reminder", "health": "Health reminder", "finances": "Finance reminder"}


def _more(screen: Screen, before: int) -> bool:
    return len(screen.shown) > before


@pytest.mark.parametrize("name", WORDS)
def test_only_calm_words_leave_veil(veil: Application, screen: Screen, name: str) -> None:
    veil.notifications.change({"on": True})
    veil.notifications.choose(name, "", True)
    addon = veil.addons.addons[name]
    for topic in type(addon).notifies:
        before = len(screen.shown)
        addon.context.notify(Note(topic.id, "Secret title", "Secret text", private="Secret name"))
        wait_for(partial(_more, screen, before))
        assert screen.shown[-1] == ("Veil", WORDS[name])


def test_a_long_task_does_not_name_the_tool(veil: Application, screen: Screen) -> None:
    veil.notifications.change({"on": True})
    veil.notifications.choose("veil", "tasks", True)
    said: list[Note] = []

    class Sender:
        def notify(self, note: Note) -> bool:
            said.append(note)
            return True

    news = TaskNews(Sender(), lambda addon: (addon.title(), addon), veil.notifications.hides)  # type: ignore[arg-type]
    for name in ("health", "converter"):
        job = SimpleNamespace(
            id="a" * 8, addon=name, title="Reading weights", state=SUCCEEDED, told=False, file="", error=""
        )
        news(cast(Job, job), 100)
    hidden, usual = said
    assert "Health" not in hidden.title + hidden.text and "Health: Reading weights" in hidden.private
    assert usual.text == "Converter"
