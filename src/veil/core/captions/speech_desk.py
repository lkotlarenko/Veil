# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What an addon needs to make subtitles for its videos: the routes for its page, and the job that listens and translates.

It is to subtitles what ``desk.py`` is to descriptions. ``components/spoken.js`` is the part of the page that belongs to it.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict
from typing import TYPE_CHECKING, Any

from veil.core.captions.making import Making, Wish
from veil.core.captions.spoken import HEARD, Spoken
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.inputs import InputFile
from veil.core.job import Job, JobHandler
from veil.core.media.listening import Listening
from veil.core.routes import MAX_LIST_BODY, Call, Reply, Route
from veil.core.subtitles import neighbours, read_beside, write
from veil.core.transcription import TIMEOUT

if TYPE_CHECKING:
    from veil.core.contract import AddonContext

MOST = 2000  # Videos in one job.
MOST_FAILURES = 5  # After so many in a row, something is wrong that has nothing to do with the videos.
ENOUGH = TIMEOUT / 2  # Seconds. A job that took longer lets a new one go on, so the time never runs out.
FILES = (".srt", ".vtt")


class SpeechDesk:
    """``find`` opens the video of an id that a page sent, and ``print_of`` names its content, also when it is gone.

    ``beside`` writes a file next to a video, if the addon can do that.
    """

    def __init__(
        self, context: AddonContext, find: Callable[[str], InputFile], print_of: Callable[[str], str],
        beside: Callable[[InputFile, str, bytes], str],
    ) -> None:  # fmt: skip
        self._context = context
        self._captions = context.captions
        self._store = context.captions.spoken
        self._listening = Listening(context)
        self._find = find
        self._print = print_of
        self._beside = beside

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "subtitles/options", lambda call: self.options()),
            Route("POST", "subtitles/options", self.choose),
            Route(
                "POST", "subtitles/about", lambda call: self.about(call.text("id"), call.text("track", 10))
            ),
            Route("POST", "subtitles/write", self.write, MAX_LIST_BODY),
            Route("POST", "subtitles/correct", self.correct),
            Route("POST", "subtitles/lock", self.lock),
            Route("POST", "subtitles/remove", self.remove),
            Route("POST", "subtitles/file", self.file),
            Route("POST", "subtitles/beside", self.beside),
        )

    @property
    def handlers(self) -> Mapping[str, JobHandler]:
        return {"subtitles": JobHandler(self.run, timeout=TIMEOUT, resume=True)}

    # --- What is known ---

    def options(self) -> dict[str, Any]:
        return self._captions.subtitle_options(self._context.transcriber)

    def choose(self, call: Call) -> Reply:
        self._captions.set_automatic(call.data.get("auto"))
        return self.options()

    def about(self, item: str, track: str = HEARD) -> dict[str, Any]:
        """Return which subtitles there are, the lines of one of them, and the files next to the video."""
        known = self._store.all(self._print(item))
        shown = next((one for one in known if one.track == track), known[0] if known else None)
        return {
            "tracks": [one.facts() for one in known], "shown": shown.public() if shown is not None else None, "beside": self._files(item),
        }  # fmt: skip

    def _files(self, item: str) -> list[dict[str, str]]:
        try:
            file = self._find(item)
        except Problem:
            return []  # Only the words are left.
        found = neighbours(file.path, file.root) if file.root is not None else {}
        return [{"id": key, "label": label, "name": path.name} for key, (path, label) in found.items()]

    def correct(self, call: Call) -> Reply:
        item, track, data = call.text("id"), call.text("track", 10), call.data
        self._store.correct(self._print(item), track, data.get("line"), data.get("was"), data.get("text"))
        return self.about(item, track)

    def lock(self, call: Call) -> Reply:
        item, track = call.text("id"), call.text("track", 10)
        self._store.lock(self._print(item), track, call.data.get("locked") is not False)
        return self.about(item, track)

    def remove(self, call: Call) -> Reply:
        item = call.text("id")
        self._store.remove(self._print(item), call.text("track", 10))
        return self.about(item)

    # --- Using them ---

    def _said(self, item: str, track: str) -> Spoken:
        known = self._store.get(self._print(item), track)
        if known is None or not known.said.segments:
            raise Problem("There are no subtitles yet. Make them first.", status=404)
        return known

    def file(self, call: Call) -> Reply:
        """Return the subtitles or the plain text of a video, for saving them anywhere."""
        known, form = self._said(call.text("id"), call.text("track", 10)), f".{call.text('form', 3)}"
        if form not in {*FILES, ".txt"}:
            raise Problem("Choose what kind of file it is.")
        return {"text": known.said.text if form == ".txt" else write(known.cues, form), "language": known.said.language}  # fmt: skip

    def beside(self, call: Call) -> Reply:
        """Save the subtitles next to the video, so that other players find them, too."""
        item, form = call.text("id"), f".{call.text('form', 3)}"
        if form not in FILES:
            raise Problem("Choose what kind of file it is.")
        known = self._said(item, call.text("track", 10))
        language = f".{known.said.language}" if known.said.language else ""
        return {"name": self._beside(self._find(item), f"{language}{form}", write(known.cues, form).encode())}

    # --- Listening and translating ---

    def write(self, call: Call) -> Reply:
        """Make subtitles. With ``quiet``, nobody asked for them, so this waits until the computer has time."""
        ids = call.data.get("ids")
        if not isinstance(ids, list) or not 0 < len(ids) <= MOST or any(not isinstance(item, str) or len(item) > 200 for item in ids):  # fmt: skip
            raise Problem(t("Choose between 1 and {most} videos.", most=MOST))
        wish, ids = Making(self._context).wish(call.data), list(dict.fromkeys(ids))
        if len(ids) == 1:
            file = self._find(ids[0])
            if wish.source:
                read_beside(file, wish.source)
            elif not wish.to or self._store.get(self._print(ids[0])) is None:
                self._listening.check_speech(file.path, file.name)
        elif wish.source:
            raise Problem("Choose one video.")
        return {"job": self.submit(ids, wish).snapshot()}

    def submit(self, ids: Sequence[str], wish: Wish) -> Job:
        return self._context.submit(
            "subtitles", {"ids": list(ids), "wish": asdict(wish)}, title="Translating subtitles" if wish.to else "Making subtitles",
            total=len(ids), background=wish.quiet or len(ids) > 1,
        )  # fmt: skip

    def run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        """One video that cannot be read does not hold up the others."""
        ids, wish = params["ids"], Wish(**params["wish"])
        job.told = wish.quiet
        began = time.monotonic()
        count = dict.fromkeys(("written", "skipped", "silent", "failed"), 0)
        row = 0
        making = Making(self._context)
        for number, item in enumerate(ids):
            job.check()
            if number and (job.has_to_step_back() or time.monotonic() - began > ENOUGH):
                self.submit(ids[number:], wish)
                break
            try:
                file = self._find(item)
                job.progress(done=number, current=file.name)
                beside = read_beside(file, wish.source) if wish.source else None
                count[making.make(job, self._print(item), file.path, wish, beside)] += 1
                self._print(item)  # Now that there is something about the content, Veil remembers that this file has it.  # fmt: skip
                row = 0
            except Problem:
                job.check()
                count["failed"], row = count["failed"] + 1, row + 1
                if len(ids) == 1 or row >= MOST_FAILURES:
                    raise
            job.progress(done=number + 1)
        return count
