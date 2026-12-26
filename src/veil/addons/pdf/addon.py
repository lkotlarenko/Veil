# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""PDF: joins, splits, sorts, shrinks and cleans PDFs. The originals stay as they are.

Whatever it makes is a new file without hidden details, see cleaning.py.
"""

from __future__ import annotations

import io
import shutil
import tempfile
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from veil.addons.pdf.about import AboutPdf
from veil.core.contract import Addon, AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N, many, number_text, t
from veil.core.inputs import InputFile
from veil.core.job import DISK_RESERVE, Job, JobHandler
from veil.core.media.work import Delivery, FileTool, Made, NotNeeded, attempt, check_folder, conclude, new_row
from veil.core.pdf.paper import Layout, Papers, is_pdf
from veil.core.routes import Call, Reply, Route, StreamReply
from veil.security.files import private_folder

PDFS, SOURCES = ("book",), ("book", "image")
MAX_PAGES = 3000  # In all results of one task together.
MAX_RESULTS = 300
MAX_BODY = 512 * 1024
WORTH_IT = 0.97
SIZES = {
    "good": (2400, 82),
    "small": (1700, 70),
    "smallest": (1100, 50),
}  # Longer side and quality of pictures.
SHARPNESS = (100, 150, 200, 300)  # Dots for each inch.
FORMATS = {"jpg": "JPEG", "png": "PNG"}
PAPERS = ("a4", "letter", "picture")
MARGINS = {"none": 0, "small": 14, "large": 42}  # Points: nothing, half and one and a half centimetres.
INSIDE = "PDF"


class PdfAddon(AboutPdf, Addon):
    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        self.papers = Papers(context.cache)
        self.shrinking = FileTool(context, "shrink", N("Compressing {what}"), INSIDE, PDFS, self._shrink)
        self.cleaning = FileTool(context, "clean", N("Cleaning {what}"), INSIDE, PDFS, self._clean)

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "look", self.look),
            Route("GET", "page", self.page),
            Route("POST", "inspect", self.inspect),
            Route("POST", "make", self.make, max_body=MAX_BODY),
            Route("POST", "pictures", self.pictures),
            Route("POST", "shrink", self.shrink),
            Route("POST", "clean", self.clean),
            Route("POST", "keep", self.keep),
        )

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        limits: dict[str, Any] = {"timeout": 3600.0, "max_bytes": 8 * 1024**3}
        return {
            "make": JobHandler(run=self._run_make, **limits),
            "pictures": JobHandler(run=self._run_pictures, **limits),
            self.shrinking.kind: self.shrinking.handler(),
            self.cleaning.kind: self.cleaning.handler(),
        }

    def close(self) -> None:
        self.papers.close()

    # --- Looking ---

    def _pdf(self, ref: str) -> InputFile:
        return self._only_pdfs(self.context.inputs.open_all([ref], PDFS))[0]

    def _only_pdfs(self, files: list[InputFile]) -> list[InputFile]:
        for file in files:
            if not is_pdf(file):
                raise Problem(t("“{name}” is no PDF.", name=file.name))
            self.papers.check(file)
        return files

    def look(self, call: Call) -> Reply:
        file = self._pdf(call.text("file", 200))
        return {**self.papers.look(file), "version": f"{file.size}-{file.path.stat().st_mtime_ns}"}

    def page(self, call: Call) -> Reply:
        """A page of a PDF, or a picture that becomes one."""
        file = self.context.inputs.open_all([call.text("file", 200)], SOURCES)[0]
        if file.kind != "image":
            self._only_pdfs([file])
        data = self.papers.page(file, max(0, call.number("at", 0)), call.text("size", 5) == "large")
        return StreamReply(
            200, "image/webp", io.BytesIO(data).read, lambda: None, lambda: None, length=len(data)
        )

    def inspect(self, call: Call) -> Reply:
        """Say what a PDF tells about its author. Nothing is kept."""
        file = self._pdf(call.text("file", 200))
        cache = private_folder(self.context.cache)
        if shutil.disk_usage(cache).free - 2 * file.size < DISK_RESERVE:
            raise Problem("There is not enough free disk space.", status=507)
        with tempfile.TemporaryDirectory(dir=cache) as folder:
            return {"found": self.papers.inspect(file, Path(folder))}

    # --- Starting ---

    def make(self, call: Call) -> Reply:
        """Make PDFs from pages: ``results`` have a name and pages, which are ``[file, place, turn]``."""
        files = self.context.inputs.open_all(call.data.get("files"), SOURCES)
        self._only_pdfs([file for file in files if file.kind != "image"])
        results = _results(call.data.get("results"), files)
        paper, margin = call.text("paper", 10) or "a4", call.text("margin", 10) or "none"
        if paper not in PAPERS or margin not in MARGINS:
            raise Problem("Choose a size for the pages.")
        check_folder(self.context, "", 2 * sum(file.size for file in files))
        params = {
            "files": [file.ref for file in files],
            "results": results,
            "paper": paper,
            "margin": MARGINS[margin],
        }
        what = (
            f"“{results[0]['name']}.pdf”" if len(results) == 1 else many(len(results), "{n} PDF", "{n} PDFs")
        )
        return {
            "job": self.context.submit(
                "make", params, title=t("Making {what}", what=what), total=len(results)
            ).snapshot()
        }

    def pictures(self, call: Call) -> Reply:
        file = self._pdf(call.text("file", 200))
        form, dots = call.text("format", 5), call.number("sharpness", 150)
        if form not in FORMATS or dots not in SHARPNESS:
            raise Problem("Choose a format and how sharp the pictures should be.")
        count = self.papers.look(file)["pages"]
        pages = _places(call.data.get("pages"), count)
        folder = call.text("folder", 64)
        check_folder(self.context, folder, len(pages) * dots * dots * (60 if form == "png" else 20))
        params = {"file": file.ref, "pages": pages, "digits": len(str(count)), "format": form, "sharpness": dots, "folder": folder}  # fmt: skip
        return {
            "job": self.context.submit(
                "pictures", params, title=t("Pictures of “{name}”", name=file.name), total=len(pages)
            ).snapshot()
        }

    def shrink(self, call: Call) -> Reply:
        level = call.text("level", 10)
        if level not in SIZES:
            raise Problem("Choose how small the files should become.")
        return self._each(self.shrinking, call, {"level": level})

    def clean(self, call: Call) -> Reply:
        return self._each(self.cleaning, call, {"comments": call.data.get("comments") is not False})

    def _each(self, tool: FileTool, call: Call, options: dict[str, Any]) -> Reply:
        files = self._only_pdfs(self.context.inputs.open_all(call.data.get("files"), PDFS))
        return {"job": tool.submit(call, options, 2 * sum(file.size for file in files)).snapshot()}

    def keep(self, call: Call) -> Reply:
        """Give the result of a task to another addon, such as Drop."""
        return {"name": self.context.keep_result(call.text("job", 64), call.text("keeper", 50))}

    # --- Working ---

    def _run_make(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        delivery = Delivery.open(self.context, job, "", INSIDE)
        layout = Layout(params["paper"], params["margin"])
        rows: list[dict[str, Any]] = []
        for number, result in enumerate(params["results"]):
            job.progress(done=number, current=f"{result['name']}.pdf")
            row = new_row(f"{result['name']}.pdf")
            rows.append(row)
            with attempt(job, row) as work:
                used = sorted({page[0] for page in result["pages"]})
                files = [self.context.inputs.open(params["files"][index]) for index in used]
                pages = [(used.index(index), at, turn) for index, at, turn in result["pages"]]
                made, _ = self.papers.make(job, work, files, pages, layout)
                size = made.stat().st_size
                row |= {"name": delivery.add(made, f"{result['name']}.pdf"), "state": "done", "after": size}
        return conclude(delivery, rows, INSIDE)

    def _run_pictures(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        file = self.context.inputs.open(params["file"])
        delivery = Delivery.open(self.context, job, params["folder"], INSIDE)
        stem, form = Path(file.name).stem, params["format"]
        rows: list[dict[str, Any]] = []
        for number, at in enumerate(params["pages"]):
            name = f"{stem} {at + 1:0{params['digits']}d}.{form}"
            job.progress(done=number, current=name)
            row = new_row(name)
            rows.append(row)
            with attempt(job, row) as work:
                data = self.papers.picture(job, file, at, FORMATS[form], params["sharpness"])
                job.check(len(data))
                path = work / "page"
                path.write_bytes(data)
                row |= {"name": delivery.add(path, name), "state": "done", "after": len(data)}
        return conclude(delivery, rows, INSIDE)

    def _all_pages(self, file: InputFile) -> list[tuple[int, int, int]]:
        return [(0, at, 0) for at in range(self.papers.look(file)["pages"])]

    def _shrink(self, job: Job, file: InputFile, folder: Path, options: dict[str, Any],
                tell: Callable[[float], None]) -> Made:  # fmt: skip
        made, _ = self.papers.make(
            job, folder, [file], self._all_pages(file), Layout(), squeeze=SIZES[options["level"]], tell=tell
        )
        if made.stat().st_size > file.size * WORTH_IT:
            raise NotNeeded(t("It is small already, so the original stays."))
        return Made(made, ".pdf")

    def _clean(self, job: Job, file: InputFile, folder: Path, options: dict[str, Any],
               tell: Callable[[float], None]) -> Made:  # fmt: skip
        made, _ = self.papers.make(
            job, folder, [file], self._all_pages(file), Layout(), comments=options["comments"]
        )
        return Made(made, ".pdf")


def _whole(value: object, most: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value < most


def _places(value: object, count: int) -> list[int]:
    """Check the chosen pages. Nothing means all of them."""
    if value is None:
        return list(range(count))
    if not isinstance(value, list) or not value or not all(_whole(at, count) for at in value):
        raise Problem("Choose at least one page.")
    return sorted(set(value))


def _results(value: object, files: Sequence[InputFile]) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not 0 < len(value) <= MAX_RESULTS:
        raise Problem(t("Veil makes 1 to {most} files at once.", most=MAX_RESULTS))
    results, total = [], 0
    for item in value:
        name, pages = (item.get("name"), item.get("pages")) if isinstance(item, dict) else (None, None)
        if not isinstance(name, str) or not isinstance(pages, list) or not pages:
            raise Problem("Choose at least one page.")
        total += len(pages)
        if total > MAX_PAGES:
            raise Problem(t("A task can have up to {most} pages.", most=number_text(MAX_PAGES)))
        for page in pages:
            if (
                not isinstance(page, list) or len(page) != 3 or not _whole(page[0], len(files))
                or not _whole(page[1], MAX_PAGES) or page[2] not in (0, 90, 180, 270)
                or (page[1] and files[page[0]].kind == "image")
            ):  # fmt: skip
                raise Problem("Veil does not know one of these pages. Please choose the files again.")
        if len({(page[0], page[1]) for page in pages}) != len(pages):
            raise Problem("Each page can only be there once.")
        results.append({"name": _name(name), "pages": pages})
    return results


def _name(name: str) -> str:
    """The name of a new file, without its ending. Delivery makes it safe for every system."""
    name = " ".join(name.split())[:120]
    return (name[:-4] if name.lower().endswith(".pdf") else name).strip(" .") or t("Document")
