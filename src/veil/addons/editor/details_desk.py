# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shows what a file says about itself, and changes it in a copy. For pictures, videos and sound.

The picture and the sound are copied as they are. So this is quick and loses nothing.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from veil.addons.editor.engine import SAME, Engine, form_for
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N
from veil.core.inputs import InputFile
from veil.core.job import Job, JobHandler
from veil.core.media.listening import Listening
from veil.core.media.metadata import (
    PICTURE_FIELDS,
    Details,
    clean_fields,
    fields_for,
    metadata_options,
    without_notes,
)
from veil.core.media.work import FileTool, Made
from veil.core.routes import Call, Reply, Route

KINDS = ("image", "video", "audio")
_FILMS = {".mp4", ".m4v", ".mov", ".mkv", ".webm"}
_SOUNDS = {".mp3", ".m4a", ".flac", ".ogg", ".opus", ".wav"}
_WITH_COVER = {".mp3", ".m4a", ".flac"}
_QUICK_START = {".mp4", ".m4v", ".mov", ".m4a"}
AGAIN = N("This kind of picture had to be saved again.")


def allowed_fields(file: InputFile) -> tuple[str, ...]:
    ending = Path(file.name).suffix.lower()
    if file.kind == "image":
        return ("description",) if ending == ".gif" else PICTURE_FIELDS
    return fields_for(ending[1:])


class DetailsDesk:
    def __init__(self, context: AddonContext, engine: Engine, ffmpeg: Listening) -> None:
        self.context = context
        self.engine = engine
        self.ffmpeg = ffmpeg
        self.tool = FileTool(
            context, "details", N("Changing the details of {what}"), "Edited", KINDS, self._make
        )

    @property
    def routes(self) -> Sequence[Route]:
        return (Route("POST", "details/look", self.look), Route("POST", "details/start", self.start))

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {self.tool.kind: self.tool.handler()}

    def look(self, call: Call) -> Reply:
        (file,) = self.context.inputs.open_all([call.text("file", 200)], KINDS)
        found = self.engine.inspect(file.path) if file.kind == "image" else self.ffmpeg.about(file.path)
        ending = Path(file.name).suffix.lower()
        return {
            **{key: found[key] for key in ("groups", "more", "fields", "place")},
            "allowed": list(allowed_fields(file)),
            "can_copy": file.kind == "image" or ending in _FILMS | _SOUNDS,
        }  # fmt: skip

    def start(self, call: Call) -> Reply:
        files = self.context.inputs.open_all(call.data.get("files"), KINDS)
        pictures = all(file.kind == "image" for file in files)
        fields = clean_fields(call.data.get("tags", {}), *([PICTURE_FIELDS] if pictures else []))
        options = {"details": call.data.get("details") is True, "tags": fields}
        return {"job": self.tool.submit(call, options, sum(file.size for file in files)).snapshot()}

    def _make(self, job: Job, file: InputFile, folder: Path, options: dict[str, Any],
              tell: Callable[[float], None]) -> Made:  # fmt: skip
        allowed = allowed_fields(file)
        fields = {name: text for name, text in options["tags"].items() if name in allowed}
        details = Details(options["details"], fields)
        ending = Path(file.name).suffix.lower()
        if file.kind == "image":
            form = form_for(file.name, SAME)
            data, again = self.engine.relabel(job, file.path, form, details)
            job.check(len(data))
            path = folder / f"result{f'.{form}' if again else ending}"
            path.write_bytes(data)
            return Made(path, path.suffix, AGAIN if again else "")
        if ending not in _FILMS | _SOUNDS:
            raise Problem(
                "The details of this kind of file cannot be changed alone. Edit it, and export it as another format."
            )
        target = folder / f"result{ending}"
        self._copy(job, file.path, target, details, tell)
        return Made(target, ending)

    def _copy(
        self, job: Job, source: Path, target: Path, details: Details, tell: Callable[[float], None]
    ) -> None:
        """Put the same picture and sound into a new file with other details."""
        info, ending = self.ffmpeg.look_at(source, job), target.suffix
        if ending in _FILMS:
            maps = ["-map", "0:V?", "-map", "0:a?", "-map", "0:s?"]
            if details.keep and ending == ".mkv":
                maps += ["-map", "0:t?"]  # Letters that the subtitles need.
        else:
            maps = ["-map", "0:a:0"]
            if details.keep and ending in _WITH_COVER:
                maps += ["-map", "0:v?"]
        tags = self.ffmpeg.about(source, job)["raw"] if details.keep else {}
        options = [
            *maps, "-c", "copy", *(["-f", "mp4"] if ending == ".m4v" else []),
            *(["-movflags", "+faststart"] if ending in _QUICK_START else []),
            *metadata_options(details, ending[1:], sound=bool(info.sound), tags=tags),
            *(without_notes(info.picture.codec) if info.picture and not details.keep else []),
        ]  # fmt: skip
        self.ffmpeg.write(job, source, target, options, duration=info.duration, tell=tell, subtitles=True)
        self.ffmpeg.check_result(job, target, info.duration)
