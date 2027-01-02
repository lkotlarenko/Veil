# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""One job that makes a new file from each chosen file.

Results are made in the job's own folder. A finished one goes into a folder of the
user under a free name, or waits as a download. The chosen files are only read.
"""

from __future__ import annotations

import errno
import json
import shutil
import zipfile
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any

from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.filing import clean_up, has_room, save_free
from veil.core.i18n import many, t
from veil.core.inputs import MAX_FILES, InputFile
from veil.core.job import Job, JobHandler
from veil.core.routes import Call
from veil.core.shared import SharedFolder
from veil.core.zipping import safe_name, unique
from veil.security.files import private_folder, write_private
from veil.security.paths import folder_inside

CHUNK = 1024 * 1024
TIMEOUT = 12 * 3600.0
MAX_BYTES = 64 * 1024**3
FINISHED = "finished.json"  # What a job has done already, for the time after Veil was closed.


@dataclass(frozen=True)
class Made:
    """A finished file in the work folder. ``ending`` starts with a dot."""

    path: Path
    ending: str
    note: str = ""


class NotNeeded(Exception):
    """The file is better left as it is. The text tells the user why, and ``fix`` what would change that."""

    def __init__(self, message: str, fix: str = "") -> None:
        super().__init__(message)
        self.fix = fix


class Failed(Problem):
    """One file did not work. ``cause`` says why in one word, and ``fix`` what could help, for a button of the page.

    With ``always``, every other file would fail in the same way, so nobody has to wait for them.
    """

    def __init__(self, message: str, cause: str, fix: str = "", *, always: bool = False) -> None:
        super().__init__(message)
        self.cause, self.fix, self.always = cause, fix, always


DAMAGED = "damaged"  # The cause that has nothing to do with the settings or the computer.
ENOUGH = 3


@dataclass
class Guard:
    """Ends a long task early if something is wrong with the settings or the computer, and not with single files."""

    failures: int = 0
    worked: bool = False

    def is_broken(self, state: str, problem: Failed | None) -> bool:
        """Call this after every file."""
        if state != "failed":
            self.failures, self.worked = 0, self.worked or state == "done"
            return False
        if problem is None or problem.cause == DAMAGED:
            return False
        self.failures += 1
        return problem.always or (self.failures >= ENOUGH and not self.worked)


ZIP, EACH = "zip", "each"


def wanted_download(call: Call) -> str:
    """Return how the results are downloaded, also next to a folder: as one ZIP file, one by one, or not at all."""
    chosen = call.text("download", 8)
    if chosen not in {"", ZIP, EACH}:
        raise Problem("Choose where the results go.")
    return chosen


Make = Callable[[Job, InputFile, Path, dict[str, Any], Callable[[float], None]], Made]


@dataclass
class Delivery:
    """Puts results where the user wants them. Nothing is ever replaced."""

    context: AddonContext
    job: Job
    folder: SharedFolder | None
    target: Path
    download: str = ""  # What ``wanted_download`` returned.
    names: list[str] = field(default_factory=list)
    _used: set[str] = field(default_factory=set)

    @classmethod
    def open(
        cls, context: AddonContext, job: Job, folder_id: str, inside: str, download: str = "", place: str = ""
    ) -> Delivery:
        """``inside`` is the folder that Veil makes in the chosen one. For ``place``, see ``SharedFolders.find``."""
        if not folder_id:
            return cls(context, job, None, private_folder(job.folder / "ready"), download)
        folder = context.shared.find(folder_id, place)
        try:
            target = folder_inside(folder.path, inside)
        except OSError:
            target = None
        if target is None:
            raise Problem(t("Veil cannot write into “{name}”. Choose another folder.", name=folder.name))
        clean_up(target)
        return cls(context, job, folder, target, download)

    @property
    def _ready(self) -> Path:
        """Where the files for a download wait."""
        return self.target if self.folder is None else private_folder(self.job.folder / "ready")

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
            if self.download:
                made.replace(self._ready / name)  # The name is free there, too, because it was in the folder.
            else:
                self.job.forget_bytes(made.stat().st_size)
            self.context.shared.added(self.folder, [self.target / name])
        self.names.append(name)
        return name

    def take_back(self, row: dict[str, Any]) -> bool:
        """Count a result of an earlier start again. Returns whether it is still there."""
        if self.folder is None or self.download:
            place, kept = self._ready / row["name"], self.target / row["name"]
            if not place.is_file() and kept.is_file():  # It was already packed when Veil was closed.
                shutil.copyfile(kept, place)
            if not place.is_file() or place.stat().st_size != row["after"]:
                return False
            self.job.check(row["after"])
        if self.folder is None:
            self._used.add(row["name"].casefold())
        self.names.append(row["name"])
        return True

    def add_copy(self, made: Path, name: str) -> str:
        """Put a copy of a file into the folder of the user, and return the name it got. ``made`` stays."""
        if self.folder is None:
            raise Problem("Choose where the results go.")
        self.check_room(made.stat().st_size)
        name = self._copy(made, safe_name(name, "file").lstrip(".- ") or "file")
        self.context.shared.added(self.folder, [self.target / name])
        return name

    def _copy(self, made: Path, name: str) -> str:
        def fill(output: IO[bytes]) -> None:
            with made.open("rb") as file:
                while chunk := file.read(CHUNK):
                    self.job.check()
                    output.write(chunk)
            self.job.check()

        return save_free(self.target, name, fill)

    def finish(self, zip_name: str) -> None:
        """Offer the results as a download if they did not go into a folder, or if somebody wants both."""
        if (self.folder is not None and not self.download) or not self.names:
            return
        ready = self._ready
        if len(self.names) == 1:
            self.job.file = self.names[0]
            (ready / self.job.file).replace(self.job.folder / self.job.file)
        else:
            with zipfile.ZipFile(self.job.folder / zip_name, "x", zipfile.ZIP_STORED) as archive:
                for name in self.names:
                    with (
                        (ready / name).open("rb") as file,
                        archive.open(name, "w", force_zip64=True) as out,
                    ):
                        while chunk := file.read(CHUNK):
                            self.job.check()
                            out.write(chunk)
                    (ready / name).unlink()
            self.job.file = zip_name
        shutil.rmtree(ready, ignore_errors=True)
        size = (self.job.folder / self.job.file).stat().st_size
        self.job.forget_bytes(self.job.size - size)


def check_folder(context: AddonContext, folder_id: str, needed: int) -> None:
    """Refuse work before it starts if its results would not fit. Without a folder, they become a download."""
    room = [context.shared.find(folder_id).path] if folder_id else []
    if not all(has_room(folder, needed) for folder in [*room, context.inputs.folder]):
        raise Problem("There is not enough free disk space.")


def new_row(name: str = "", ref: str = "") -> dict[str, Any]:
    """What the page learns about one result. With ``ref``, it can try the file again, and ``fix`` says how."""
    return {"name": name, "state": "failed", "before": 0, "after": 0, "note": "", "ref": ref, "fix": ""}


@contextmanager
def attempt(job: Job, row: dict[str, Any]) -> Iterator[Path]:
    """Make one result in an empty folder. If that fails, only its row says so and the job goes on."""
    work = private_folder(job.folder / "work")
    written = job.size
    try:
        yield work
    except NotNeeded as exc:
        row |= {"state": "kept", "after": row["before"], "note": str(exc), "fix": exc.fix}
    except Problem as exc:
        row |= {"note": str(exc), "fix": exc.fix if isinstance(exc, Failed) else ""}
    except OSError as exc:
        job.check()
        if exc.errno == errno.ENOSPC:
            raise
        row["note"] = t("The file could not be read or written.")
    finally:
        shutil.rmtree(work, ignore_errors=True)
        if row["state"] != "done":
            job.forget_bytes(job.size - written)


def conclude(delivery: Delivery, rows: list[dict[str, Any]], inside: str) -> dict[str, Any]:
    """End a job. It only counts as failed if nothing worked."""
    delivery.job.progress(done=len(rows))
    if all(row["state"] in {"failed", "waiting"} for row in rows):
        delivery.job.result = {"files": rows}  # The page offers to try them again.
        reasons = {row["note"] for row in rows if row["state"] == "failed"}
        raise Problem(
            reasons.pop() if len(reasons) == 1 else "None of the files could be used. They may be damaged."
        )
    delivery.finish(f"{inside}.zip")
    zipped = delivery.job.file == f"{inside}.zip" and len(delivery.names) > 1
    return {
        "files": rows, "folder": delivery.folder.name if delivery.folder else "", "inside": inside, "download": delivery.download,
        "entries": delivery.names if zipped else [],  # These can also be downloaded one by one, see ``job_entry``.
    }  # fmt: skip


@dataclass(frozen=True)
class FileTool:
    """What Compressor and Converter have in common. ``make`` does the work for one file."""

    context: AddonContext
    kind: str
    verb: str  # Such as "Compressing {what}".
    inside: str  # Such as "Compressed".
    kinds: tuple[str, ...]
    make: Make
    resume: bool = False  # Go on after Veil was closed, without doing the finished files again.

    def handler(self) -> JobHandler:
        return JobHandler(
            run=self.run, timeout=TIMEOUT, max_bytes=MAX_BYTES, resume=self.resume, keeps=self.resume
        )

    def submit(self, call: Call, options: dict[str, Any], needed: int = 0) -> Job:
        """Check what the page sent and start. ``needed`` is a guess of the bytes that are written."""
        files = self.context.inputs.open_all(call.data.get("files"), self.kinds)
        folder_id = call.text("folder", 64)
        check_folder(self.context, folder_id, needed)
        what = f"“{files[0].name}”" if len(files) == 1 else many(len(files), "{n} file", "{n} files")
        params = {
            "files": [file.ref for file in files],
            "folder": folder_id,
            "place": str(self.context.shared.find(folder_id).path) if folder_id else "",
            "download": wanted_download(call),
            "options": options,
        }
        return self.context.submit(self.kind, params, title=t(self.verb, what=what), total=len(files))

    def run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        delivery = Delivery.open(self.context, job, params["folder"], self.inside, params.get("download", ""), params.get("place", ""))  # fmt: skip
        rows = self._finished(delivery, params["files"]) if self.resume else []
        guard = Guard(worked=any(row["state"] == "done" for row in rows))
        for number, ref in list(enumerate(params["files"][:MAX_FILES]))[len(rows) :]:
            job.check()
            row, problem = self._one(job, delivery, number, ref, params["options"])
            if row["state"] != "done":
                job.check()  # Closing Veil ends other programs, too. That says nothing about the file.
            rows.append(row)
            if self.resume:
                write_private(job.folder / FINISHED, json.dumps(rows).encode())
            if guard.is_broken(row["state"], problem):
                rows += [self._left(rest) for rest in params["files"][number + 1 : MAX_FILES]]
                break
        result = conclude(delivery, rows, self.inside)
        (job.folder / FINISHED).unlink(missing_ok=True)
        return result

    @staticmethod
    def _finished(delivery: Delivery, files: Sequence[str]) -> list[dict[str, Any]]:
        """What was done before Veil was closed, up to the first file whose result is not there any more."""
        folder = delivery.job.folder
        shutil.rmtree(folder / "work", ignore_errors=True)
        for path in folder.glob("*.zip"):
            path.unlink()  # It was not complete.
        try:
            before = json.loads((folder / FINISHED).read_text("utf-8"))
        except (OSError, ValueError):
            return []
        found: list[dict[str, Any]] = []
        for row, ref in zip(before, files, strict=False):
            if row.get("ref") != ref or (row["state"] == "done" and not delivery.take_back(row)):
                break
            found.append(row)
        return found

    def _one(
        self, job: Job, delivery: Delivery, number: int, ref: str, options: dict[str, Any]
    ) -> tuple[dict[str, Any], Failed | None]:
        row = new_row(ref=ref)
        problem = None
        with attempt(job, row) as work:
            file = self.context.inputs.open(ref)
            row |= {"name": file.name, "before": file.size}
            job.progress(done=number, current=file.name)
            try:
                made = self.make(job, file, work, options, lambda part: job.progress(done=number, part=part))
            except Failed as exc:
                problem = exc
                raise
            job.check()
            size = made.path.stat().st_size
            name = delivery.add(made.path, f"{Path(file.name).stem}{made.ending}")
            row |= {"name": name, "state": "done", "after": size, "note": made.note}
        return row, problem

    def _left(self, ref: str) -> dict[str, Any]:
        """The row of a file that nobody tried, because the others all failed."""
        try:
            file = self.context.inputs.open(ref)
        except Problem:
            return new_row(ref=ref)
        return {**new_row(file.name, ref), "state": "waiting", "before": file.size}
