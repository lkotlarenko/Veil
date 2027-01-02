# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""When Veil believes that somebody speaks. The numbers stand for how loud it is, every 50 milliseconds."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from tests.browser import OpenPage

# Syllables with short gaps between them, like in real speech.
VOICE = [1, 0.9, 0.6, 0.2, 0.8, 1, 0.5, 0.1]
Feel = Callable[..., Any]


@pytest.fixture
def feel(open_page: OpenPage) -> Feel:
    """Play one part after another, and return when it was sure of a voice and how long nobody was heard in the end."""
    page = open_page()

    def play(*parts: tuple[list[float], int]) -> Any:
        levels = [[level, needed] for part, needed in parts for level in part]
        return page.evaluate(
            """async levels => {
              const { createNotice, SURE } = await import('/components/notice.js');
              const notice = createNotice(); let now = 0; let before = 0; notice.begin(now); const found = { sure: null, hints: [] };
              for (const [level, needed] of levels) {
                now += 50;
                if (before && !needed) notice.begin(now);
                before = needed;
                notice.hear(level, now, needed);
                if (!needed && found.sure === null && notice.spoke >= SURE) found.sure = now;
                const hint = needed ? '' : notice.trouble(now);
                if (hint && found.hints.at(-1) !== hint) found.hints.push(hint);
              }
              return { ...found, spoke: notice.spoke, still: now - notice.latest };
            }""",
            levels,
        )

    return play


def voice(loud: float, seconds: float, room: float = 0.001) -> list[float]:
    return [max(room, loud * VOICE[at % len(VOICE)]) for at in range(int(seconds * 20))]


def room(level: float, seconds: float) -> list[float]:
    return [level * (1.1 if at % 3 else 0.9) for at in range(int(seconds * 20))]


@pytest.mark.parametrize("loud", [0.01, 0.02, 0.05, 0.3])
def test_a_soft_voice_is_heard_and_its_end_too(feel: Feel, loud: float) -> None:
    found = feel((room(0.001, 2), 0), (voice(loud, 3), 0), (room(0.001, 2), 0))
    assert found["sure"] is not None and found["sure"] < 3000
    assert found["spoke"] >= 200 and 1900 <= found["still"] <= 2200


@pytest.mark.parametrize("fan", [0.01, 0.05])
def test_a_fan_is_part_of_the_room(feel: Feel, fan: float) -> None:
    alone = feel((room(fan, 8), 0))
    assert alone["spoke"] == 0 and alone["hints"] == ["quiet"]
    found = feel((room(fan, 4), 0), (voice(fan * 6, 2, fan), 0), (room(fan, 2), 0))
    assert found["spoke"] >= 200 and 1900 <= found["still"] <= 2300


@pytest.mark.parametrize("echo", [0.02, 0.06])
def test_a_soft_voice_is_heard_right_after_veil_has_spoken(feel: Feel, echo: float) -> None:
    """What the loudspeakers said must not count as the room afterwards."""
    found = feel((voice(echo, 6), 300), (voice(0.02, 2), 0), (room(0.001, 2), 0))
    assert found["spoke"] >= 200 and 1900 <= found["still"] <= 2200


def test_it_says_why_nobody_is_heard(feel: Feel) -> None:
    assert feel((room(0.001, 3), 0))["hints"] == []
    assert feel((room(0.001, 6), 0))["hints"] == ["quiet"]
    assert feel((room(0, 6), 0))["hints"] == ["dead"]
    assert feel(([0.5], 0), (room(0.001, 6), 0))["hints"] == ["quiet"], "a door is no voice"
