# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The addresses and jobs for editing moving pictures, and for making them of photos and parts of videos.

The page sends the whole result as a list of frames. Nothing is written until the export, so every step can be undone.
"""

from __future__ import annotations

import io
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from veil.addons.editor.engine import PROBLEMS, Engine
from veil.addons.editor.recipe import PLAIN, clean, number_between, wrong_edits
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import number_text, t
from veil.core.inputs import InputFile
from veil.core.job import Job, JobHandler
from veil.core.media import animated
from veil.core.media.animated import DITHERS, FILM_LENGTH, FILM_RATE, OUTPUTS, AnimatedPictures, Options
from veil.core.media.animated_files import MAX_FRAMES
from veil.core.media.ffmpeg import Cut, FFmpeg
from veil.core.media.frame_plan import FramePlan, PlanError, Step, keep_every, with_plays
from veil.core.media.pictures import PICTURE_FORMATS
from veil.core.media.work import (
    MAX_BYTES,
    TIMEOUT,
    Delivery,
    attempt,
    check_folder,
    conclude,
    new_row,
    wanted_download,
)
from veil.core.routes import Call, Reply, Route, StreamReply

SCRIPT = Path(__file__).resolve().with_name("motion_worker.py")
KINDS = ("image",)
INSIDE = "Edited"
PHOTO_TIME = 500  # Milliseconds for each photo at first.
EDGES = {
    96: 16,
    480: 16,
    960: 1,
    1600: 1,
    2400: 1,
}  # Longer sides of previews, and how many frames fit one answer.
STILLS = {"png": "PNG", "jpg": "JPG"}
MAX_PLAN_BODY = 256 * 1024  # Every frame that is possible.
REEL_EDGES = (320, 480, 720, 1080)
SHORTEST_REEL = 0.1
MAX_SKIP = 5


def plan_of(steps: object, plays: object) -> FramePlan:
    """Check the frames of a page: which file, which of its frames, and how many milliseconds."""
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_FRAMES:
        raise Problem(
            t("A moving picture can have between 1 and {most} frames.", most=number_text(MAX_FRAMES))
        )
    for step in steps:
        if not isinstance(step, list) or len(step) != 3 or not all(type(part) is int for part in step):
            raise wrong_edits()
        if min(step[:2]) < 0 or not 10 <= step[2] <= 60_000:
            raise wrong_edits()
    if type(plays) is not int:
        raise wrong_edits()
    try:
        return with_plays(FramePlan(tuple(Step(*step) for step in steps)), plays)
    except PlanError as exc:
        raise Problem(str(exc)) from exc


class MotionDesk:
    def __init__(self, context: AddonContext, engine: Engine) -> None:
        self.context = context
        self._engine = engine
        self._ffmpeg = FFmpeg(context)
        problems = {**animated.PROBLEMS, **PROBLEMS}
        # Previews have their own helper, so that a long export never blocks the page.
        self._shown = AnimatedPictures(script=SCRIPT, problems=problems)
        self._made = AnimatedPictures(self._ffmpeg, script=SCRIPT, problems=problems)

    def close(self) -> None:
        self._shown.close()
        self._made.close()

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "motion/options", self.options),
            Route("POST", "motion/look", self.look),
            Route("POST", "motion/show", self.show),
            Route("POST", "motion/start", self.start, max_body=MAX_PLAN_BODY),
            Route("POST", "motion/still", self.still),
            Route("POST", "motion/reel", self.reel),
        )

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {
            "motion": JobHandler(run=self.run, timeout=TIMEOUT, max_bytes=MAX_BYTES),
            "frame": JobHandler(run=self.run_still, timeout=300.0),
            "reel": JobHandler(run=self.run_reel, timeout=TIMEOUT, max_bytes=MAX_BYTES),
        }

    def _file(self, call: Call, kinds: Sequence[str] = KINDS) -> InputFile:
        return self.context.inputs.open_all([call.text("file", 200)], kinds)[0]

    def _edits(self, recipe: dict[str, Any]) -> dict[str, Any]:
        """What the helper needs to know, or nothing if the frames stay as they are."""
        recipe = {key: value for key, value in recipe.items() if value != PLAIN[key]}
        mark = recipe.get("mark")
        stamp = self._engine.stamp(mark["ref"]) if mark and mark["kind"] == "picture" else ""
        return {"recipe": recipe, "stamp": str(stamp)} if recipe else {}

    # --- For the page ---

    def options(self, call: Call) -> Reply:
        return {
            "formats": [
                {"id": key, "name": form.name, "help": form.help, "film": form.needs_ffmpeg}
                for key, form in OUTPUTS.items()
            ],
            "films": self._ffmpeg.ready,
            "most": MAX_FRAMES,
            "photo": PHOTO_TIME,
        }

    def look(self, call: Call) -> Reply:
        """Tell which of these pictures move, with the time of each frame. Other pictures are one frame."""
        found = {}
        for file in self.context.inputs.open_all(call.data.get("files"), KINDS):
            moving = self._shown.moves(file.path, file.name)
            found[file.ref] = {
                "moving": moving is not None,
                "delays": list(moving.delays) if moving else [PHOTO_TIME],
                "plays": moving.plays if moving else 0,
            }
        return {"files": found}

    def show(self, call: Call) -> Reply:
        """Return one or more frames with the edits, below each other. A recipe is private, so this is no address."""
        file, first = self._file(call), call.number("first", 0)
        edge = min(EDGES, key=lambda known: abs(known - call.number("edge", 960)))
        count = call.number("count", 1)
        if not 1 <= count <= EDGES[edge] or not 0 <= first < MAX_FRAMES:
            raise Problem("This frame does not exist.")
        edits = self._edits(clean(call.data.get("recipe", {}))) or {"recipe": {}, "stamp": ""}
        task = {"do": "show", "path": str(file.path), "first": first, "count": count, "edge": edge, **edits}
        data = self._shown.ask(task)
        return StreamReply(
            200, "image/webp", io.BytesIO(data).read, lambda: None, lambda: None, length=len(data)
        )

    # --- Making moving pictures ---

    def _wishes(self, data: Mapping[str, Any]) -> tuple[FramePlan, dict[str, Any], Options]:
        plan = plan_of(data.get("steps"), data.get("plays", 0))
        every = round(number_between(data.get("every", 1), 1, MAX_SKIP))
        form, dither = data.get("format"), data.get("dither", "fine")
        if (
            not isinstance(form, str)
            or form not in OUTPUTS
            or not isinstance(dither, str)
            or dither not in DITHERS
        ):
            raise Problem("Choose a format.")
        if OUTPUTS[form].needs_ffmpeg and not self._ffmpeg.ready:
            raise Problem("Films need FFmpeg. Set it up first.")
        options = Options(
            form, dither=dither, colours=round(number_between(data.get("colours", 256), 4, 256)),
            quality=round(number_between(data.get("quality", 82), 1, 100)),
        )  # fmt: skip
        return keep_every(plan, every), clean(data.get("recipe", {})), options

    def start(self, call: Call) -> Reply:
        files = self.context.inputs.open_all(call.data.get("files"), KINDS)
        plan, recipe, _options = self._wishes(call.data)
        if any(step.source >= len(files) for step in plan.steps):
            raise wrong_edits()
        self._edits(recipe)
        folder = call.text("folder", 64)
        check_folder(self.context, folder, 2 * sum(file.size for file in files))
        wanted = ("steps", "plays", "every", "format", "dither", "colours", "quality", "recipe")
        params = {
            "files": [file.ref for file in files], "folder": folder, "download": wanted_download(call),
            **{key: call.data[key] for key in wanted if key in call.data},
        }  # fmt: skip
        return {"job": self.context.submit("motion", params, title=t("Editing “{name}”", name=files[0].name), total=1).snapshot()}  # fmt: skip

    def run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        plan, recipe, options = self._wishes(params)
        delivery = Delivery.open(self.context, job, params["folder"], INSIDE, params.get("download", ""))
        row = new_row()
        with attempt(job, row) as work:
            files = self.context.inputs.open_all(params["files"], KINDS)
            name = Path(files[plan.steps[0].source].name).stem
            row |= {"name": name, "before": files[0].size if len(files) == 1 else 0}
            job.progress(done=0, current=name)
            made = self._made.write(
                job, [file.path for file in files], plan, options, work,
                tell=lambda part: job.progress(done=0, part=part), extra=self._edits(recipe),
            )  # fmt: skip
            job.check()
            size = made.stat().st_size
            row |= {"name": delivery.add(made, f"{name}{made.suffix}"), "state": "done", "after": size}
        return conclude(delivery, [row], INSIDE)

    # --- A single frame ---

    def still(self, call: Call) -> Reply:
        file, recipe = self._file(call), call.data.get("recipe", {})
        self._edits(clean(recipe))
        form, at, folder = call.text("format", 4), call.number("at", 0), call.text("folder", 64)
        if form not in STILLS:
            raise Problem("Choose a format.")
        if not 0 <= at < MAX_FRAMES:
            raise Problem("This frame does not exist.")
        check_folder(self.context, folder, 0)
        params = {
            "file": file.ref,
            "at": at,
            "recipe": recipe,
            "format": form,
            "folder": folder,
            "download": wanted_download(call),
        }
        title = t("Saving a picture of “{name}”", name=file.name)
        return {"job": self.context.submit("frame", params, title=title, total=1).snapshot()}

    def run_still(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        delivery = Delivery.open(self.context, job, params["folder"], INSIDE, params.get("download", ""))
        row, form = new_row(), params["format"]
        with attempt(job, row) as work:
            (file,) = self.context.inputs.open_all([params["file"]], KINDS)
            row["name"] = f"{Path(file.name).stem}, frame {params['at'] + 1}"
            edits = self._edits(clean(params["recipe"])) or {"recipe": {}, "stamp": ""}
            task = {"do": "still", "path": str(file.path), "first": params["at"], "format": form, **edits}
            data = self._made.ask({**task, "quality": PICTURE_FORMATS[form].quality}, job)
            job.check(len(data))
            made = work / f"result.{form}"
            made.write_bytes(data)
            row |= {"name": delivery.add(made, f"{row['name']}.{form}"), "state": "done", "after": len(data)}
        return conclude(delivery, [row], INSIDE)

    # --- From a video ---

    def reel(self, call: Call) -> Reply:
        """Take a part of a video as frames without loss. The result is opened like any other moving picture."""
        file = self._file(call, ("video",))
        start = number_between(call.data.get("from", 0), 0, 1e6)
        length = number_between(call.data.get("to", 0), 0, 1e6) - start
        if not SHORTEST_REEL <= length <= FILM_LENGTH + 0.01:
            raise Problem(t("Choose a part of up to {film_length} seconds. Shorten it with the handles below the video.", film_length=format(FILM_LENGTH, '.0f')))  # fmt: skip
        edge = min(REEL_EDGES, key=lambda known: abs(known - call.number("edge", 480)))
        rate = number_between(call.data.get("rate", 15), 1, FILM_RATE)
        check_folder(self.context, "", 0)
        params = {"file": file.ref, "from": start, "length": length, "edge": edge, "rate": rate}
        title = t("Taking the frames of “{name}”", name=file.name)
        return {"job": self.context.submit("reel", params, title=title, total=1).snapshot()}

    def run_reel(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        delivery = Delivery.open(self.context, job, "", INSIDE)
        row = new_row()
        with attempt(job, row) as work:
            (file,) = self.context.inputs.open_all([params["file"]], ("video",))
            cut = Cut(file.path, params["from"], params["length"])
            made = self._made.film_reel(
                job, cut, work, edge=params["edge"], rate=params["rate"],
                tell=lambda part: job.progress(done=0, part=part),
            )  # fmt: skip
            size = made.stat().st_size
            row |= {"name": delivery.add(made, f"{Path(file.name).stem}.png"), "state": "done", "after": size}
        return conclude(delivery, [row], INSIDE)
