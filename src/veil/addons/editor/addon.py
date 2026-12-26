# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Edits pictures, many at once, videos and sound. The originals stay as they are."""

from __future__ import annotations

import io
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from veil.addons.editor.about import AboutEditor
from veil.addons.editor.details_desk import DetailsDesk
from veil.addons.editor.engine import EDGES, SAME, Engine, form_for
from veil.addons.editor.film_desk import FilmDesk
from veil.addons.editor.motion_desk import MotionDesk
from veil.addons.editor.presets import Presets
from veil.addons.editor.recipe import clean
from veil.addons.editor.sound_desk import SoundDesk
from veil.addons.editor.speech_desk import SpeechDesk
from veil.core.contract import Addon, AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.inputs import MAX_FILES, InputFile
from veil.core.job import Job, JobHandler
from veil.core.media.metadata import PICTURE_FIELDS, clean_fields
from veil.core.media.pictures import PICTURE_FORMATS
from veil.core.media.work import FileTool, Made
from veil.core.routes import Call, Reply, Route, StreamReply

KINDS = ("image",)
MAX_BATCH_BODY = 512 * 1024  # The edits of 100 pictures.


class EditorAddon(AboutEditor, Addon):
    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        self.engine = Engine(context.inputs)
        self.presets = Presets(context.database)
        self.tool = FileTool(context, "export", N("Editing {what}"), "Edited", KINDS, self._make)
        self.speech = SpeechDesk(context)
        self.films = FilmDesk(context, self.speech.subtitles)
        self.sounds = SoundDesk(context)
        self.motion = MotionDesk(context, self.engine)
        self.details = DetailsDesk(context, self.engine, self.sounds.ffmpeg)

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "options", self.options),
            Route("POST", "measure", self.measure),
            Route("POST", "preview", self.preview),
            Route("POST", "presets/create", self.create_preset),
            Route("POST", "presets/rename", self.rename_preset),
            Route("POST", "presets/remove", self.remove_preset),
            Route("POST", "start", self.start, max_body=MAX_BATCH_BODY),
            *self.films.routes,
            *self.sounds.routes,
            *self.details.routes,
            *self.speech.routes,
            *self.motion.routes,
        )

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {
            self.tool.kind: self.tool.handler(),
            **self.films.job_handlers,
            **self.sounds.job_handlers,
            **self.details.job_handlers,
            **self.speech.job_handlers,
            **self.motion.job_handlers,
        }

    def close(self) -> None:
        self.engine.close()
        self.motion.close()

    def carry_over(self) -> Any:
        return self.speech.everything_said()

    def carry_on(self, kept: Any) -> None:
        self.speech.say_again(kept)

    def _file(self, call: Call) -> InputFile:
        return self.context.inputs.open_all([call.text("file", 200)], KINDS)[0]

    def options(self, call: Call) -> Reply:
        same = {
            "id": SAME,
            "name": t("As before"),
            "help": t("JPG stays JPG, PNG stays PNG. Photos of phones become JPG."),
        }
        formats = [{"id": key, "name": form.name, "help": form.help} for key, form in PICTURE_FORMATS.items()]
        return {"formats": [same, *formats], "presets": self.presets.all()}

    def measure(self, call: Call) -> Reply:
        width, height = self.engine.measure(self._file(call).path, clean(call.data.get("recipe", {})))
        return {"width": width, "height": height}

    def preview(self, call: Call) -> Reply:
        """Return a picture. The recipe can be long and private, so it is not part of an address."""
        file = self._file(call)
        edge = min(EDGES, key=lambda known: abs(known - call.number("edge", EDGES[1])))
        form = form_for(file.name, call.text("format", 10) or SAME)
        data, media_type = self.engine.preview(file.path, clean(call.data.get("recipe")), edge, form)
        return StreamReply(
            200, media_type, io.BytesIO(data).read, lambda: None, lambda: None, length=len(data)
        )

    # --- Presets ---

    def create_preset(self, call: Call) -> Reply:
        self.presets.create(call.text("name"), call.data.get("recipe"))
        return {"presets": self.presets.all()}

    def rename_preset(self, call: Call) -> Reply:
        self.presets.rename(call.text("id", 20), call.text("name"))
        return {"presets": self.presets.all()}

    def remove_preset(self, call: Call) -> Reply:
        self.presets.remove(call.text("id", 20))
        return {"presets": self.presets.all()}

    # --- Export ---

    def start(self, call: Call) -> Reply:
        """``shared`` is for all pictures. ``own`` says what is different in some of them."""
        files = self.context.inputs.open_all(call.data.get("files"), KINDS)
        chosen = call.text("format", 10)
        forms = [form_for(file.name, chosen) for file in files]
        given = call.data.get("own", {})
        if not isinstance(given, dict) or len(given) > MAX_FILES:
            raise Problem("Veil does not understand these edits. Please load the page again.")
        refs = {file.ref for file in files}
        shared, own = (
            clean(call.data.get("shared", {})),
            {ref: clean(edits) for ref, edits in given.items() if ref in refs},
        )
        for mark in {str(edits["mark"]["ref"]) for edits in (shared, *own.values())
                     if edits.get("mark") and edits["mark"]["kind"] == "picture"}:  # fmt: skip
            self.engine.stamp(mark)
        needed = sum(file.size * (8 if form == "png" else 2) for file, form in zip(files, forms, strict=True))
        options = {
            "shared": shared, "own": own, "format": chosen, "details": call.data.get("details") is True,
            "tags": clean_fields(call.data.get("tags", {}), PICTURE_FIELDS),
        }  # fmt: skip
        return {"job": self.tool.submit(call, options, needed).snapshot()}

    def _make(self, job: Job, file: InputFile, folder: Path, options: dict[str, Any],
              tell: Callable[[float], None]) -> Made:  # fmt: skip
        form = form_for(file.name, options["format"])
        recipe = {**options["shared"], **options["own"].get(file.ref, {})}
        data = self.engine.export(job, file.path, recipe, form, options["details"], options.get("tags", {}))
        job.check(len(data))
        path = folder / f"result.{form}"
        path.write_bytes(data)
        return Made(path, path.suffix)
