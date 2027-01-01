# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The larger services for addons by other people: database, library, cloud, FFmpeg, and what is shown outside of the page.

``services.py`` checks the right to a function before it is called, and everything here trusts nothing that is given.
"""

from __future__ import annotations

import re
import secrets
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any

from veil.core.amounts import is_number
from veil.core.capabilities import Manifest
from veil.core.community.shelf import MAX_FILE, Databases, Library, Writing
from veil.core.community.told import TellTables
from veil.core.contract import AddonContext
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.glances import MAX_TEXT, MAX_VALUE, Glance, shorten
from veil.core.i18n import N, t
from veil.core.job import Job
from veil.core.manifest import GUEST_KINDS
from veil.core.media.checked import HARDWARE, check_inputs, check_options, check_time
from veil.core.media.ffmpeg import Cut, FFmpeg
from veil.core.zipping import safe_name
from veil.security.outbound import OutboundError

if TYPE_CHECKING:
    from veil.core.community.folders import GuestFolders
    from veil.core.community.rights import Refused
    from veil.core.community.services import Data
    from veil.core.services.folder import ScopedFolder

MAX_BADGE = 4
MAX_PIECE = 8 * 1024**2
MAX_LISTED = 1000
SMALL = 32 * 1024**2  # What a page may move without a task.
CHUNK = 1024 * 1024
ONLY_TASKS = N("This only works in a task of the backend.")
_PATH = re.compile(r"[A-Za-z0-9._~/-]{0,200}")

Function = Callable[[Mapping[str, Any], Collection[str], Job | None], Any]


class Shown:
    """What addons by other people show outside of their pages. It is kept, so that no addon has to run for it."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def get(self, addon: str, name: str) -> Glance | None:
        rows = self._database.read("SELECT * FROM community_shown WHERE addon = ? AND name = ?", addon, name)
        return Glance(rows[0]["value"], rows[0]["text"], rows[0]["path"], rows[0]["part"]) if rows else None

    def put(self, addon: str, name: str, glance: Glance | None) -> None:
        if glance is None:
            self._database.write("DELETE FROM community_shown WHERE addon = ? AND name = ?", addon, name)
            return
        self._database.write(
            "INSERT OR REPLACE INTO community_shown VALUES (?, ?, ?, ?, ?, ?)",
            addon, name, glance.value, glance.text, glance.path, glance.part,
        )  # fmt: skip

    def forget(self, addon: str) -> None:
        self._database.write("DELETE FROM community_shown WHERE addon = ?", addon)


@dataclass(frozen=True)
class Places:
    """Where addons by other people keep what is theirs."""

    data: Data
    databases: Databases
    library: Library
    shown: Shown
    told: TellTables
    refused: Refused

    def forget(self, addon: str) -> None:
        self.data.forget(addon)
        self.databases.forget(addon)
        self.library.forget(addon)
        self.shown.forget(addon)
        self.told.forget(addon)
        self.refused.forget(addon)
        self.data.forget_models(addon)


def whole(given: Mapping[str, Any], name: str, usual: int, least: int, most: int) -> int:
    value = given.get(name)
    if value is None:
        return usual
    if type(value) is not int or not least <= value <= most:
        raise Problem(t("“{name}” is a number from {least} to {most}.", name=name, least=least, most=most))
    return value


class Extras:
    def __init__(self, addon: str, manifest: Manifest, context: AddonContext, places: Places,
                 steps: Callable[[], list[str]], may_open: Callable[[str], bool], folders: GuestFolders) -> None:  # fmt: skip
        self._addon = addon
        self._manifest = manifest
        self._context = context
        self._places = places
        self._steps = steps
        self._may_open = may_open
        self._folders = folders
        self._ffmpeg = FFmpeg(context)
        self._works: list[str] | None = None
        self.functions: dict[str, tuple[str, Function]] = {
            "db.run": ("database", self._sql),
            "library.list": ("library", self._list), "library.about": ("library", self._about),
            "library.read": ("library", self._read), "library.create": ("library", self._create),
            "library.write": ("library", self._write), "library.finish": ("library", self._finish),
            "library.keep": ("library", self._keep), "library.rename": ("library", self._rename),
            "library.remove": ("library", self._remove), "library.fetch": ("library", self._fetch),
            "service.about": ("services", self._service), "service.list": ("services", self._remote_list),
            "service.read": ("services", self._remote_read), "service.remove": ("services", self._remote_remove),
            "service.send": ("services", self._send), "service.bring": ("services", self._bring),
            "ffmpeg.about": ("required_binaries", self._look), "ffmpeg.run": ("required_binaries", self._convert),
            "ffmpeg.hardware": ("required_binaries", self._hardware),
            "badge": ("badge", self._badge), "widget": ("", self._widget),
        }  # fmt: skip

    # --- Database and library ---

    def _sql(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> Any:
        return self._places.databases.run(
            self._addon, self._steps, len(self._manifest.migrations), given.get("statements")
        )

    def _list(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> Any:
        kinds = given.get("kinds") or []
        if not isinstance(kinds, list) or any(kind not in GUEST_KINDS for kind in kinds):
            raise Problem(t("The kinds of files are: {join}.", join=", ".join(GUEST_KINDS)))
        return self._places.library.find(
            self._addon, str(given.get("search") or "")[:200], kinds, whole(given, "start", 0, 0, 10**6), whole(given, "limit", 60, 1, 200)
        )  # fmt: skip

    def _about(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> Any:
        return self._places.library.about(self._addon, given.get("id"))

    def _read(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> Any:
        from veil.core.community.services import to_text

        about = self._places.library.about(self._addon, given.get("id"))
        start, length = whole(given, "start", 0, 0, 2**53), whole(given, "length", MAX_PIECE, 1, MAX_PIECE)
        with self._places.library.path(self._addon, about["id"]).open("rb") as file:
            file.seek(start)
            return {**about, "body": to_text(file.read(length))}

    def _create(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> Any:
        return {
            "id": self._places.library.create(self._addon, given.get("name"), task=job.id if job else "").id
        }

    def _write(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> None:
        from veil.core.community.services import to_bytes

        writing = self._places.library.writing(self._addon, given.get("id"))
        try:
            writing.write(to_bytes(given.get("body"), MAX_PIECE))
        except BaseException:
            writing.close()
            raise

    def _finish(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> Any:
        writing = self._places.library.writing(self._addon, given.get("id"))
        try:
            return writing.finish()
        finally:
            writing.close()

    def _keep(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> Any:
        """Copy a file that the user handed over."""
        ref = given.get("ref")
        if not isinstance(ref, str) or ref not in files:
            raise Problem("No one gave this file to the addon.", status=403)
        file = self._context.inputs.open(ref)
        if job is None and file.size > SMALL:
            raise Problem(ONLY_TASKS)
        return self._places.library.add(self._addon, given.get("name") or file.name, file.path, job)

    def add_to_library(self, path: Path, name: object, job: Job | None) -> Any:
        if not self._manifest.capabilities.library:
            raise Problem("This addon has no permission for “library”.", status=403)
        return self._places.library.add(self._addon, name, path, job)

    def _rename(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> Any:
        return self._places.library.rename(self._addon, given.get("id"), given.get("name"))

    def _remove(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> None:
        self._places.library.remove(self._addon, given.get("id"))

    def _fetch(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> Any:
        """Load a file from a server that the owner confirmed, straight to the disk."""
        url = given.get("url")
        if job is None:
            raise Problem(ONLY_TASKS)
        if not isinstance(url, str) or len(url) > 4000 or not self._manifest.capabilities.network or not self._may_open(url):  # fmt: skip
            raise Problem("This addon has no permission to talk with this server.", status=403)
        writing = self._places.library.create(self._addon, given.get("name"))
        try:
            with self._context.outbound.open(
                url, headers={"User-Agent": "Veil", "Accept-Encoding": "identity"}, allow=self._may_open, max_bytes=MAX_FILE,
                total_timeout=job.handler.timeout,
            ) as response:  # fmt: skip
                withdraw = job.on_stop(response.abort)
                try:
                    if response.status != 200:
                        raise Problem(
                            t("The server answered with {status}.", status=response.status), status=502
                        )
                    length = response.headers.get("content-length") or ""
                    self._pour(response.read, writing, job, int(length) if length.isdecimal() and len(length) < 16 else 0)  # fmt: skip
                finally:
                    withdraw()
            return writing.finish()
        except OutboundError as exc:
            job.check()
            raise Problem(str(exc), status=502) from exc
        finally:
            writing.close()

    @staticmethod
    def _pour(read: Callable[[int], bytes], writing: Writing, job: Job, total: int) -> None:
        while data := read(CHUNK):
            job.check()
            writing.write(data)
            if total:
                job.progress(part=min(1.0, writing.size / total))

    # --- At a service of the owner ---

    def _folder(self) -> ScopedFolder:
        name = next(setting.name for setting in self._manifest.settings if setting.kind == "service")
        chosen = str(self._context.settings.get(name) or "")
        if not chosen:
            raise Problem("Choose a service in the settings of this addon first.", status=409)
        return self._context.service_folder(chosen)

    def _service(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> Any:
        """The addon learns whether it can use a service, and the name that the owner gave it."""
        name = next(setting.name for setting in self._manifest.settings if setting.kind == "service")
        shown = self._context.service_name(str(self._context.settings.get(name) or ""))
        return {"ready": bool(shown), "name": shown}

    def _remote_list(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> Any:
        found: list[dict[str, Any]] = []
        for entry in self._folder().list():
            if len(found) >= MAX_LISTED:
                break
            found.append({"name": entry.name, "size": entry.size, "changed": entry.changed})
        return found

    def _remote_read(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> Any:
        from veil.core.community.services import to_text

        start, length = whole(given, "start", 0, 0, 2**53), whole(given, "length", MAX_PIECE, 1, MAX_PIECE)
        folder, name = self._folder(), str(given.get("name"))
        about = folder.stat(name)
        if about is None:
            raise Problem("This file is not at the service.", status=404)
        data = b""
        if start < about.size:
            with folder.download(name, start, min(about.size, start + length)) as download:
                while len(data) < length and (piece := download.read(CHUNK)):
                    data += piece
        return {"name": name, "size": about.size, "body": to_text(data[:length])}

    def _remote_remove(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> None:
        self._folder().delete(str(given.get("name")))

    def _send(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> Any:
        path, _ = self.source(given, files)
        size, name = path.stat().st_size, str(given.get("name"))
        if job is None and size > SMALL:
            raise Problem(ONLY_TASKS)
        done = 0

        def tell(count: int) -> None:
            nonlocal done
            done += count
            if job:
                job.check()
                job.progress(part=min(1.0, done / max(1, size)))

        with path.open("rb") as file:
            self._folder().upload(name, file, size, tell)
        return {"name": name, "size": size}

    def _bring(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> Any:
        """Copy a file from the service into the library."""
        if job is None:
            raise Problem(ONLY_TASKS)
        folder, name = self._folder(), str(given.get("name"))
        about = folder.stat(name)
        if about is None:
            raise Problem("This file is not at the service.", status=404)
        writing = self._places.library.create(self._addon, given.get("as") or name, about.size)
        try:
            with folder.download(name) as download:
                withdraw = job.on_stop(download.abort)
                try:
                    self._pour(download.read, writing, job, about.size)
                finally:
                    withdraw()
            return writing.finish()
        finally:
            writing.close()

    # --- FFmpeg ---

    def source(self, given: Mapping[str, Any], files: Collection[str]) -> tuple[Path, str]:
        """A file that this addon may read: one of its library, of a chosen folder, or one that the user handed over."""
        if given.get("file") is not None:
            if not self._manifest.capabilities.folders:
                raise Problem("This addon has no permission for “folders”.", status=403)
            path = self._folders.path(given["file"])
            return path, path.name
        if given.get("id") is not None:
            if not self._manifest.capabilities.library:
                raise Problem("This addon has no permission for “library”.", status=403)
            return self._places.library.path(self._addon, given["id"]), self._places.library.about(self._addon, given["id"])["name"]  # fmt: skip
        ref = given.get("ref")
        if not isinstance(ref, str) or ref not in files:
            raise Problem("No one gave this file to the addon.", status=403)
        file = self._context.inputs.open(ref)
        return file.path, file.name

    def _look(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> Any:
        path, name = self.source(given, files)
        info = self._ffmpeg.look_at(path, job)
        picture = info.picture
        return {
            "name": name, "duration": info.duration, "size": info.size, "tags": dict(info.tags),
            "video": picture and {"codec": picture.codec, "width": picture.width, "height": picture.height, "rate": picture.rate},
            "audio": {"codec": info.sound, "rate": info.sound_rate, "channels": info.channels} if info.sound else None,
        }  # fmt: skip

    def _hardware(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> list[str]:
        """The encoders of graphics cards that really work here. Each is tried with a small picture, once for a running addon."""
        if job is None:
            raise Problem(ONLY_TASKS)
        if self._works is None:
            there = self._ffmpeg.encoders()
            self._works = [
                name
                for name in HARDWARE
                if name in there
                and self._ffmpeg.try_out(["-c:v", name], job.folder / f"try-{secrets.token_hex(4)}.mp4")
            ]
        return self._works

    def _convert(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> Any:
        if job is None:
            raise Problem(ONLY_TASKS)
        name = str(given.get("name") or "")
        options = check_options(given.get("options") or [], name)
        keep = given.get("library") is True
        if keep and not self._manifest.capabilities.library:
            raise Problem("This addon has no permission for “library”.", status=403)
        if not keep and job.file:
            raise Problem("A task makes one file. Put the others into the library.")
        sources: list[Path | Cut] = []
        duration = 0.0
        for item in check_inputs(given.get("inputs")):
            path, _ = self.source(item, files)
            whole_length = self._ffmpeg.look_at(path, job).duration
            start = check_time(item.get("start"))
            length = check_time(item.get("length"), max(0.0, whole_length - start))
            cut = item.get("start") is not None or item.get("length") is not None
            sources.append(Cut(path, start, length) if cut else path)
            duration += length
        ending = PurePosixPath(name).suffix.lower()
        made = job.folder / f"made-{secrets.token_hex(8)}{ending}"
        try:
            self._ffmpeg.write(
                job, sources, made, [*options, "-threads", job.threads()], duration=duration,
                tell=lambda part: job.progress(part=part),
            )  # fmt: skip
            if keep:
                return self._places.library.add(self._addon, name, made, job)
            job.file = safe_name(name, f"result{ending}").lstrip(".")
            made.replace(job.folder / job.file)
            return {"name": job.file, "size": (job.folder / job.file).stat().st_size}
        finally:
            made.unlink(missing_ok=True)

    # --- Outside of the page ---

    def _badge(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> None:
        text = shorten(str(given.get("text") or ""), MAX_BADGE)
        self._places.shown.put(self._addon, "", Glance(text) if text else None)
        self._context.tell_badge(text)

    def _widget(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> None:
        name, state = given.get("name"), given.get("state")
        if name not in {widget.id for widget in self._manifest.widgets}:
            raise Problem("This widget is not in the description of the addon.")
        if state is None:
            self._places.shown.put(self._addon, str(name), None)
            return
        if not isinstance(state, dict):
            raise Problem("A widget has a value, and perhaps a text, a path and a part.")
        path, part = state.get("path") or "", state.get("part")
        if not isinstance(path, str) or not _PATH.fullmatch(path) or ".." in path:
            raise Problem("The path of a widget is the last part of an address in this addon.")
        if part is not None and (not is_number(part) or not 0 <= part <= 1):  # fmt: skip
            raise Problem("The part of a widget is a number from 0 to 1.")
        value = shorten(str(state.get("value") or ""), MAX_VALUE)
        glance = Glance(value, shorten(str(state.get("text") or ""), MAX_TEXT), path, part)
        self._places.shown.put(self._addon, str(name), glance)
