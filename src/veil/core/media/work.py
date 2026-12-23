# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""One job that makes a new file from each chosen file.

Results are made in the job's own folder. A finished one goes into a folder of the
user under a free name, or waits as a download. The chosen files are only read.
"""

from __future__ import annotations

import errno
import shutil
import zipfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any

from veil.core.contract import AddonContext, Call
from veil.core.errors import Problem
from veil.core.filing import clean_up, has_room, save_new
from veil.core.inputs import MAX_FILES, InputFile
from veil.core.jobs import Job, JobHandler
from veil.core.shared import SharedFolder
from veil.core.zipping import safe_name, unique
from veil.security.files import private_folder
from veil.security.paths import folder_inside

CHUNK = 1024 * 1024
MAX_NUMBER = 999
TIMEOUT = 12 * 3600.0
MAX_BYTES = 64 * 1024**3


@dataclass(frozen=True)
class Made:
    """A finished file in the work folder. ``ending`` starts with a dot."""

    path: Path
    ending: str
    note: str = ""


class NotNeeded(Exception):
    """The file is better left as it is. The text tells the user why."""


Make = Callable[[Job, InputFile, Path, dict[str, Any], Callable[[float], None]], Made]


@dataclass
class Delivery:
    """Puts results where the user wants them. Nothing is ever replaced."""

    context: AddonContext
    job: Job
    folder: SharedFolder | None
    target: Path
    names: list[str] = field(default_factory=list)
    _used: set[str] = field(default_factory=set)

    @classmethod
    def open(cls, context: AddonContext, job: Job, folder_id: str, inside: str) -> Delivery:
        """``inside`` is the folder that Veil makes in the chosen one."""
        if not folder_id:
            return cls(context, job, None, private_folder(job.folder / "ready"))
        folder = context.shared.find(folder_id)
        try:
            target = folder_inside(folder.path, inside)
        except OSError:
            target = None
        if target is None:
            raise Problem(f"Veil cannot write into “{folder.name}”. Choose another folder.")
        clean_up(target)
        return cls(context, job, folder, target)

    def check_room(self, needed: int) -> None:
        if not has_room(self.target, needed) or not has_room(self.job.folder, needed):
            raise Problem("There is not enough free disk space.")

    def add(self, made: Path, name: str) -> str:
        """Move a finished file to its place and return the name it got."""
        name = safe_name(name, "file").lstrip(".- ") or "file"
        if self.folder is None:
            name = unique("", name, self._used)
            made.replace(self.target / name)
        else:
            self.check_room(made.stat().st_size)
            name = self._copy(made, name)
            self.job.forget_bytes(made.stat().st_size)
            self.context.shared.added(self.folder, [self.target / name])
        self.names.append(name)
        return name

    def _copy(self, made: Path, name: str) -> str:
        def fill(output: IO[bytes]) -> None:
            with made.open("rb") as file:
                while chunk := file.read(CHUNK):
                    self.job.check()
                    output.write(chunk)
            self.job.check()

        stem, ending = Path(name).stem, Path(name).suffix
        for number in range(1, MAX_NUMBER + 1):
            candidate = name if number == 1 else f"{stem} ({number}){ending}"
            if save_new(self.target, candidate, fill):
                return candidate
        raise Problem("There are too many files with this name in the folder.")

    def finish(self, zip_name: str) -> None:
        """Offer the results as a download if they did not go into a folder."""
        if self.folder is not None or not self.names:
            return
        if len(self.names) == 1:
            self.job.file = self.names[0]
            (self.target / self.job.file).replace(self.job.folder / self.job.file)
        else:
            with zipfile.ZipFile(self.job.folder / zip_name, "x", zipfile.ZIP_STORED) as archive:
                for name in self.names:
                    with (
                        (self.target / name).open("rb") as file,
                        archive.open(name, "w", force_zip64=True) as out,
                    ):
                        while chunk := file.read(CHUNK):
                            self.job.check()
                            out.write(chunk)
                    (self.target / name).unlink()
            self.job.file = zip_name
        shutil.rmtree(self.target, ignore_errors=True)
        size = (self.job.folder / self.job.file).stat().st_size
        self.job.forget_bytes(self.job.size - size)


def check_folder(context: AddonContext, folder_id: str, needed: int) -> None:
    """Refuse work before it starts if its results would not fit. Without a folder, they become a download."""
    room = [context.shared.find(folder_id).path] if folder_id else []
    if not all(has_room(folder, needed) for folder in [*room, context.inputs.folder]):
        raise Problem("There is not enough free disk space.")


def new_row(name: str = "") -> dict[str, Any]:
    """What the page learns about one result."""
    return {"name": name, "state": "failed", "before": 0, "after": 0, "note": ""}


@contextmanager
def attempt(job: Job, row: dict[str, Any]) -> Iterator[Path]:
    """Make one result in an empty folder. If that fails, only its row says so and the job goes on."""
    work = private_folder(job.folder / "work")
    written = job.size
    try:
        yield work
    except NotNeeded as exc:
        row |= {"state": "kept", "after": row["before"], "note": str(exc)}
    except Problem as exc:
        row["note"] = str(exc)
    except OSError as exc:
        job.check()
        if exc.errno == errno.ENOSPC:
            raise
        row["note"] = "The file could not be read or written."
    finally:
        shutil.rmtree(work, ignore_errors=True)
        if row["state"] != "done":
            job.forget_bytes(job.size - written)


def conclude(delivery: Delivery, rows: list[dict[str, Any]], inside: str) -> dict[str, Any]:
    """End a job. It only counts as failed if nothing worked."""
    delivery.job.progress(done=len(rows))
    if all(row["state"] == "failed" for row in rows):
        raise Problem(
            rows[0]["note"] if len(rows) == 1 else "None of the files could be used. They may be damaged."
        )
    delivery.finish(f"{inside}.zip")
    return {"files": rows, "folder": delivery.folder.name if delivery.folder else "", "inside": inside}


@dataclass(frozen=True)
class FileTool:
    """What Compressor and Converter have in common. ``make`` does the work for one file."""

    context: AddonContext
    kind: str
    verb: str  # Such as "Compressing".
    inside: str  # Such as "Compressed".
    kinds: tuple[str, ...]
    make: Make

    def handler(self) -> JobHandler:
        return JobHandler(run=self.run, timeout=TIMEOUT, max_bytes=MAX_BYTES)

    def submit(self, call: Call, options: dict[str, Any], needed: int = 0) -> Job:
        """Check what the page sent and start. ``needed`` is a guess of the bytes that are written."""
        files = self.context.inputs.open_all(call.data.get("files"), self.kinds)
        folder_id = call.text("folder", 64)
        check_folder(self.context, folder_id, needed)
        what = f"“{files[0].name}”" if len(files) == 1 else f"{len(files)} files"
        params = {"files": [file.ref for file in files], "folder": folder_id, "options": options}
        return self.context.submit(self.kind, params, title=f"{self.verb} {what}", total=len(files))

    def run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        delivery = Delivery.open(self.context, job, params["folder"], self.inside)
        rows: list[dict[str, Any]] = []
        for number, ref in enumerate(params["files"][:MAX_FILES]):
            job.check()
            rows.append(self._one(job, delivery, number, ref, params["options"]))
        return conclude(delivery, rows, self.inside)

    def _one(
        self, job: Job, delivery: Delivery, number: int, ref: str, options: dict[str, Any]
    ) -> dict[str, Any]:
        row = new_row()
        with attempt(job, row) as work:
            file = self.context.inputs.open(ref)
            row |= {"name": file.name, "before": file.size}
            job.progress(done=number, current=file.name)
            made = self.make(job, file, work, options, lambda part: job.progress(done=number, part=part))
            job.check()
            size = made.path.stat().st_size
            name = delivery.add(made.path, f"{Path(file.name).stem}{made.ending}")
            row |= {"name": name, "state": "done", "after": size, "note": made.note}
        return row
