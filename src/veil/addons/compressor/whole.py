# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Makes the files of a whole folder smaller. The results wait until somebody looked at them.

Then they are saved somewhere else, or take the place of their originals. The addon that knows the folder does that, keeps
every original in its recycle bin, and refuses whatever this person may not change.
"""

from __future__ import annotations

import threading
import zipfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from veil.addons.compressor.making import SMALL_ALREADY, Maker
from veil.addons.compressor.plan import FIXES, Wishes, stronger, with_fix
from veil.addons.compressor.runs import (
    DONE,
    FAILED,
    MOST_FILES,
    REPLACED,
    SKIPPED,
    WAITING,
    About,
    Row,
    Run,
    Runs,
)
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.filing import has_room
from veil.core.i18n import N, many, t
from veil.core.inputs import MOVING, STILL, Seen
from veil.core.job import UNFINISHED, Job, JobHandler
from veil.core.media.work import MAX_BYTES, Delivery, Failed, Guard, NotNeeded, attempt, check_folder, new_row
from veil.core.routes import Call, Reply, Route
from veil.core.zipping import safe_name, unique
from veil.security.files import replace as move
from veil.security.paths import exact_folder, make_folder, names_like

TIMEOUT = 48 * 3600.0
INSIDE = "Compressed"
MEDIA = {"video": ["video"], "photo": [STILL], "moving": [MOVING], "all": ["image", "video", "audio"]}
SHOWN = 100  # Videos to choose from for checking the quality.
CHOOSE = N("Choose at least one file.")


class Whole:
    def __init__(
        self, context: AddonContext, maker: Maker, runs: Runs, read: Callable[[Call, bool], Wishes]
    ) -> None:
        """``read`` returns the settings that a page sent. It also learns whether there are videos or sound."""
        self._context, self._maker, self._runs, self._read = context, maker, runs, read
        self._lock = threading.Lock()

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "folders", self.folders),
            Route("GET", "inside", self.inside),
            Route("GET", "runs", self.runs),
            Route("GET", "rows", self.rows),
            Route("POST", "folder", self.start),
            Route("POST", "retry", self.retry),
            Route("POST", "replace", self.replace),
            Route("POST", "copies", self.copies),
            Route("POST", "discard", self.discard),
        )

    def handlers(self) -> Mapping[str, JobHandler]:
        return {
            # A large folder takes hours. Veil may be closed or updated meanwhile, and then goes on with the next file.
            "folder": JobHandler(run=self._compress, timeout=TIMEOUT, max_bytes=MAX_BYTES, resume=True),
            "replace": JobHandler(run=self._replace, timeout=TIMEOUT, max_bytes=MAX_BYTES),
            "copies": JobHandler(run=self._save, timeout=TIMEOUT, max_bytes=MAX_BYTES),
        }

    # --- Requests ---

    def folders(self, call: Call) -> Reply:
        """The outermost folders, or what is inside of one."""
        ref = call.text("folder", 80)
        if not ref:
            found = [
                {"id": one.id, "name": one.name, "change": one.change}
                for one in self._context.inputs.folders()
            ]
            return {"folders": found}
        one = self._context.inputs.look_into(ref)
        return {
            "id": one.id, "name": one.name, "change": one.change,
            "trail": [{"id": number, "name": name} for number, name in one.trail],
            "folders": [{"id": number, "name": name, "count": count} for number, name, count in one.folders],
        }  # fmt: skip

    def _files(self, call: Call) -> tuple[str, str, bool, list[dict[str, Any]], int]:
        ref, media = call.text("folder", 80), call.text("media", 10) or "all"
        if media not in MEDIA:
            raise Problem("Choose which files should become smaller.")
        deep = call.data.get("deep") not in {False, "0"}
        page = self._context.inputs.below(ref, MEDIA[media], deep=deep, limit=MOST_FILES)
        return ref, media, deep, list(page.items), page.total

    def inside(self, call: Call) -> Reply:
        """What a run with this folder would take."""
        _, _, _, files, total = self._files(call)
        return {
            "count": len(files), "size": sum(file["size"] for file in files), "more": total - len(files),
            "films": any(file["kind"] != "image" for file in files),
            "videos": [file for file in files if file["kind"] == "video"][:SHOWN],
        }  # fmt: skip

    def runs(self, call: Call) -> Reply:
        self._runs.tidy(self._busy())
        return {"runs": [self._about(run) for run in self._runs.all()]}

    def _about(self, run: Run) -> dict[str, Any]:
        try:
            change = self._context.inputs.look_into(run.about.folder).change
            owner = self._context.inputs.owner_of(run.about.folder)
        except Problem:
            change, owner = False, ""
        return {**run.summary(), "change": change, "owner": owner, "busy": self._is_busy(run)}

    def rows(self, call: Call) -> Reply:
        run = self._runs.find(call.text("run", 40))
        return {**run.page(call.text("state", 10), call.number("from", 0), call.number("limit", 50)), "run": self._about(run)}  # fmt: skip

    def _is_busy(self, run: Run) -> bool:
        job = self._context.job(run.about.job) if run.about.job else None
        return job is not None and job.state in UNFINISHED

    def _busy(self) -> list[str]:
        return [run.id for run in self._runs.all() if self._is_busy(run)]

    def _free(self, call: Call) -> Run:
        run = self._runs.find(call.text("run", 40))
        if self._is_busy(run):
            raise Problem("Veil still works with these files. Wait until it is done.", status=409)
        return run

    def _submit(self, run: Run, kind: str, title: str, total: int, **params: Any) -> Reply:
        job = self._context.submit(kind, {"run": run.id, **params}, title=title, total=total)
        run.about.job = job.id
        run.save()
        return {"job": job.snapshot(), "run": run.id}

    def start(self, call: Call) -> Reply:
        ref, media, deep, files, _ = self._files(call)
        if not files:
            raise Problem("There are no fitting files in this folder.")
        wishes = self._read(call, any(file["kind"] != "image" for file in files))
        name = self._context.inputs.look_into(ref).name
        # Each result is smaller than its original, but nobody knows by how much. The task watches the free space.
        check_folder(self._context, "", max(file["size"] for file in files))
        rows = [Row(file["ref"], file["name"], file["kind"], file["inside"], file["size"], file["thumb"]) for file in files]  # fmt: skip
        with self._lock:
            self._runs.tidy(self._busy(), 1)
            run = self._runs.make(About(ref, name, media, deep, asdict(wishes)), rows)
            return self._submit(run, "folder", t("Compressing {what}", what=f"“{name}”"), len(rows))

    def retry(self, call: Call) -> Reply:
        """Try some files again, or go on with the rest. ``fix`` says what should be different."""
        state, fix = call.text("state", 10), call.text("fix", 10)
        if state not in {WAITING, FAILED, SKIPPED} or (fix and fix not in FIXES):
            raise Problem("Choose what should be different this time.")
        with self._lock:
            run = self._free(call)
            wanted = call.data.get("files")
            numbers = [number for number in run.numbers(state) if state == WAITING or not fix or run.rows[number].fix == fix]  # fmt: skip
            if isinstance(wanted, list):
                numbers = [number for number in numbers if number in wanted]
            if not numbers:
                raise Problem(CHOOSE)
            for number in numbers:
                run.set(number, state=WAITING, using=fix or run.rows[number].using, note="", fix="")
            run.about.halted = run.about.halted_fix = ""
            title = t("Compressing {what}", what=f"“{run.about.name}”")
            return self._submit(run, "folder", title, len(numbers), numbers=numbers, patient=state == WAITING and not fix)  # fmt: skip

    def _ready(self, run: Run, call: Call) -> list[int]:
        """The finished files that somebody wants. ``without`` are those that were taken out."""
        without = call.data.get("without")
        left_out = set(without) if isinstance(without, list) and all(isinstance(one, int) for one in without) else set()  # fmt: skip
        numbers = [number for number in run.numbers(DONE) if number not in left_out]
        if not numbers:
            raise Problem(CHOOSE)
        return numbers

    def replace(self, call: Call) -> Reply:
        with self._lock:
            run = self._free(call)
            if not self._context.inputs.look_into(run.about.folder).change:
                raise Problem("You may look at this folder, but not change anything in it.", status=403)
            numbers = self._ready(run, call)
            if call.number("count", -1) != len(numbers):  # What the page showed before somebody said yes.
                raise Problem("Something changed in the meantime. Look at the results again.", status=409)
            title = t("Replacing {what}", what=many(len(numbers), "{n} original", "{n} originals"))
            return self._submit(run, "replace", title, len(numbers), numbers=numbers)

    def copies(self, call: Call) -> Reply:
        with self._lock:
            run = self._free(call)
            numbers, folder = self._ready(run, call), call.text("folder", 64)
            check_folder(self._context, folder, sum(run.rows[number].after for number in numbers))
            title = t("Saving {what}", what=many(len(numbers), "{n} file", "{n} files"))
            return self._submit(run, "copies", title, len(numbers), numbers=numbers, folder=folder)

    def discard(self, call: Call) -> Reply:
        with self._lock:
            self._runs.remove(self._free(call))
        return {}

    # --- Compressing ---

    def _compress(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        run = self._runs.find(params["run"])
        wishes = Wishes(**run.about.wishes)
        numbers = params.get("numbers") or list(range(len(run.rows)))
        guard = Guard(worked=bool(params.get("patient")))
        for place, number in enumerate(numbers):
            job.check()
            row = run.rows[number]
            if row.state != WAITING:  # It was finished before Veil was closed.
                continue
            job.progress(done=place, current=row.name)
            problem = self._one(job, run, number, with_fix(wishes, row.using), lambda part, at=place: job.progress(done=at, part=part))  # type: ignore[misc]  # fmt: skip
            row = run.rows[number]
            if guard.is_broken(row.state, problem) and place + 1 < len(numbers):
                run.about.halted, run.about.halted_fix = row.note, row.fix
                run.save()
                break
        job.progress(done=len(numbers))
        return {"run": run.id}

    def _one(
        self, job: Job, run: Run, number: int, wishes: Wishes, tell: Callable[[float], None]
    ) -> Failed | None:
        result, problem = new_row(), None
        with attempt(job, result) as work:
            file = self._context.inputs.open(run.rows[number].ref)
            seen = Seen.of(file.path)
            result["before"] = seen.size
            run.set(number, before=seen.size, path=str(seen.path), modified=seen.modified)
            try:
                made = self._maker.make(job, file, work, wishes, max(0, seen.size - 1), tell)
            except Failed as exc:
                problem = exc
                raise
            size = made.path.stat().st_size
            if size >= seen.size:
                raise NotNeeded(SMALL_ALREADY, stronger(wishes))
            if Seen.of(file.path) != seen:
                raise Problem("The file changed while Veil worked with it. Try it again.")
            move(made.path, run.made / f"{number}{made.ending}")
            result |= {"state": DONE, "after": size, "note": made.note, "ending": made.ending}
        if result["state"] != DONE:
            job.check()  # Closing Veil ends other programs, too. That says nothing about the file.
        run.set(number, state=result["state"], note=result["note"], fix=result["fix"], ending=result.get("ending", ""),
                after=result["after"] if result["state"] == DONE else 0)  # fmt: skip
        return problem

    # --- Afterwards ---

    def _replace(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        """Each file for itself. What does not work stays as it was, and its row says why."""
        run, saved, failed = self._runs.find(params["run"]), 0, 0
        for place, number in enumerate(params["numbers"]):
            job.check()
            row = run.rows[number]
            job.progress(done=place, current=row.name)
            try:
                made = run.file(number)
                if row.state != DONE or made.stat().st_size != row.after:
                    raise Problem("The smaller file is not here any more. Compress it again.")
                name = self._context.inputs.swap(row.ref, made, row.ending, row.seen)
            except (Problem, OSError) as exc:
                failed += 1
                note = str(exc) if isinstance(exc, Problem) else t("The file could not be read or written.")
                if _is_same(row.seen):
                    run.set(number, note=note)
                else:  # The smaller file was made from something that is not there any more.
                    run.set(number, state=FAILED, note=note, fix="again")
                    run.file(number).unlink(missing_ok=True)
                continue
            run.set(number, state=REPLACED, name=name, note="")
            made.unlink(missing_ok=True)
            saved += row.before - row.after
        job.progress(done=len(params["numbers"]))
        return {"run": run.id, "replaced": len(params["numbers"]) - failed, "failed": failed, "saved": saved}

    def _save(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        run = self._runs.find(params["run"])
        if not params["folder"]:
            return self._pack(job, run, params["numbers"])
        delivery = Delivery.open(self._context, job, params["folder"], INSIDE)
        top = delivery.target
        for place, number in enumerate(params["numbers"]):
            job.check()
            row = run.rows[number]
            job.progress(done=place, current=row.name)
            delivery.target = _way(top, row.inside)
            delivery.add_copy(run.file(number), f"{Path(row.name).stem}{row.ending}")
        job.progress(done=len(params["numbers"]))
        return {"run": run.id, "saved_in": delivery.folder.name if delivery.folder else "", "inside": INSIDE}

    def _pack(self, job: Job, run: Run, numbers: list[int]) -> dict[str, Any]:
        """One ZIP file with the same folders."""
        used: set[str] = set()
        if not has_room(job.folder, sum(run.rows[number].after for number in numbers)):
            raise Problem("There is not enough free disk space.")
        with zipfile.ZipFile(job.folder / f"{INSIDE}.zip", "x", zipfile.ZIP_STORED) as archive:
            for place, number in enumerate(numbers):
                row = run.rows[number]
                job.progress(done=place, current=row.name)
                inside = "/".join(safe_name(part, "folder") for part in row.inside.split("/") if part)
                name = unique(inside, safe_name(f"{Path(row.name).stem}{row.ending}", "file"), used)
                with run.file(number).open("rb") as file, archive.open(name, "w", force_zip64=True) as out:
                    while chunk := file.read(1024 * 1024):
                        job.check(len(chunk))
                        out.write(chunk)
        job.file = f"{INSIDE}.zip"
        job.progress(done=len(numbers))
        return {"run": run.id}


def _is_same(seen: Seen) -> bool:
    try:
        return Seen.of(seen.path) == seen
    except OSError:
        return False


def _way(top: Path, inside: str) -> Path:
    """Return the same folder below ``top``, and make it if it is missing. What cannot be made is left out."""
    relative = ""
    for part in inside.split("/"):
        here = exact_folder(top, relative)
        if not part or here is None:
            break
        same = names_like(here, part)
        try:
            if not same and make_folder(top, relative, part) is None:
                break
        except OSError:
            break
        relative = f"{relative}/{same[0] if same else part}".lstrip("/")
    return exact_folder(top, relative) or top
