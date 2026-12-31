# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Writes down what is said in videos and sounds, as text and as subtitles.

What was said belongs to the original file, with the times of that file. So it still fits after every cut:
``fit`` moves it to where it is heard in the result. It is kept in memory until Veil ends.
"""

from __future__ import annotations

import threading
from bisect import bisect_left
from collections import OrderedDict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from veil.addons.editor.recipe import number_between, wrong_edits
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.inputs import MAX_FILES, InputFile
from veil.core.job import Job, JobHandler
from veil.core.letters import visible
from veil.core.media.listening import Listening
from veil.core.routes import Call, Reply, Route
from veil.core.subtitles import MAX_CUES, Cue, write
from veil.core.transcription import MAX_SEGMENT, MAX_TEXT, TIMEOUT, Transcript

KINDS = ("video", "audio")
KEPT = 20  # Files. Each has at most MAX_TEXT letters.
FORMS = ("srt", "vtt", "txt")
MAX_PARTS = 500
MAX_BODY = 128 * 1024
LONGEST = 100 * 3600
Key = tuple[str, int, int]
_GONE = N("The text is no longer available. Write down what is said once more.")


@dataclass(frozen=True)
class Piece:
    """A part of the result: where it is in its file, in seconds, how fast it is played, and what is said in the file."""

    start: float
    end: float
    speed: float
    said: Transcript | None


def fit(pieces: Iterable[Piece], *, subtitles: bool) -> list[Cue]:
    """Return what is heard in the result, with the times of the result.

    A sentence at a cut belongs to the part with its middle, so nothing is said twice.
    """
    found: list[Cue] = []
    known: dict[int, tuple[list[float], list[Cue]]] = {}  # Many parts can come from one file.
    size, begins = 0, 0.0
    for piece in pieces:
        first, last = piece.start * 1000, piece.end * 1000
        if piece.said and id(piece.said) not in known:
            cues = sorted(piece.said.cues if subtitles else piece.said.segments, key=_middle)
            known[id(piece.said)] = [_middle(cue) for cue in cues], cues
        middles, cues = known[id(piece.said)] if piece.said else ([], [])
        for cue in cues[bisect_left(middles, first) : bisect_left(middles, last)]:
            start, end = (
                round(begins + (min(max(at, first), last) - first) / piece.speed)
                for at in (cue.start, cue.end)
            )
            size += len(cue.text) + 2
            if len(found) >= MAX_CUES or size > MAX_TEXT:
                raise Problem("There is too much text in this. Make it in several parts.")
            if end > start:
                found.append(replace(cue, start=start, end=end))
        begins += (last - first) / piece.speed
    return found


def _middle(cue: Cue) -> float:
    return (cue.start + cue.end) / 2


class SpeechDesk:
    def __init__(self, context: AddonContext) -> None:
        self.context = context
        self.ffmpeg = Listening(context)
        self._lock = threading.Lock()
        self._said: OrderedDict[Key, Transcript] = OrderedDict()

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "speech/options", lambda call: self.context.transcriber.options()),
            Route("POST", "speech/lines", self.lines),
            Route("POST", "speech/start", self.start),
            Route("POST", "speech/correct", self.correct),
            Route("POST", "speech/file", self.file, max_body=MAX_BODY),
            Route("POST", "speech/beside", self.beside),
        )

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {"speech": JobHandler(run=self.run, timeout=TIMEOUT, keep=3600.0)}

    # --- What was said ---

    @staticmethod
    def _key(file: InputFile) -> Key:
        stat = file.path.stat()
        return str(file.path), stat.st_mtime_ns, stat.st_size

    def everything_said(self) -> OrderedDict[Key, Transcript]:
        """What was written down so far. Listening again would take minutes."""
        with self._lock:
            return self._said.copy()

    def say_again(self, said: OrderedDict[Key, Transcript]) -> None:
        with self._lock:
            self._said = said

    def said(self, file: InputFile) -> Transcript | None:
        with self._lock:
            return self._said.get(self._key(file))

    def _keep(self, file: InputFile, said: Transcript) -> None:
        with self._lock:
            key = self._key(file)
            self._said[key] = said
            self._said.move_to_end(key)
            while len(self._said) > KEPT:
                self._said.popitem(last=False)

    def _file(self, call: Call) -> InputFile:
        return self.context.inputs.open_all([call.text("file", 200)], KINDS)[0]

    def lines(self, call: Call) -> Reply:
        """What is said in a file, with the times of the file, and the same as subtitles. ``lines`` is None if it is unknown."""
        file = self._file(call)
        said = self.said(file)
        if said is None:
            return {"lines": None, "cues": [], "beside": False}
        return {
            "beside": file.root is not None,
            "lines": [[cue.start, cue.end, cue.text] for cue in said.segments],
            "cues": [[cue.start, cue.end, cue.text, 0] for cue in said.cues],
        }

    def start(self, call: Call) -> Reply:
        files = self.context.inputs.open_all(call.data.get("files"), KINDS)
        model, language = self.context.transcriber.check(call.data.get("model"), call.data.get("language"))
        for file in files:
            self.ffmpeg.check_speech(file.path, file.name)
        params = {"files": [file.ref for file in files], "model": model, "language": language}
        what = f"“{files[0].name}”" if len(files) == 1 else f"{len(files)} files"
        job = self.context.submit(
            "speech", params, title=t("Transcribing {what}", what=what), total=len(files)
        )
        return {"job": job.snapshot()}

    def run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        """One file without speech does not lose the text of the others."""
        problems: list[str] = []
        refs = params["files"][:MAX_FILES]
        for number, ref in enumerate(refs):
            job.progress(done=number)
            try:
                file = self.context.inputs.open_all([ref], KINDS)[0]
                self._keep(file, self.ffmpeg.write_down(job, file.path, params["model"], params["language"]))
            except Problem as exc:
                job.check()
                problems.append(str(exc))
        if len(problems) == len(refs):
            raise Problem(problems[0])
        job.progress(done=len(refs))
        return {"files": len(refs) - len(problems), "problem": problems[0] if problems else ""}

    def correct(self, call: Call) -> Reply:
        """Change one line, or delete it if nothing is left of it. ``was`` is what the page showed."""
        file, text, was = self._file(call), call.data.get("text"), call.data.get("was")
        line = call.data.get("line")
        if isinstance(line, bool) or not isinstance(line, int) or not isinstance(text, str):
            raise wrong_edits()
        if len(text) > MAX_SEGMENT:
            raise Problem(t("A line can have up to {most} letters.", most=MAX_SEGMENT))
        with self._lock:
            said = self._said.get(self._key(file))
            if said is None:
                raise Problem(_GONE, status=404)
            if not 0 <= line < len(said.segments) or said.segments[line].text != was:
                raise Problem("This line was changed on another device. Try again.", status=409)
            plain = visible(text, MAX_SEGMENT)
            changed = [replace(said.segments[line], text=plain)] if plain else []
            segments = (*said.segments[:line], *changed, *said.segments[line + 1 :])
            if sum(len(cue.text) + 2 for cue in segments) > MAX_TEXT:
                raise Problem("This is too much text.")
            self._said[self._key(file)] = replace(said, segments=segments)
        return {}

    # --- Text and subtitles of the result ---

    def file(self, call: Call) -> Reply:
        """Return the text or the subtitles of what is made from these parts."""
        form, parts = call.text("form", 3), call.data.get("parts")
        if form not in FORMS or not isinstance(parts, list) or not 0 < len(parts) <= MAX_PARTS:
            raise wrong_edits()
        if not all(isinstance(part, dict) and isinstance(part.get("ref"), str) for part in parts):
            raise wrong_edits()
        refs = list(dict.fromkeys(part["ref"] for part in parts))
        files = {file.ref: file for file in self.context.inputs.open_all(refs, KINDS)}
        said = {ref: self.said(file) for ref, file in files.items()}
        pieces = []
        for part in parts:
            start, end = (number_between(part.get(side), 0, LONGEST) for side in ("from", "to"))
            pieces.append(
                Piece(
                    start, max(start, end), number_between(part.get("speed", 1), 0.25, 4), said[part["ref"]]
                )
            )
        if not any(said.values()):
            raise Problem(_GONE, status=404)
        cues = fit(pieces, subtitles=form != "txt")
        if not cues:
            raise Problem("Nothing is said in these parts.")
        text = Transcript(tuple(cues), "").text if form == "txt" else write(cues, f".{form}")
        return {"text": text, "name": f"{Path(files[refs[0]].name).stem}.{form}"}

    def beside(self, call: Call) -> Reply:
        """Save the subtitles of a whole original video next to it, so that the Gallery and players find them."""
        file, form = self._file(call), call.text("form", 3)
        if form not in FORMS[:2] or file.kind != "video":
            raise wrong_edits()
        said = self.said(file)
        if said is None:
            raise Problem(_GONE, status=404)
        if not said.cues:
            raise Problem("Nothing is said in this video.")
        text = write(list(said.cues), f".{form}")
        return {"name": self.context.inputs.add_beside(file.ref, f".{form}", text.encode())}

    def subtitles(self, pieces: Iterable[tuple[InputFile, float, float, float]], form: str) -> str:
        """Return subtitles for a finished video, or nothing if nobody speaks in it."""
        cues = fit(
            (Piece(start, end, speed, self.said(file)) for file, start, end, speed in pieces), subtitles=True
        )
        return write(cues, f".{form}") if cues else ""
