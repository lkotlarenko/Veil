# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Makes the subtitles of one video inside of a job: listens to it, and translates what was said."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from veil.core.captions.center import LISTENS
from veil.core.errors import Problem
from veil.core.job import Job
from veil.core.media.listening import NO_SPEECH, Listening
from veil.core.subtitles import Cue
from veil.core.transcription import Transcript

if TYPE_CHECKING:
    from veil.core.captions.translator import Translate
    from veil.core.contract import AddonContext

WRITTEN, SKIPPED, SILENT = "written", "skipped", "silent"


@dataclass(frozen=True)
class Wish:
    """What somebody wants. Without ``to``, nothing is translated. ``source`` is a file next to the video to translate from."""

    model: str
    language: str
    to: str = ""
    translator: str = ""
    source: str = ""
    again: bool = False
    quiet: bool = False


class Making:
    """One of them serves one job at a time. It keeps the model that translates ready for the next video."""

    def __init__(self, context: AddonContext) -> None:
        self._context = context
        self._captions = context.captions
        self._store = context.captions.spoken
        self._listening = Listening(context)
        self._ready: dict[str, Translate] = {}  # The model is only checked once.

    def wish(self, data: Mapping[str, Any]) -> Wish:
        """Check what a page asks for. What it does not say is as the last time."""
        source = data.get("source") or ""
        if not isinstance(source, str) or len(source) > 16:
            raise Problem("Choose the subtitles that Veil translates.")
        to = translator = ""
        if data.get("to"):
            translator, to = self._captions.translation(data.get("translator"), data.get("to"))
        if source and (not to or translator == LISTENS):
            raise Problem("Choose a model that translates files.")
        model = language = ""
        if not source:
            model, language = self._captions.speech(self._context.transcriber, data.get("model"), data.get("language"))  # fmt: skip
        return Wish(model, language, to, translator, source, data.get("again") is True, data.get("quiet") is True)  # fmt: skip

    def make(self, job: Job, found: str, path: Path, wish: Wish, beside: Sequence[Cue] | None = None) -> str:
        """Make what is missing for the video with this content, and return what became of it.

        ``beside`` are the lines of a file that shall be translated instead of what is said.
        """
        known = self._store.get(found, wish.to)
        if known is not None and (known.locked or not wish.again):
            return SKIPPED
        if beside is not None:
            return self._translate(job, found, beside, wish)
        heard = self._store.get(found)
        if wish.translator == LISTENS and (heard is None or heard.said.language != "en"):
            said = self._listen(job, path, wish, english=True)
            self._store.write(found, replace(said, language="en"), self._name(wish.model), "en")
            return WRITTEN if said.segments else SILENT
        if heard is None or (wish.again and not wish.to):
            self._store.write(found, self._listen(job, path, wish), self._name(wish.model))
            heard = self._store.get(found)
        if heard is None or not heard.said.segments:
            return SILENT
        if not wish.to:
            return WRITTEN
        if heard.said.language == wish.to:
            return SKIPPED  # Somebody speaks this language already.
        return self._translate(job, found, heard.said.cues, wish)

    def _translate(self, job: Job, found: str, cues: Sequence[Cue], wish: Wish) -> str:
        """Give every line its words in another language. Its times are copied and never shown to the model."""
        translators = self._captions.translators
        with self._captions.turns.take(job, "Waiting for another picture"):
            job.progress(current="Translating the subtitles", part=0.0)
            translate = self._ready.get(wish.translator) or translators.open(wish.translator)
            self._ready = {wish.translator: translate}
            lines = translate(job, [cue.text for cue in cues], wish.to, lambda part: job.progress(part=part))
        done = tuple(replace(cue, text=" ".join(line.split())) for cue, line in zip(cues, lines, strict=True))
        self._store.write(found, Transcript(done, wish.to), translators.name(wish.translator), wish.to)
        return WRITTEN

    def _listen(self, job: Job, path: Path, wish: Wish, *, english: bool = False) -> Transcript:
        try:
            return self._listening.write_down(job, path, wish.model, wish.language, english=english)
        except Problem as problem:
            if problem.code != NO_SPEECH:
                raise
            return Transcript((), "")  # This is remembered, so nobody listens to it again without being asked.  # fmt: skip

    def _name(self, model: str) -> str:
        return next((str(one["name"]) for one in self._context.transcriber.options()["models"] if one["id"] == model), "")  # fmt: skip
