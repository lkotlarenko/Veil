# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Subtitles come when somebody speaks. The voice is a tone that comes and goes, over the hiss of a microphone."""

from __future__ import annotations

import math
import random
import sys
from array import array
from itertools import pairwise

import pytest

from veil.core.subtitles import Cue
from veil.core.timing import AFTER, BEFORE, FRAME, fit

RATE = 16_000
NEAR = 2 * FRAME


def sound(length: float, *voices: tuple[float, float], hiss: int = 60, loud: int = 6000) -> bytes:
    """``voices`` say from when to when somebody speaks, in seconds."""
    noise = random.Random(7)  # noqa: S311
    samples = array("h", (noise.randint(-hiss, hiss) if hiss else 0 for _ in range(int(length * RATE))))
    for begin, end in voices:
        for at in range(int(begin * RATE), int(end * RATE)):
            word = 0.35 + 0.65 * abs(math.sin(2 * math.pi * 2.5 * at / RATE))  # Syllables.
            samples[at] += int(loud * word * math.sin(2 * math.pi * 220 * at / RATE))
    if sys.byteorder == "big":
        samples.byteswap()
    return samples.tobytes()


def close(cue: Cue, begin: float, end: float) -> bool:
    return (
        abs(cue.start - (begin * 1000 - BEFORE)) <= NEAR and abs(cue.end - (end * 1000 + AFTER)) <= NEAR * 2
    )


@pytest.mark.parametrize("hiss", [0, 60, 400])
@pytest.mark.parametrize(("begin", "end"), [(5.0, 7.0), (0.4, 2.0), (8.0, 9.5), (0.2, 9.7)])
def test_silence_around_a_sentence_does_not_belong_to_it(hiss: int, begin: float, end: float) -> None:
    (cue,) = fit(Cue(0, 10_000, "Hello there, my friend."), sound(10, (begin, end), hiss=hiss), RATE)
    assert close(cue, begin, min(end, 9.75)), cue


def test_a_click_is_no_voice() -> None:
    (cue,) = fit(Cue(0, 10_000, "Hello."), sound(10, (1.0, 1.03), (6.0, 7.5)), RATE)
    assert close(cue, 6.0, 7.5), cue


def test_each_sentence_gets_its_own_time() -> None:
    text = "This is the first sentence. And here is one more! Is this the last one?"
    found = fit(Cue(0, 15_000, text), sound(15, (1, 3), (5, 6.5), (9, 11)), RATE)
    assert [cue.text for cue in found] == [
        "This is the first sentence.",
        "And here is one more!",
        "Is this the last one?",
    ]
    for cue, (begin, end) in zip(found, ((1, 3), (5, 6.5), (9, 11)), strict=True):
        assert close(cue, begin, end), found
    assert " ".join(cue.text for cue in found) == text


def test_sentences_without_a_pause_stay_together() -> None:
    cue = Cue(0, 4000, "One sentence. Another sentence. " * 4)
    found = fit(cue, sound(4, (0, 4)), RATE)
    assert len(found) == 1 and found[0].text == cue.text


def test_signs_of_japanese_have_no_spaces() -> None:
    text = "これは最初の文です。これは次の文です。"
    found = fit(Cue(0, 9000, text), sound(9, (1, 3), (5.5, 7.5)), RATE)
    assert [cue.text for cue in found] == ["これは最初の文です。", "これは次の文です。"]


@pytest.mark.parametrize("samples", [sound(6, (0, 6), hiss=0), b"\x00\x10" * RATE * 6, bytes(RATE * 12), sound(6, hiss=3000), b"", b"\x01"], ids=["tone", "steady", "silence", "noise", "nothing", "half"])  # fmt: skip
def test_the_times_of_the_model_stay_if_nothing_can_be_told(samples: bytes) -> None:
    (cue,) = fit(Cue(0, 6000, "Hello."), samples, RATE)
    assert cue.start <= 40 and cue.end >= 5900


def test_it_never_leaves_the_time_of_the_model() -> None:
    noise = random.Random(3)  # noqa: S311
    samples = sound(20, (2, 4), (5, 5.4), (7, 12), (15, 19.9))
    for _ in range(200):
        start = noise.randrange(0, 19_000)
        cue = Cue(start, noise.randrange(start + 1, 20_001), "One. Two is a longer one! Three? " * 3)
        found = fit(cue, samples, RATE)
        assert found and "".join(one.text for one in found).replace(" ", "") == cue.text.replace(" ", "")
        assert cue.start <= found[0].start and found[-1].end <= cue.end
        assert all(one.start < one.end for one in found)
        assert all(one.end <= two.start for one, two in pairwise(found))
