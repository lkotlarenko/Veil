# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Files that the user hands to an addon: from another addon or uploaded.

An addon only sees references such as ``gallery:12``. Whoever offers a file finds
and checks it again each time it is opened, so a reference is never a path.
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, BinaryIO, Protocol

from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.job import DISK_RESERVE
from veil.core.media_types import FILE_KINDS, KINDS, kind_of
from veil.core.zipping import safe_name
from veil.security.files import private_folder
from veil.security.paths import new_file_flags, resolve_inside

UPLOADS = "upload"
RESULTS = "job"  # The finished file of a task, until it is deleted.
SHARED = "shared"  # What somebody else shares, see ``sharing.py``.
MAX_FILES = 100
MAX_PAGE = 60
MAX_UPLOAD = 4 * 1024**3
MAX_UPLOADS = 200
MAX_ALL_UPLOADS = 8 * 1024**3
MAX_BESIDE = 8 * 1024**2  # Subtitles of many hours.
KEEP_UPLOADS = 24 * 3600.0
_UPLOAD_ID = re.compile(r"[0-9a-f]{32}")
_BESIDE = re.compile(r"(?:\.[a-z]{2,3}(?:-[A-Z][A-Za-z]{1,3})?)?\.(?:srt|vtt)")  # Such as ".pt-BR.srt".

_ENDING = re.compile(r"\.[a-z0-9]{2,5}")


@dataclass(frozen=True)
class InputFile:
    ref: str
    name: str
    kind: str
    size: int
    path: Path  # Never leaves Veil.
    root: Path | None = None  # Neither does this, see OfferedFile.

    def public(self) -> dict[str, Any]:
        return {"ref": self.ref, "name": self.name, "kind": self.kind, "size": self.size, "thumb": ""}


@dataclass(frozen=True)
class OfferedFile:
    """A checked file of an addon. ``name`` is for people: on the disk it may be called differently.

    With ``root``, files with the same name next to it belong to it, such as subtitles. They have to be inside
    of this folder.
    """

    path: Path
    name: str
    root: Path | None = None


@dataclass(frozen=True)
class FilePage:
    """A part of what an addon offers. An item has an id, name, kind, size and thumb."""

    items: list[dict[str, Any]]
    total: int


MOVING, STILL = (
    "moving",
    "still",
)  # Kinds for whole folders: only pictures that move, or only those that do not.


@dataclass(frozen=True)
class OfferedFolder:
    """One folder of an addon that offers files, and what is around it. All ids mean something only to this addon."""

    id: str
    name: str
    change: bool  # Whether this person may change something in it.
    trail: Sequence[tuple[str, str]] = ()  # The ids and names of the folders around it, from the outside.
    folders: Sequence[tuple[str, str, int]] = ()  # Those directly inside, with the number of files in each.


@dataclass(frozen=True)
class Seen:
    """What a file was when work on it began. If any of it is different later, somebody else changed the file."""

    path: Path
    size: int
    modified: int  # In nanoseconds.

    @classmethod
    def of(cls, path: Path) -> Seen:
        info = path.stat()
        return cls(path, info.st_size, info.st_mtime_ns)


class FileSource(Protocol):
    """The part of an addon that offers files."""

    def find_files(self, search: str, kinds: Sequence[str], start: int, limit: int) -> FilePage: ...

    def locate_file(self, item_id: str) -> OfferedFile | None: ...

    def add_beside(self, item_id: str, ending: str, data: bytes) -> str: ...

    def offered_folders(self) -> Sequence[OfferedFolder]: ...

    def offered_folder(self, folder_id: str) -> OfferedFolder | None: ...

    def files_below(self, folder_id: str, kinds: Sequence[str], deep: bool, limit: int) -> FilePage: ...

    def swap_file(self, item_id: str, made: Path, ending: str, seen: Seen) -> str: ...


class FileKeeper(Protocol):
    """The part of an addon that takes files from other addons."""

    def keep_file(self, name: str, path: Path) -> str: ...

    def keep_to_share(self, name: str, path: Path) -> str: ...


class Upload:
    """A file that is arriving. It only counts once it is complete."""

    def __init__(self, folder: Path, name: str, length: int) -> None:
        self._folder = folder
        self._final = folder / name
        self._temporary = folder / ".part"
        self._length = length
        self._size = 0
        self._file: BinaryIO = os.fdopen(os.open(self._temporary, new_file_flags(), 0o600), "wb")

    def write(self, data: bytes) -> None:
        self._size += len(data)
        if self._size > self._length:
            raise Problem("The file is larger than announced.", status=413)
        self._file.write(data)

    def finish(self) -> InputFile:
        self._file.close()
        if self._size != self._length:
            raise Problem("The file did not arrive completely. Please try again.")
        self._temporary.replace(self._final)
        kind = kind_of(self._final.name) or ""
        return InputFile(f"{UPLOADS}:{self._folder.name}", self._final.name, kind, self._size, self._final)

    def discard(self) -> None:
        self._file.close()
        shutil.rmtree(self._folder, ignore_errors=True)


def _called(source_id: str, folder: OfferedFolder) -> OfferedFolder:
    return replace(
        folder, id=f"{source_id}:{folder.id}", trail=[(f"{source_id}:{one}", name) for one, name in folder.trail],
        folders=[(f"{source_id}:{one}", name, count) for one, name, count in folder.folders],
    )  # fmt: skip


class InputFiles:
    """Everything the user can hand to an addon."""

    def __init__(self, folder: Path, *, clock: Callable[[], float] = time.time) -> None:
        self._folder = private_folder(folder).resolve()
        self._clock = clock
        self._lock = threading.Lock()
        self._sources: dict[str, tuple[str, FileSource, Sequence[str]]] = {}
        self._keepers: dict[str, tuple[str, FileKeeper, Sequence[str]]] = {}
        self.find_result: Callable[[str], OfferedFile | None] = lambda job_id: None
        self.find_shared: Callable[[str], OfferedFile | None] = lambda name: None
        self._arriving: dict[str, int] = {}
        self.clean_up()

    @property
    def folder(self) -> Path:
        """On the same disk as the jobs."""
        return self._folder

    def offer(self, source_id: str, name: str, source: FileSource, kinds: Sequence[str] = KINDS) -> None:
        self._sources[source_id] = name, source, kinds

    def sources(self) -> list[dict[str, Any]]:
        return [
            {"id": source_id, "name": name, "kinds": list(kinds)}
            for source_id, (name, _source, kinds) in self._sources.items()
        ]

    def name_of(self, ref: str) -> str:
        """The name of the addon that offers a file, for people."""
        offered = self._sources.get(ref.partition(":")[0])
        return offered[0] if offered else "Veil"

    def take(self, keeper_id: str, name: str, keeper: FileKeeper, kinds: Sequence[str] = ()) -> None:
        self._keepers[keeper_id] = name, keeper, kinds

    def arrange(self, addon_ids: Sequence[str]) -> None:
        """Keep only these addons, in this order."""
        self._sources = {name: self._sources[name] for name in addon_ids if name in self._sources}
        self._keepers = {name: self._keepers[name] for name in addon_ids if name in self._keepers}

    def keepers(self) -> list[dict[str, Any]]:
        """The addons to which a new file can be given. Some only take certain ``kinds``."""
        return [
            {"id": keeper_id, "name": name, **({"kinds": list(kinds)} if kinds else {})}
            for keeper_id, (name, _keeper, kinds) in self._keepers.items()
        ]

    def keep(self, keeper_id: str, name: str, path: Path) -> str:
        """Give a copy of a finished file to another addon and return the name it got there."""
        return self._keeper(keeper_id, name).keep_file(name, path)

    def keep_to_share(self, keeper_id: str, name: str, path: Path) -> str:
        """The same for a file that is meant for somebody else here. Return the id that ``core/sharing.py`` needs."""
        return self._keeper(keeper_id, name).keep_to_share(name, path)

    def _keeper(self, keeper_id: str, name: str) -> FileKeeper:
        keeper = self._keepers.get(keeper_id)
        if keeper is None:
            raise Problem("Choose where the file should go.")
        if keeper[2] and kind_of(name) not in keeper[2]:
            raise Problem(t("{name} does not take files of this kind.", name=keeper[0]))
        return keeper[1]

    def find(
        self, source_id: str, search: str, kinds: Sequence[str], start: int, limit: int
    ) -> dict[str, Any]:
        offered = self._sources.get(source_id)
        if offered is None:
            raise Problem("Not found.", status=404)
        wanted = [kind for kind in kinds if kind in FILE_KINDS] or list(FILE_KINDS)
        page = offered[1].find_files(search, wanted, max(0, start), max(1, min(limit, MAX_PAGE)))
        items = [
            {
                "ref": f"{source_id}:{item['id']}", "name": item["name"], "kind": item["kind"],
                "size": item["size"], "thumb": item["thumb"],
            }
            for item in page.items
        ]  # fmt: skip
        return {"items": items, "total": page.total}

    def open(self, ref: str) -> InputFile:
        """Find and check a file. Do this again right before using it."""
        source_id, _, item_id = ref.partition(":")
        found: OfferedFile | None = None
        if source_id == UPLOADS:
            path = self._uploaded(item_id)
            found = OfferedFile(path, path.name) if path else None
        elif source_id == RESULTS:
            found = self.find_result(item_id)
        elif source_id == SHARED:
            found = self.find_shared(item_id)
        elif offered := self._sources.get(source_id):
            found = offered[1].locate_file(item_id)
        if found is None:
            raise Problem("One of the files is no longer available. Please choose it again.")
        size = found.path.stat().st_size
        return InputFile(ref, found.name, kind_of(found.name) or "", size, found.path, found.root)

    def add_beside(self, ref: str, ending: str, data: bytes) -> str:
        """Put subtitles next to a file, where its owner allows that. Return the name of the new file."""
        source_id, _, item_id = ref.partition(":")
        offered = self._sources.get(source_id)
        if offered is None or not _BESIDE.fullmatch(ending) or not 0 < len(data) <= MAX_BESIDE:
            raise Problem("Nothing can be saved next to this file.")
        return offered[1].add_beside(item_id, ending, data)

    # --- Whole folders ---

    def folders(self) -> list[OfferedFolder]:
        """The outermost folders of all addons that offer some, with ids such as ``gallery:3``."""
        return [
            _called(source_id, folder)
            for source_id, (_name, source, _kinds) in self._sources.items()
            for folder in source.offered_folders()
        ]

    def owner_of(self, ref: str) -> str:
        """What the addon is called to which a folder belongs."""
        self._around(ref)
        return self._sources[ref.partition(":")[0]][0]

    def look_into(self, ref: str) -> OfferedFolder:
        source_id, source, folder_id = self._around(ref)
        found = source.offered_folder(folder_id)
        if found is None:
            raise Problem("This folder is not available any more. Please choose it again.")
        return _called(source_id, found)

    def below(self, ref: str, kinds: Sequence[str], *, deep: bool, limit: int) -> FilePage:
        """The files in a folder, with ``ref`` and ``inside``: where each one is below it."""
        source_id, source, folder_id = self._around(ref)
        page = source.files_below(folder_id, kinds, deep, limit)
        items = [
            {"ref": f"{source_id}:{item['id']}", **{name: item[name] for name in ("name", "kind", "size", "thumb", "inside")}}
            for item in page.items
        ]  # fmt: skip
        return FilePage(items, page.total)

    def _around(self, ref: str) -> tuple[str, FileSource, str]:
        source_id, _, folder_id = ref.partition(":")
        offered = self._sources.get(source_id)
        if offered is None:
            raise Problem("Choose a folder first.")
        return source_id, offered[1], folder_id

    def swap(self, ref: str, made: Path, ending: str, seen: Seen) -> str:
        """Put a finished file in the place of an original, and return its name. Its owner keeps the original in its
        recycle bin, and refuses if anything about it is different from ``seen``. ``made`` itself stays."""
        source_id, _, item_id = ref.partition(":")
        offered = self._sources.get(source_id)
        if offered is None or not _ENDING.fullmatch(ending):
            raise Problem("This file cannot be replaced.")
        return offered[1].swap_file(item_id, made, ending, seen)

    def open_all(self, refs: object, kinds: Sequence[str]) -> list[InputFile]:
        """Check what a page sent: a list of references to files of the right kinds."""
        if not isinstance(refs, list) or not refs or any(not isinstance(ref, str) for ref in refs):
            raise Problem("Choose at least one file.")
        if len(refs) > MAX_FILES:
            raise Problem(t("Choose up to {most} files at once.", most=MAX_FILES))
        files = [self.open(ref[:200]) for ref in dict.fromkeys(refs)]
        for file in files:
            if file.kind not in kinds:
                raise Problem(t("“{name}” cannot be used here.", name=file.name))
        return files

    # --- Uploads ---

    def _uploaded(self, upload_id: str) -> Path | None:
        if not _UPLOAD_ID.fullmatch(upload_id) or upload_id in self._arriving:
            return None
        try:
            (name,) = (entry.name for entry in os.scandir(self._folder / upload_id))
        except (OSError, ValueError):
            return None
        return resolve_inside(self._folder / upload_id, name)

    def upload(self, name: str, length: int) -> Upload:
        """Make room for a file from another device."""
        name = safe_name(name.strip(), "file").lstrip(".") or "file"
        if kind_of(name) is None:
            raise Problem(t("Veil does not know this kind of file: “{name}”.", name=name), status=415)
        if not 0 < length <= MAX_UPLOAD:
            raise Problem("The file is empty or larger than 4 GB.", status=413)
        with self._lock:
            self.clean_up()
            sizes = [
                sum(entry.stat().st_size for entry in os.scandir(folder)) for folder in self._folder.iterdir()
            ]
            coming = sum(self._arriving.values())
            if len(sizes) >= MAX_UPLOADS or sum(sizes) + coming + length > MAX_ALL_UPLOADS:
                raise Problem("There are too many uploaded files. Remove some or wait a day.", status=507)
            if shutil.disk_usage(self._folder).free - coming - length < DISK_RESERVE:
                raise Problem("There is not enough free disk space.", status=507)
            upload_id = secrets.token_hex(16)
            folder = self._folder / upload_id
            folder.mkdir(mode=0o700)
            self._arriving[upload_id] = length
        return Upload(folder, name, length)

    def arrived(self, upload: Upload) -> None:
        """Call this when an upload has ended, well or not."""
        with self._lock:
            self._arriving.pop(upload._folder.name, None)

    def remove(self, ref: str) -> None:
        upload_id = ref.removeprefix(f"{UPLOADS}:")
        with self._lock:
            if _UPLOAD_ID.fullmatch(upload_id) and upload_id not in self._arriving:
                shutil.rmtree(self._folder / upload_id, ignore_errors=True)

    def clean_up(self) -> None:
        """Remove what is old, and what never arrived completely."""
        for folder in self._folder.iterdir():
            if folder.name in self._arriving:
                continue
            old = self._clock() - folder.lstat().st_mtime > KEEP_UPLOADS
            if old or (folder / ".part").exists():
                shutil.rmtree(folder, ignore_errors=True)
