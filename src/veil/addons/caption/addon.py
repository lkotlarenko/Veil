# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Caption: words for pictures, and subtitles for videos.

The work is done by ``core/captions``, which every addon with pictures can use. This page is for files from anywhere: of
this device, of the Gallery or of another tool.
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from veil.addons.caption.about import AboutCaption
from veil.addons.caption.store import CaptionPictures
from veil.core.captions.center import PASSING
from veil.core.captions.desk import MEMORY, CaptionDesk
from veil.core.captions.speech_desk import SpeechDesk
from veil.core.captions.store import fingerprint, stamp_of
from veil.core.contract import Addon, AddonContext
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.figures import Details, Figures, Number
from veil.core.finding import Found, Query, best_first
from veil.core.i18n import number_text, t
from veil.core.inputs import InputFile
from veil.core.job import Job, JobHandler
from veil.core.measures import by_day
from veil.core.media.ffmpeg import FFmpeg
from veil.core.media.pictures import picture_workers
from veil.core.routes import Call, FileReply, Reply, Route

PAGE = 60
MAX_WORDS = 10
SHORT_TEXT = 200


def _number(text: object) -> int:
    return int(text) if isinstance(text, str) and text.isascii() and text.isdigit() and len(text) < 16 else 0


class CaptionAddon(AboutCaption, Addon):
    @classmethod
    def restored(cls, database: Database, storage: Path) -> None:
        for row in database.read("SELECT id FROM caption_pictures"):
            if not (storage / "pictures" / f"{row['id']}.jpg").is_file():
                database.write("DELETE FROM caption_pictures WHERE id = ?", row["id"])

    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        self.texts = context.captions.store
        self.pictures = CaptionPictures(context.database, context.storage, context.tell_pages)
        self.desk = CaptionDesk(context, self._find, FFmpeg(context), whose=lambda item: ("caption", item))
        self.speech = SpeechDesk(
            context, self._film, lambda item: str(self.pictures.get(_number(item))["print"]),
            lambda file, ending, data: context.inputs.add_beside(file.ref, ending, data),
        )  # fmt: skip

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "pictures", self.list),
            Route(
                "GET", "one", lambda call: {"picture": self._shown(self.pictures.get(call.number("id", 0)))}
            ),
            Route("GET", "picture/{id}", self.picture),
            Route("POST", "add", self.add),
            Route("POST", "remove", self.remove),
            *self.desk.routes,
            *self.speech.routes,
        )

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {
            "add": JobHandler(self._run_add, timeout=3600.0, keep=600.0),
            **self.desk.handlers,
            **self.speech.handlers,
        }

    def _find(self, item: str) -> InputFile:
        row = self.pictures.get(_number(item))
        path = self.pictures.file(row["id"])
        return InputFile(f"caption:{item}", row["name"], "image", path.stat().st_size, path)

    def _film(self, item: str) -> InputFile:
        """Open the video itself. Veil only keeps one picture of it, so it can be gone."""
        row = self.pictures.get(_number(item))
        if not row["film"]:
            raise Problem("Only videos can have subtitles.")
        try:
            file = self.context.inputs.open(row["film"])
            same = fingerprint(file.path) == row["print"]
        except (Problem, OSError):
            same = False
        if not same:
            raise Problem("Veil does not have this video any more. Choose it once more.", status=404, code="no_video")  # fmt: skip
        return file

    # --- The page ---

    def _shown(self, row: Any) -> dict[str, Any]:
        texts = self.texts.all(row["print"])
        first = next(
            (one["text"] for one in texts if one["style"] != "tags"), texts[0]["text"] if texts else ""
        )
        spoken = self.context.captions.spoken.all(row["print"]) if row["film"] else []
        return {"id": row["id"], "name": row["name"], "added": int(row["added"]), "text": first[:SHORT_TEXT], "film": row["film"],
                "subtitles": any(one.said.segments for one in spoken),
                "picture": f"/api/addons/{self.id}/picture/{row['id']}"}  # fmt: skip

    def list(self, call: Call) -> Reply:
        words = call.text("search").casefold().split()[:MAX_WORDS]
        rows, total = self.pictures.list(words, lambda word: self.texts.items_with("caption", word), max(0, call.number("from", 0)), PAGE)  # fmt: skip
        return {"pictures": [self._shown(row) for row in rows], "total": total}

    def picture(self, call: Call) -> Reply:
        number = _number(call.params["id"])
        self.pictures.get(number)
        return FileReply(self.pictures.file(number), "image/jpeg", immutable=True)

    def remove(self, call: Call) -> Reply:
        """Take pictures off the page. Their texts stay, because the same picture may be in the Gallery."""
        ids = call.data.get("ids")
        if not isinstance(ids, list) or not 0 < len(ids) <= PAGE * 100 or any(type(item) is not int for item in ids):  # fmt: skip
            raise Problem("Choose at least one picture.")
        self.pictures.remove(ids)
        return {}

    # --- New pictures ---

    def add(self, call: Call) -> Reply:
        files = self.context.inputs.open_all(call.data.get("files"), ("image", "video"))
        params = {"refs": [file.ref for file in files]}
        return {"job": self.context.submit("add", params, title="Getting the pictures ready", total=len(files)).snapshot()}  # fmt: skip

    def _run_add(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        added: list[int] = []
        failed = 0
        with closing(picture_workers(1, MEMORY)) as workers:
            for number, ref in enumerate(params["refs"]):
                job.check()
                try:
                    file = self.context.inputs.open(ref)
                    job.progress(done=number, current=file.name)
                    source, _, item = ref.partition(":")
                    lasting = source not in PASSING
                    found = self.texts.print_of(source, item, file.path, keep=lasting)
                    here = self.pictures.known(found)
                    film = ref if file.kind == "video" else ""
                    if here:
                        self.pictures.again(here, file.name, film)
                    else:
                        small = self.desk.small_copy(job, workers, file)
                        try:
                            here = self.pictures.add(found, file.name, small.read_bytes(), film)
                        finally:
                            small.unlink(missing_ok=True)
                        self._same(here, found)
                    if lasting:  # So the other addon finds the file by its words, too.
                        info = file.path.stat()
                        self.texts.remember(source, item, found, stamp_of(info.st_size, info.st_mtime))
                    added.append(here)
                except (Problem, OSError) as problem:
                    failed += 1
                    if len(params["refs"]) == 1 or (isinstance(problem, Problem) and problem.status == 507):
                        raise
                job.progress(done=number + 1)
        return {"added": added, "failed": failed}

    def _same(self, number: int, found: str) -> None:
        """The small copy stands for the picture that it was made of."""
        info = self.pictures.file(number).stat()
        self.texts.remember("caption", str(number), found, stamp_of(info.st_size, info.st_mtime))

    # --- For the rest of Veil ---

    def find_items(self, query: Query) -> Sequence[Found]:
        rows, _ = self.pictures.list(query.words, lambda word: self.texts.items_with("caption", word), 0, query.limit)  # fmt: skip
        return best_first([Found(row["name"], f"picture/{row['id']}", self._shown(row)["text"], "image") for row in rows], query)  # fmt: skip

    def figures(self) -> Figures | None:
        found, spoken = self.texts.count(), self.context.captions.spoken.count()
        numbers = [Number(t("Pictures with a text"), number_text(found["pictures"])), Number(t("Total texts"), number_text(found["texts"]))] if found["texts"] else []  # fmt: skip
        if spoken["heard"]:
            numbers.append(Number(t("Videos with subtitles"), number_text(spoken["heard"])))
        return Figures(numbers) if numbers else None

    def measured(self, measure: str, first: date, last: date) -> Mapping[date, float]:
        begins = datetime.combine(first, datetime.min.time()).timestamp()
        ends = datetime.combine(last + timedelta(days=1), datetime.min.time()).timestamp()
        source = self.context.captions.spoken if measure == "spoken" else self.texts
        return by_day(source.written_on(begins, min(ends, time.time() + 1)))

    def insight(self, first: date, last: date) -> Details:
        """How much is written in all. The texts themselves stay out of the statistics."""
        found, spoken = self.texts.count(), self.context.captions.spoken.count()
        return Details([
            Number(t("Pictures with a text"), number_text(found["pictures"])),
            Number(t("Total texts"), number_text(found["texts"])),
            Number(t("Written or locked by you"), number_text(found["locked"])),
            Number(t("Videos with subtitles"), number_text(spoken["heard"])),
            Number(t("Translated subtitles"), number_text(spoken["translated"])),
        ])  # fmt: skip
