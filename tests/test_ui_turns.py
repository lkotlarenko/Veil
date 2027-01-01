# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Who speaks when in Live Mode. These are the rules alone, without a microphone."""

from __future__ import annotations

import pytest

from tests.browser import OpenPage

WAYS = [
    ("start heard words sound said", "listening transcribing thinking speaking listening"),
    ("start heard nothing", "listening transcribing listening"),
    ("start heard words sound interrupt", "listening transcribing thinking speaking listening"),
    ("start heard words interrupt", "listening transcribing thinking listening"),
    ("start heard interrupt", "listening transcribing listening"),
    ("start heard words said", "listening transcribing thinking listening"),  # An answer without words.
    ("start hold go", "listening paused listening"),
    (
        "start heard words sound hold said go",
        "listening transcribing thinking speaking paused paused listening",
    ),
    ("heard words sound said go interrupt", "idle idle idle idle idle idle"),
    ("start sound said words go start", "listening listening listening listening listening listening"),
    ("start heard heard", "listening transcribing transcribing"),
    (
        "start heard words sound end said start",
        "listening transcribing thinking speaking idle idle listening",
    ),
]


@pytest.mark.parametrize(("told", "states"), WAYS, ids=[told.replace(" ", "-") for told, _ in WAYS])
def test_every_turn(open_page: OpenPage, told: str, states: str) -> None:
    found = open_page("").evaluate(
        """async told => {
          const { createTurns } = await import('/addons/chat/turns.js');
          const seen = [];
          const turns = createTurns((now, before) => seen.push([now, before]));
          return [told.split(' ').map(what => { const before = turns.state; const changed = turns.tell(what); if (changed !== (before !== turns.state)) throw new Error(what); return turns.state; }), seen];
        }""",
        told,
    )
    assert found[0] == states.split()
    assert all(now != before for now, before in found[1]), "nobody is told of a change that is none"
