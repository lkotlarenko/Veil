# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Changes the format of videos, sound and pictures. The originals stay as they are."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from veil.addons.converter.formats import BY_KIND, FORMATS, film_options, guess
from veil.core.contract import Accepts, Addon, AddonContext, Call, Capabilities, Reply, Route
from veil.core.errors import Problem
from veil.core.inputs import InputFile
from veil.core.jobs import Job, JobHandler
from veil.core.media.ffmpeg import FFmpeg
from veil.core.media.pictures import PICTURE_FORMATS, PictureOptions, picture_workers, write_picture
from veil.core.media.work import FileTool, Made

KINDS = ("image", "video", "audio")


class ConverterAddon(Addon):
    id = "converter"
    name = "Converter"
    description = "Change the format of videos, sound and pictures."
    icon = "replace"
    category = "media-tools"
    accepts = Accepts("Change the format", KINDS)
    capabilities = Capabilities(
        input_files=True, shared_folders=True, required_binaries=("ffmpeg", "ffprobe")
    )

    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        self.ffmpeg = FFmpeg(context)
        self.pictures = picture_workers(2)
        self.tool = FileTool(context, "convert", "Converting", "Converted", KINDS, self._make)

    @property
    def routes(self) -> Sequence[Route]:
        return Route("GET", "formats", self.formats), Route("POST", "start", self.start)

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {self.tool.kind: self.tool.handler()}

    def close(self) -> None:
        self.pictures.close()

    def formats(self, call: Call) -> Reply:
        return {
            "formats": {
                kind: [{"id": name, "name": FORMATS[name].name, "help": FORMATS[name].help} for name in names]
                for kind, names in BY_KIND.items()
            }
        }

    def start(self, call: Call) -> Reply:
        files = self.context.inputs.open_all(call.data.get("files"), KINDS)
        chosen = call.data.get("formats")
        if not isinstance(chosen, dict):
            raise Problem("Choose a format.")
        formats: dict[str, str] = {}
        for kind in {file.kind for file in files}:
            formats[kind] = str(chosen.get(kind))
            if formats[kind] not in BY_KIND[kind]:
                raise Problem("Choose a format.")
        needed = 0
        for file in files:
            if file.kind == "image":
                needed += file.size * 2
                continue
            if not self.ffmpeg.ready:
                raise Problem("Videos and sound need FFmpeg. Set it up first.")
            try:
                needed += guess(self.ffmpeg.look_at(file.path), formats[file.kind])
            except Problem:
                continue  # The job explains which file is damaged.
        options = {"formats": formats, "details": call.data.get("details") is not False}
        return {"job": self.tool.submit(call, options, needed).snapshot()}

    def _make(self, job: Job, file: InputFile, folder: Path, options: dict[str, Any],
              tell: Callable[[float], None]) -> Made:  # fmt: skip
        name = options["formats"][file.kind]
        path = folder / f"result.{name}"
        if file.kind == "image":
            data = write_picture(
                self.pictures,
                file.path,
                PictureOptions(name, PICTURE_FORMATS[name].quality, keep_details=options["details"]),
                job,
            )
            job.check(len(data))
            path.write_bytes(data)
            return Made(path, path.suffix)
        info = self.ffmpeg.look_at(file.path, job)
        command, note = film_options(self.ffmpeg, info, name)
        details = ["-map_metadata", "0" if options["details"] else "-1"]
        self.ffmpeg.write(job, file.path, path, [*command, *details], duration=info.duration, tell=tell)
        self.ffmpeg.check_result(job, path, info.duration)
        return Made(path, path.suffix, note)
