# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A private Veil for people who write addons. ``addon.py`` uses it for its commands ``test`` and ``try``.

It keeps its data in a folder of its own, only this computer can reach it, and it runs the addon exactly like the Veil
at home: the same package, the same frame, the same process without permissions.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
import threading
import time
import webbrowser
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any, cast

from veil.app import Application
from veil.core.community.guest import Guest
from veil.core.errors import Problem
from veil.core.folders import Folders
from veil.core.job import SUCCEEDED, UNFINISHED, Job
from veil.core.routes import Call

QUESTIONS = Path(".tests") / "questions.json"
FIELDS = {"run", "task", "tool", "link", "data", "settings", "files", "answer", "problem", "file"}
KINDS = {"run", "task", "tool", "link"}
MAX_FILE = 100 * 1024**2


@contextmanager
def private_veil(keep: Path | None = None) -> Iterator[Application]:
    """Open a Veil whose data is deleted afterwards, unless there is a folder to keep it in."""
    with tempfile.TemporaryDirectory(prefix="veil-addon-", ignore_cleanup_errors=True) as place:
        folder = keep or Path(place)
        app = Application(
            Folders(folder, folder / "cache", folder / "logs", folder).create(), announce=_say_code
        )
        try:
            app.community.allow(True)
            yield app
        finally:
            app.close()


def _say_code(code: str) -> None:
    print(f"\n  Choose any password for this trial. The code for it is: {code}\n", flush=True)


def _finished(app: Application, job: Job) -> Job:
    while job.state in UNFINISHED:
        time.sleep(0.02)
    return job


def install(app: Application, package: Path) -> Guest:
    """Install the package the way a click does, also over the same version."""
    digest = hashlib.sha256(package.read_bytes()).hexdigest()
    job = _finished(app, app.community.install_file(package, digest))
    if job.state != SUCCEEDED:
        raise Problem(job.error or "The addon could not be installed.")
    return cast(Guest, app.addons.addons[str(job.result["addon"])])


# --- Testing ---


def _hand_over(app: Application, addon: Guest, names: list[str], folder: Path, state: dict[str, Any]) -> list[str]:  # fmt: skip
    """Give files of the author to the addon, as if somebody had chosen them."""
    refs = []
    for name in names:
        path = (folder / name).resolve()
        if not path.is_relative_to(folder.resolve()) or not path.is_file() or path.stat().st_size > MAX_FILE:
            raise Problem(f"There is no usable file {name} in {folder.name}.")
        data = path.read_bytes()
        upload = app.addons.inputs.upload(path.name, len(data))
        try:
            upload.write(data)
            refs.append(upload.finish().ref)
        finally:
            app.addons.inputs.arrived(upload)
    addon.give(Call({"refs": refs}, state=state))
    return refs


def _contains(found: Any, wanted: Any) -> bool:
    """Whether everything that the author expects is there. An answer may have more fields."""
    if isinstance(wanted, Mapping):
        return isinstance(found, Mapping) and all(key in found and _contains(found[key], value) for key, value in wanted.items())  # fmt: skip
    if isinstance(wanted, list):
        return isinstance(found, list) and len(found) == len(wanted) and all(map(_contains, found, wanted))
    return bool(found == wanted) and isinstance(found, bool) == isinstance(wanted, bool)


def _ask(app: Application, addon: Guest, question: Mapping[str, Any], folder: Path) -> str:
    """Ask one question. Return what is wrong with the answer, or nothing."""
    for name, value in question.get("settings", {}).items():
        addon.context.settings.set(name, value)
    state: dict[str, Any] = {}
    refs = _hand_over(app, addon, question.get("files", []), folder, state) if question.get("files") else []
    file = ""
    try:
        data = {
            "name": question.get("run") or question.get("task"),
            "data": question.get("data"),
            "files": refs,
        }
        answer: Any
        if "tool" in question:
            if question["tool"] not in {tool.name for tool in addon.package.manifest.tools}:
                raise Problem("The description names no tool like this.")
            answer = addon.answer(question["tool"], question.get("data") or {}).text
        elif "link" in question:
            answer = [one.url for one in addon.find_links(question["link"])]
        elif "run" in question:
            answer = cast(dict[str, Any], addon.run(Call(data, state=state)))["result"]
        else:
            started = cast(dict[str, Any], addon.start_task(Call(data, state=state)))["job"]["id"]
            job = _finished(app, next(job for job in app.jobs.all() if job.id == started))
            if job.state != SUCCEEDED:
                raise Problem(job.error)
            answer, file = job.result["answer"], job.file
    except Problem as exc:
        wanted = question.get("problem")
        return "" if isinstance(wanted, str) and wanted in str(exc) else str(exc)
    if "problem" in question:
        return f"It should have failed, but answered {_short(answer)}"
    if "answer" in question and not _contains(answer, question["answer"]):
        return f"It answered {_short(answer)}"
    return f"It made the file “{file}”" if "file" in question and file != question["file"] else ""


def _short(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)[:300]


def _questions(path: Path) -> list[dict[str, Any]]:
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise Problem(f"{path.name} cannot be read: {exc}") from exc
    if not isinstance(found, list) or not all(isinstance(item, dict) for item in found):
        raise Problem(f"{path.name} has to be a list of questions.")
    for number, item in enumerate(found, 1):
        if unknown := set(item) - FIELDS:
            raise Problem(f"Question {number} has the unknown field “{min(unknown)}”.")
        if len(set(item) & KINDS) != 1:
            raise Problem(f"Question {number} needs either “run”, “task”, “tool” or “link”.")
    return found


def test(package: Path, folder: Path, keep: Path | None = None) -> int:
    """Install the addon and ask its program everything in ``.tests/questions.json``. Return how many answers were wrong."""
    path = folder / QUESTIONS
    questions = _questions(path) if path.is_file() else []
    wrong = 0
    with private_veil(keep) as app:
        addon = install(app, package)
        print(f"{addon.name} can be installed and started.")
        for question in questions:
            app.own.guests.places.forget(addon.id)  # Each question begins with nothing.
            trouble = _ask(app, addon, question, path.parent)
            wrong += bool(trouble)
            name = next(str(question[kind]) for kind in sorted(KINDS) if kind in question)
            print(
                f"  {'WRONG' if trouble else 'right'}  {name} {_short(question.get('data'))[:60]}{f': {trouble}' if trouble else ''}"
            )
    if not questions:
        print(f"There are no questions in {QUESTIONS.as_posix()} yet, so its program was not asked anything.")
    return wrong


# --- Trying ---


def show(pack: Any, folder: Path, keep: Path | None, port: int, *, browser: bool) -> None:
    """Run a private Veil with the addon until Ctrl+C. Enter loads the addon again."""
    with private_veil(keep) as app, tempfile.TemporaryDirectory() as place:
        package = Path(place) / "trial.veiladdon"
        pack(folder, package)
        addon = install(app, package)
        server = app.listen(port, "127.0.0.1")
        app.start()
        address = f"http://127.0.0.1:{server.port}/#/{addon.id}"
        print(f"{addon.name} runs in a Veil of its own: {address}\nPress Enter to load it again after a change, and Ctrl+C to stop.")  # fmt: skip
        if not app.owner.is_set:
            app.setup_code.ensure()
        if browser:
            webbrowser.open(address)
        threading.Thread(target=server.run, daemon=True).start()
        try:
            while True:
                input()
                try:
                    pack(folder, package)
                    install(app, package)
                    print("Loaded again.", flush=True)
                except (Problem, OSError) as exc:
                    print(exc, flush=True)
        except (KeyboardInterrupt, EOFError):
            server.stop()
