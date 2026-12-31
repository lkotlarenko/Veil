# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Subtitles that Veil wrote itself: what is said in a video with its times, and translations of it. Like descriptions,
they belong to the content of a file, so they are still there after somebody renames or moves it.

Each language is a ``track`` of its own. The one without a name is what was heard.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any

from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.letters import visible
from veil.core.subtitles import Cue, wrap
from veil.core.transcription import MAX_SEGMENT, MAX_TEXT, Transcript

TABLE = (
    "CREATE TABLE caption_speech (print TEXT NOT NULL, track TEXT NOT NULL, language TEXT NOT NULL, lines TEXT NOT NULL, search TEXT NOT NULL,"
    " model TEXT NOT NULL, locked INTEGER NOT NULL, changed REAL NOT NULL, PRIMARY KEY (print, track))"
)
MAX_VIDEOS = 20_000
HEARD = ""
_GONE = N("The subtitles are no longer available. Make them once more.")


@dataclass(frozen=True)
class Spoken:
    """``said`` has no lines if nobody speaks in the video."""

    track: str
    said: Transcript
    model: str
    locked: bool
    changed: int

    @property
    def cues(self) -> list[Cue]:
        """What is shown. A translation keeps exactly the times of the lines that it comes from."""
        if not self.track:
            return self.said.cues
        return [replace(cue, text=wrap(cue.text)) for cue in self.said.segments]

    def facts(self) -> dict[str, Any]:
        return {"track": self.track, "language": self.said.language, "model": self.model, "locked": self.locked,
                "changed": self.changed, "count": len(self.said.segments)}  # fmt: skip

    def public(self) -> dict[str, Any]:
        return {**self.facts(), "lines": [[cue.start, cue.end, cue.text] for cue in self.said.segments]}


class SpeechStore:
    """All methods may be called by any thread."""

    def __init__(self, database: Database, clock: Callable[[], float] = time.time) -> None:
        self._database = database
        self._clock = clock

    def is_empty(self) -> bool:
        return not self._database.read("SELECT 1 FROM caption_speech LIMIT 1")

    def all(self, print_: str) -> list[Spoken]:
        """Return the subtitles of a video in every language, with what was heard at the top."""
        found = []
        for row in self._database.read("SELECT * FROM caption_speech WHERE print = ? ORDER BY track", print_):
            lines = tuple(Cue(int(start), int(end), str(text), bool(top)) for start, end, text, top in json.loads(row["lines"]))  # fmt: skip
            found.append(Spoken(row["track"], Transcript(lines, row["language"]), row["model"], bool(row["locked"]), int(row["changed"])))  # fmt: skip
        return found

    def get(self, print_: str, track: str = HEARD) -> Spoken | None:
        return next((one for one in self.all(print_) if one.track == track), None)

    def write(self, print_: str, said: Transcript, model: str, track: str = HEARD) -> bool:
        """Save what a model wrote. What a person corrected or locked stays. Return whether it was saved."""
        with self._database.transaction():
            known = self.get(print_, track)
            if known is not None and known.locked:
                return False
            self._put(print_, track, said, model, locked=False)
        return True

    def correct(self, print_: str, track: str, line: object, was: object, text: object) -> None:
        """Change one line, or delete it if nothing is left of it. ``was`` is what the page showed."""
        if isinstance(line, bool) or not isinstance(line, int) or not isinstance(text, str):
            raise Problem("Choose a line first.")
        if len(text) > MAX_SEGMENT:
            raise Problem(t("A line can have up to {most} letters.", most=MAX_SEGMENT))
        with self._database.transaction():
            known = self._known(print_, track)
            lines = known.said.segments
            if not 0 <= line < len(lines) or lines[line].text != was:
                raise Problem("This line was changed on another device. Try again.", status=409)
            plain = visible(text, MAX_SEGMENT)
            changed = [replace(lines[line], text=plain)] if plain else []
            lines = (*lines[:line], *changed, *lines[line + 1 :])
            if sum(len(cue.text) + 2 for cue in lines) > MAX_TEXT:
                raise Problem("This is too much text.")
            self._put(print_, track, replace(known.said, segments=lines), known.model, locked=True)

    def lock(self, print_: str, track: str, locked: bool) -> None:
        with self._database.transaction():
            known = self._known(print_, track)
            self._put(print_, track, known.said, known.model, locked=locked)

    def remove(self, print_: str, track: str) -> None:
        self._database.write("DELETE FROM caption_speech WHERE print = ? AND track = ?", print_, track)

    def _known(self, print_: str, track: str) -> Spoken:
        known = self.get(print_, track)
        if known is None:
            raise Problem(_GONE, status=404)
        return known

    def _put(self, print_: str, track: str, said: Transcript, model: str, *, locked: bool) -> None:
        if self._database.read("SELECT COUNT(DISTINCT print) AS n FROM caption_speech WHERE print != ?", print_)[0]["n"] >= MAX_VIDEOS:  # fmt: skip
            raise Problem("Veil keeps no more subtitles than this. Delete some first.")
        lines = [[cue.start, cue.end, cue.text, int(cue.top)] for cue in said.segments]
        self._database.write(
            "INSERT INTO caption_speech VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO UPDATE SET language = excluded.language, lines = excluded.lines,"
            " search = excluded.search, model = excluded.model, locked = excluded.locked, changed = excluded.changed",
            print_, track, said.language, json.dumps(lines, ensure_ascii=False), said.text.casefold(), model, locked, self._clock(),
        )  # fmt: skip

    def line_with(self, print_: str, words: Sequence[str]) -> str:
        """Return the first line in which somebody says one of these words, in any language."""
        lines = (cue.text for one in self.all(print_) for cue in one.said.segments)
        return next((text for text in lines if any(word in text.casefold() for word in words)), "")

    def count(self) -> dict[str, int]:
        """In how many videos somebody speaks, and how many translations there are."""
        row = self._database.read("SELECT COALESCE(SUM(track = ''), 0) AS heard, COALESCE(SUM(track != ''), 0) AS translated FROM caption_speech WHERE search != ''")[0]  # fmt: skip
        return {"heard": row["heard"], "translated": row["translated"]}

    def written_on(self, first: float, last: float) -> list[Any]:
        return self._database.read(
            "SELECT date(changed, 'unixepoch', 'localtime') AS day, COUNT(*) AS n FROM caption_speech"
            " WHERE search != '' AND changed BETWEEN ? AND ? GROUP BY day", first, last,
        )  # fmt: skip
