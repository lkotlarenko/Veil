# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Descriptions and subtitles in the Gallery: of single files, and of everything that a page shows."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from veil.addons.gallery.index import MediaIndex
from veil.addons.gallery.marks import Marks
from veil.core.captions.desk import CaptionDesk
from veil.core.captions.speech_desk import SpeechDesk
from veil.core.captions.store import stamp_of
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.inputs import InputFile
from veil.core.job import JobHandler
from veil.core.media.ffmpeg import FFmpeg
from veil.core.routes import Call, Reply, Route


class Words(CaptionDesk):
    def __init__(self, context: AddonContext, index: MediaIndex, films: FFmpeg, beside: Callable[[str, str, bytes], str],
                 marks: Marks) -> None:  # fmt: skip
        super().__init__(context, self._pictured, films, whose=lambda item: ("gallery", item))
        self._index = index
        self._marks = marks
        self._film_tools = films
        self._texts = context.captions.store
        self.speech = SpeechDesk(
            context, self._film, lambda item: self._texts.print_of("gallery", item, self._film(item).path),
            lambda file, ending, data: beside(file.ref.partition(":")[2], ending, data),
        )  # fmt: skip
        index.described = lambda word: self._texts.items_with("gallery", word)
        index.worded = lambda kind: self._texts.items_having("gallery", spoken=kind == "subtitles")

    @property
    def routes(self) -> Sequence[Route]:
        return (
            *super().routes, Route("POST", "captions/list", self.describe_list),
            *self.speech.routes, Route("POST", "subtitles/list", self.hear_list),
        )  # fmt: skip

    @property
    def handlers(self) -> Mapping[str, JobHandler]:
        return {**super().handlers, **self.speech.handlers}

    def _pictured(self, item: str) -> InputFile:
        """Find a file of the own folders that has something to see."""
        found = self._index.locate(item)
        if found is None:
            raise Problem("The file no longer exists.", status=404)
        path, _, mime = found
        kind = mime.partition("/")[0]
        if kind not in {"image", "video"}:
            raise Problem("This file has no picture.")
        return InputFile(
            f"gallery:{item}", path.name, kind, path.stat().st_size, path, self._index.root_of(item)
        )

    def tagged(self, item: str, tags: Sequence[str]) -> None:
        if self._marks.suggest(int(item), tags):
            self._context.tell_pages()

    def _film(self, item: str) -> InputFile:
        file = self._pictured(item)
        if file.kind != "video":
            raise Problem("Only videos can have subtitles.")
        return file

    def hear_list(self, call: Call) -> Reply:
        """Make subtitles for all videos that a page shows."""
        ids = self._index.films(call.state.all(call.text("list", 32)))
        if not ids:
            raise Problem("There are no videos here.")
        call.data["ids"] = [str(number) for number in ids]
        return self.speech.write(call)

    def describe_list(self, call: Call) -> Reply:
        """Describe everything that a page shows, such as a folder, an album or what a search found."""
        ids = self._index.pictured(call.state.all(call.text("list", 32)), films=self._film_tools.ready)
        if not ids:
            raise Problem("There are no pictures here.")
        call.data["ids"] = [str(number) for number in ids]
        return self.write(call)

    def _path(self, item: str) -> Path | None:
        found = self._index.locate(item)
        return found[0] if found is not None else None

    def recognise(self) -> None:
        """Find the words again of files that somebody renamed or moved with another program."""
        if not self._texts.is_empty():
            self._texts.recognise("gallery", self._index.stamps(stamp_of), self._path)
