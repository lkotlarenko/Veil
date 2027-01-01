# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Moves subtitles to where somebody really speaks.

The model hears half a minute at once. It knows well what is said, and less well when: silence before a sentence often
belongs to it, and so does silence after it. Here, the loudness of each fiftieth of a second tells where a sentence
begins and ends. Where that says nothing, for example under music, the times of the model stay.
"""

from __future__ import annotations

import re
import sys
from array import array
from collections.abc import Sequence
from dataclasses import replace
from itertools import accumulate, groupby
from typing import TYPE_CHECKING

from veil.core.letters import is_dense

if TYPE_CHECKING:
    from veil.core.subtitles import Cue

FRAME = 20  # Thousandths of a second.
VOICE = 8  # Frames that have to be loud, so that a click is no voice.
CLEARLY = 3.0  # How many times louder a voice is than what is behind it.
BEFORE, AFTER = 100, 250  # A subtitle comes a little early, and stays a little longer.
PAUSE = 8  # Frames without a voice between two sentences.
LONG_PAUSE = 75
NEAR = 60  # Frames around the expected end of a sentence where a pause may be.
SHORTEST = 700  # Of a sentence that gets a subtitle of its own.
TWO_LINES = 84  # Letters.
_SENTENCE = re.compile(r"(?<=[.!?…])\s+(?=\S)|(?<=[。！？])")


def _levels(samples: bytes, start: int, end: int, rate: int) -> list[float]:
    """How loud each frame between two times is."""
    size = rate * FRAME // 1000
    piece = array("h")
    data = samples[start * rate // 1000 * 2 : end * rate // 1000 * 2]
    piece.frombytes(data[: len(data) // 2 * 2])
    if sys.byteorder == "big":
        piece.byteswap()
    return [sum(map(abs, piece[at : at + size])) / size for at in range(0, len(piece) - size + 1, size)]


def _voice(levels: Sequence[float]) -> list[bool]:
    """In which frames somebody speaks, or nothing if that cannot be told apart."""
    if len(levels) < 2 * VOICE:
        return []
    order = sorted(levels)
    quiet, loud = order[len(order) // 50], order[-VOICE]
    if loud < CLEARLY * max(quiet, 1.0):
        return []
    limit = quiet + (loud - quiet) * 0.12
    found: list[bool] = []
    for heard, frames in groupby(level > limit for level in levels):
        count = len(list(frames))
        found += [heard and count > 2] * count  # A click is too short to be a part of a word.
    return found


def _pauses(voice: Sequence[bool]) -> list[tuple[int, int]]:
    """Return where each pause between words begins and ends."""
    found, at = [], 0
    for heard, frames in groupby(voice):
        count = len(list(frames))
        if not heard and count >= PAUSE and at > 0 and at + count < len(voice):
            found.append((at, at + count))
        at += count
    return found


def _sentences(cue: Cue, voice: Sequence[bool]) -> list[Cue]:
    """Give each sentence of a long text its own time. They usually end where there is a pause."""
    pauses = _pauses(voice)
    parts = [part.strip() for part in _SENTENCE.split(cue.text) if part.strip()]
    letters = len(cue.text) * (2 if sum(map(is_dense, cue.text)) * 2 > len(cue.text) else 1)
    if len(parts) < 2 or (letters <= TWO_LINES and all(end - begin < LONG_PAUSE for begin, end in pauses)):
        return [cue]
    spoken = list(accumulate(voice))  # Nobody says a letter in a pause, so only this time is shared out.
    whole, said = sum(map(len, parts)), 0
    found, begins, text = [], cue.start, ""
    for number, part in enumerate(parts):
        said += len(part)
        text = f"{text}{'' if not text or is_dense(text[-1]) else ' '}{part}"
        ends = resumes = cue.end
        if number < len(parts) - 1:
            expected = next(at for at, count in enumerate(spoken) if count * whole >= said * spoken[-1])
            near = [pause for pause in pauses if pause[0] - NEAR <= expected <= pause[1] + NEAR]
            if not near:
                continue  # They are said without a stop, so they stay together.
            first, last = min(near, key=lambda pause: abs((pause[0] + pause[1]) / 2 - expected))
            ends = min(cue.start + first * FRAME + AFTER, cue.start + last * FRAME)
            resumes = max(cue.start + last * FRAME - BEFORE, ends)
            if ends - begins < SHORTEST or cue.end - resumes < SHORTEST:
                continue
        found.append(replace(cue, start=begins, end=ends, text=text))
        begins, text = resumes, ""
    return found


def fit(cue: Cue, samples: bytes, rate: int) -> list[Cue]:
    """Return a subtitle with the times at which it is said, as several ones if there are pauses between its sentences."""
    voice = _voice(_levels(samples, cue.start, cue.end, rate))
    if True not in voice:
        return [cue]
    first, last = voice.index(True), len(voice) - 1 - voice[::-1].index(True)
    start = max(cue.start, cue.start + first * FRAME - BEFORE)
    end = min(cue.end, cue.start + (last + 1) * FRAME + AFTER)
    begin = (start - cue.start) // FRAME
    start = cue.start + begin * FRAME
    return _sentences(replace(cue, start=start, end=end), voice[begin : last + 1])
