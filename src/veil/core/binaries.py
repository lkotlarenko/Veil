# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finds the programs, libraries and data that addons need, and fetches missing ones if the owner wants that.

A download only counts if its SHA-256 is the one in ``binary_catalog.py``, or for yt-dlp the one in a
signed manifest, see ``signed_programs.py``. Nothing is unpacked, loaded or started before that.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import sys
import threading
import time
import zlib
from collections.abc import Callable, Mapping, Sequence
from functools import cached_property
from pathlib import Path
from typing import IO, TYPE_CHECKING, Any
from urllib.parse import urlsplit

from veil.core.binary_catalog import PACKAGES
from veil.core.errors import Problem
from veil.core.i18n import t, together
from veil.core.job import DISK_RESERVE, UNFINISHED, Job, JobHandler
from veil.core.jobs import JobEngine
from veil.core.packaged import part_command
from veil.core.packages import ANY, Package, Source
from veil.core.process import ProcessError, find_binary, run
from veil.core.signed_programs import SignedProgram
from veil.core.this_computer import numbers_in, system_version, this_computer, this_process
from veil.core.turns import Turns
from veil.security.files import private_folder, write_private
from veil.security.outbound import OutboundClient
from veil.security.paths import new_file_flags
from veil.security.trusted_keys import TRUSTED_KEYS, TrustedKey
from veil.security.updates import only

if TYPE_CHECKING:
    from veil.core.language.graphics import Help

OWNER = "veil"  # The jobs belong to Veil itself, not to an addon.
KIND = "programs"
MAX_UNPACKED = 512 * 1024**2  # For one file.
UNPACKED_FACTOR = 5  # How much larger the programs are than their download, generously.
MAX_FETCHED = 128 * 1024**3  # For one task, which can be everything in the catalogue.
TIMEOUT = 24 * 3600.0  # A large model takes hours on a slow line.
CHECK_TIMEOUT = 60.0  # Virus scanners look at a new program first.
_MANIFEST = "veil.json"
_CORE = Path(__file__).resolve().parent
_LIBRARY_ENDINGS = {"windows": ".dll", "macos": ".dylib"}


def _anywhere(url: str) -> bool:
    return True


def _digest(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


class Binaries:
    """All programs of this Veil. Its own copies are in the private folder ``folder``."""

    def __init__(
        self,
        folder: Path,
        outbound: OutboundClient,
        jobs: JobEngine,
        packages: Sequence[Package] = PACKAGES,
        computer: str = "",
        keys: Mapping[str, TrustedKey] = TRUSTED_KEYS,
        system: tuple[int, ...] | None = None,
    ) -> None:
        self._folder = folder
        self._outbound = outbound
        self._jobs = jobs
        self._packages = {package.id: package for package in packages}
        self._signed = {
            package.id: SignedProgram(folder, outbound, package, keys)
            for package in packages
            if package.signed_updates
        }
        self._computer = computer or this_computer()
        self._process = computer or this_process()
        self._known_system = system
        # Whoever knows the graphics card of this computer tells what else to fetch with something, and lends it to work in the background.
        self.goes_with: Callable[[Sequence[str]], Sequence[str]] = lambda wanted: ()
        self.card_for: Callable[[int], Help | None] = lambda memory: None
        self._lock = threading.RLock()
        self._versions: dict[tuple[str, int, int], str | None] = {}
        self.looking = Turns()  # Only one picture is described at a time, whoever asked for it.
        self._intact: set[tuple[str, int, str]] = set()  # Large files that were right the last time.
        self._asked: dict[str, list[str]] = {}  # What each unfinished job fetches.
        jobs.register(
            OWNER,
            {KIND: JobHandler(run=self._install_all, keep=3600.0, timeout=TIMEOUT, max_bytes=MAX_FETCHED)},
        )

    @cached_property
    def _system(self) -> tuple[int, ...]:
        """Only asked for when somebody looks at the programs. On a Mac, Python loads a reader for XML to find out."""
        return system_version() if self._known_system is None else self._known_system

    # --- Finding ---

    def package_of(self, program: str) -> Package | None:
        return next((item for item in self._packages.values() if program in item.programs), None)

    def packages_of(self, programs: Sequence[str]) -> list[str]:
        """Return the ids of the packages with these programs, without the unknown ones."""
        found = [package.id for name in programs if (package := self.package_of(name))]
        return list(dict.fromkeys(found))

    def find(self, program: str) -> Path | None:
        """Return a program that can be used now: Veil's own copy, or one of the system."""
        package = self.package_of(program)
        if package is None:
            return find_binary(program)
        return self._own(package, program) or self._of_system(package).get(program)

    def places(self, package_id: str) -> list[Path]:
        """Return where the unpacked downloads of a package are, without looking at them."""
        package = self._present(package_id)
        return [self._folder / package.id / source.name for source in self._sources(package)]

    def files(self, package_id: str, *, again: bool = True) -> list[Path]:
        """Return the unpacked downloads of a package. They are compared with their checksums each time, or without
        ``again`` only once after each start of Veil, as long as nobody touched them."""
        package = self._present(package_id)
        paths = self.places(package_id)
        for path, source in zip(paths, self._sources(package), strict=True):
            try:
                info = path.stat()
                key = str(path), info.st_mtime_ns, source.sha256
                intact = info.st_size == source.size
                if intact and (again or key not in self._intact):
                    intact = _digest(path) == source.sha256
                    self._intact.add(key) if intact else self._intact.discard(key)
            except OSError:
                intact = False
            if not intact:
                raise Problem(
                    t("{name} is missing or damaged. Set it up again in the settings.", name=package.name)
                )
        return paths

    def folder_of(self, package_id: str) -> Path | None:
        """Return the folder of a package whose archive was unpacked, if it is complete."""
        package, folder = self._packages[package_id], self._folder / package_id
        names = [name for source in self._sources(package) for name in source.members.values()]
        there = self._own_version(package) == package.version and all(
            (folder / name).is_file() for name in names
        )
        return folder if there else None

    def parts(self, package_id: str, task: str | None = "") -> list[Package]:
        """Return the optional parts of a package that are set up now, such as its languages. ``None`` means for every task."""
        return [
            item for item in self._packages.values()
            if item.part_of == package_id and task in {None, item.task} and self._own_version(item)
        ]  # fmt: skip

    def memory_of(self, package_id: str) -> int:
        """How much memory the work with a part takes, if the catalogue says so."""
        return self._packages[package_id].memory

    def _is_whole(self, package: Package) -> bool:
        """An older Veil may have unpacked fewer programs of the same version."""
        sources = self._sources(package)
        if sources and not any(source.members for source in sources):
            # Downloads that stay as they are, such as those of yt-dlp, keep their own names. Another version
            # may have other names, so only the one that is set up says which files belong to it.
            return not self._own_version(package) or all(path.is_file() for path in self.places(package.id))
        # A file that runs on every system has no ending on Windows either.
        return all(
            self._own(package, program) or (self._folder / package.id / program).is_file()
            for program in package.programs
        )

    def _present(self, package_id: str) -> Package:
        """Describe the version that is set up, which can be newer than the one in the catalogue."""
        signed = self._signed.get(package_id)
        return signed.of_folder(self._folder / package_id) if signed else self._packages[package_id]

    def _newest(self, package_id: str) -> Package:
        signed = self._signed.get(package_id)
        return signed.newest if signed else self._packages[package_id]

    def _sources(self, package: Package) -> tuple[Source, ...]:
        # A part is loaded by the program that it belongs to, and not by Veil.
        computer = self._process if package.library and not package.part_of else self._computer
        return package.sources.get(computer) or package.sources.get(ANY) or ()

    def _unavailable(self, package: Package) -> str:
        """Say why Veil cannot fetch a package on this computer. Empty if it can."""
        if package.part_of:
            return self._unavailable(self._packages[package.part_of])
        if not self._sources(package):
            if not package.from_system:
                return t("There is no copy of {name} for this kind of computer.", name=package.name)
            return t(
                "There is no ready-made copy of {name} for this kind of computer. Install it with the software manager of your system. Veil finds it then.",
                name=package.name,
            )
        kind = self._computer.split("-")[0]
        oldest = package.systems.get(self._computer) or package.systems.get(kind, ())
        if self._system >= oldest:
            return ""
        if kind == "macos":
            return t(
                "{name} needs macOS {join} or newer.", name=package.name, join=".".join(map(str, oldest))
            )
        return t("{name} is not compatible with the version of Linux on this computer.", name=package.name)

    def _own_version(self, package: Package) -> str:
        """Return the version of Veil's own copy, or an empty text."""
        return self._version_in(self._folder / package.id)

    @staticmethod
    def _version_in(folder: Path) -> str:
        try:
            manifest = json.loads((folder / _MANIFEST).read_text("utf-8"))
            return str(manifest["version"])
        except (OSError, ValueError, KeyError, TypeError):
            return ""

    def _own(self, package: Package, program: str) -> Path | None:
        if not self._own_version(package):
            return None
        path = self._folder / package.id / f"{program}{self._ending(package)}"
        return path if path.is_file() else None

    def _ending(self, package: Package) -> str:
        kind = self._computer.split("-")[0]
        if package.library:
            return _LIBRARY_ENDINGS.get(kind, ".so")
        return ".exe" if kind == "windows" else ""

    def _of_system(self, package: Package) -> dict[str, Path]:
        """Return the programs of the system if they are complete and good enough."""
        found = {}
        for program in package.programs if package.from_system else ():
            path = find_binary(program)
            if path is None:
                return {}
            found[program] = path
        return found if found and self._version(package, found[package.programs[0]]) is not None else {}

    def _version(self, package: Package, path: Path) -> str | None:
        """Ask a program for its version. None if it cannot be used. The answer is remembered."""
        try:
            info = path.stat()
        except OSError:
            return None
        key = (str(path), info.st_mtime_ns, info.st_size)
        with self._lock:
            if key not in self._versions:
                self._versions[key] = self._examine(package, path)
            return self._versions[key]

    @staticmethod
    def _ask(path: Path, options: Sequence[str]) -> str:
        try:
            result = run(path, options, timeout=CHECK_TIMEOUT)
        except (ProcessError, ValueError):
            return ""
        # Some programs say their version where others put their errors.
        return (result.output or result.errors).decode("utf-8", "replace") if result.code == 0 else ""

    def _examine(self, package: Package, path: Path) -> str | None:
        answer = self._ask(path, package.version_options)
        if not answer:
            return None
        match = re.search(package.version_pattern, answer)
        version = match.group(1) if match else "unknown"
        if match and numbers_in(version) < package.minimum:
            return None
        if package.needs and set(package.needs) - set(self._ask(path, package.probe).split()):
            return None
        return version

    # --- For the page ---

    def public(self, needed_by: dict[str, list[str]]) -> list[dict[str, Any]]:
        """Describe all programs. ``needed_by`` has the names of addons for each program."""
        busy = {package_id: job.id for job, package_ids in self._unfinished() for package_id in package_ids}
        described = []
        for package in self._packages.values():
            own = self._own_version(package)
            system = None if own else next(iter(self._of_system(package).values()), None)
            newest = self._newest(package.id)
            size = sum(source.size for source in self._sources(newest))
            unavailable = self._unavailable(newest)
            whole = self._packages.get(package.part_of, package)
            described.append({
                "id": package.id, "name": package.name, "purpose": package.purpose, "licence": package.licence,
                "homepage": package.homepage, "state": "own" if own else "system" if system else "missing",
                "version": own or (self._version(package, system) if system else "") or "",
                "newest": newest.version, "size": size, "offered": not unavailable,
                "unavailable": unavailable, "from": self._places(newest), "from_system": package.from_system, "part_of": package.part_of,
                "parts_name": package.parts_name, "one_part": package.one_part, "suits": list(package.suits),
                "outdated": bool(own) and (numbers_in(own) < numbers_in(newest.version) or not self._is_whole(package)),
                "task": package.task, "unrestricted": package.unrestricted, "job": busy.get(package.id, ""),
                "can_look": package.id in self._signed, "previous": self._previous(package.id),
                "needed_by": sorted({name for program in whole.programs for name in needed_by.get(program, ())}),
            })  # fmt: skip
        return described

    def _places(self, package: Package) -> list[str]:
        """Return the names of the websites that a package comes from."""
        return sorted({urlsplit(source.url).hostname or "" for source in self._sources(package)})

    # --- Fetching ---

    def _unfinished(self) -> list[tuple[Job, list[str]]]:
        """Return the jobs that fetch something or wait, with the ids of their packages."""
        with self._lock:
            jobs = {job.id: job for job in self._jobs.all() if job.addon == OWNER and job.state in UNFINISHED}
            self._asked = {job_id: asked for job_id, asked in self._asked.items() if job_id in jobs}
            return [(jobs[job_id], asked) for job_id, asked in self._asked.items()]

    def install(self, package_ids: object) -> Job:
        """Fetch programs in the background. Only the owner starts this, with a click.

        A part brings the package that it belongs to, if that is still missing.
        """
        if not isinstance(package_ids, list) or not package_ids or len(package_ids) > len(self._packages):
            raise Problem("Unknown program.")
        wanted = list(dict.fromkeys(item for item in package_ids if isinstance(item, str)))
        if len(wanted) != len(package_ids) or not all(item in self._packages for item in wanted):
            raise Problem("Unknown program.")
        for whole in {self._packages[item].part_of: None for item in wanted}:
            if whole and whole not in wanted and not self._is_whole(self._packages[whole]):
                wanted.insert(0, whole)
        for item in wanted:
            if reason := self._unavailable(self._newest(item)):
                raise Problem(reason)
        for item in self.goes_with(tuple(wanted)):
            package = self._packages.get(item)
            if package and item not in wanted and not self._is_whole(package) and not self._unavailable(self._newest(item)):  # fmt: skip
                wanted.append(item)
        with self._lock:
            running = self._unfinished()
            busy = {item for _job, asked in running for item in asked}
            missing = [item for item in wanted if item not in busy]
            if not missing:  # A second click changes nothing.
                return next(job for job, asked in running if set(asked) & set(package_ids))
            names = [self._packages[item].name for item in missing]
            job = self._jobs.submit(
                OWNER,
                KIND,
                {"programs": missing},
                title=t("Setting up {title}", title=together(names)),
                total=len(missing),
            )
            self._asked[job.id] = missing
            return job

    def remove(self, package_id: str) -> None:
        """Delete Veil's own copy, together with its parts. Programs of the system are never touched."""
        package = self._packages.get(package_id)
        if package is None:
            raise Problem("Unknown program.")
        self._take_away(package)
        shutil.rmtree(self._before(package_id), ignore_errors=True)
        for part in self.parts(package_id, None):
            self._take_away(part)

    # --- Newer versions of yt-dlp, and the way back ---

    def look(self, package_id: str) -> None:
        """Look for a newer version than the one in the catalogue."""
        if package_id not in self._signed:
            raise Problem("Unknown program.")
        self._signed[package_id].look()

    def _before(self, package_id: str) -> Path:
        return self._folder / f"{package_id}.before"

    def _previous(self, package_id: str) -> str:
        """Return the version before the present one, if it can still be checked."""
        signed, folder = self._signed.get(package_id), self._before(package_id)
        if signed is None or not folder.is_dir():
            return ""
        version = signed.of_folder(folder).version
        return version if version == self._version_in(folder) else ""

    def go_back(self, package_id: str) -> None:
        """Use the version before the present one again."""
        if not self._previous(package_id):
            raise Problem("There is no older version to go back to.")
        with self._lock:
            self._take_away(self._packages[package_id])
            _rename(self._before(package_id), self._folder / package_id)

    def clean_up(self) -> None:
        """Remove what an interrupted set-up left behind."""
        if self._folder.is_dir():
            for path in self._folder.glob(".veil-*"):
                shutil.rmtree(path, ignore_errors=True)

    def _install_all(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        packages = [self._newest(package_id) for package_id in params["programs"]]
        job.result = {"programs": params["programs"]}
        private_folder(self._folder)
        self.clean_up()
        # What is not unpacked may still have to be copied to another disk.
        room = sum(
            source.size * (UNPACKED_FACTOR + 1 if source.members else 2)
            for package in packages
            for source in self._sources(package)
        )
        if shutil.disk_usage(self._folder).free < DISK_RESERVE + room:
            raise Problem("There is not enough free disk space.")
        for number, package in enumerate(packages):
            job.progress(done=number, current=package.name)
            self._install(job, package)
        job.progress(done=len(packages))
        return {"programs": params["programs"]}

    def _install(self, job: Job, package: Package) -> None:
        from veil.core.fetch import fetch_exactly

        new = private_folder(self._folder / f".veil-{secrets.token_hex(8)}")
        sources = self._sources(package)
        received, size = 0, sum(source.size for source in sources)
        try:
            for source in sources:
                archive = job.folder / source.name
                # Where a file of the catalogue really is may change. What it contains may not.
                allow = only(source.url) if package != self._packages[package.id] else _anywhere
                for count in fetch_exactly(job, self._outbound, source.url, archive, name=package.name,
                                           size=source.size, sha256=source.sha256, allow=allow):  # fmt: skip
                    received += count
                    job.progress(part=received / size * 0.95)
                if source.members:
                    self._unpack(job, package, source, archive, new)
                    archive.unlink()
                else:
                    shutil.move(archive, new / source.name)
            if package.version_options or package.tried_by:
                self._try_out(job, package, new)
            job.check()
            write_private(new / _MANIFEST, json.dumps({"version": package.version}).encode())
            if signed := self._signed.get(package.id):
                signed.write_proof(package, new)
            self._take_away(package, keep=package.id in self._signed)
            _rename(new, self._folder / package.id)
        finally:
            shutil.rmtree(new, ignore_errors=True)

    @staticmethod
    def _unpack(job: Job, package: Package, source: Source, archive: Path, folder: Path) -> None:
        """Copy only the expected files. Paths inside the archive are never used as paths."""
        import lzma
        import tarfile
        import zipfile

        missing = dict(source.members)
        try:
            if archive.name.endswith((".zip", ".whl")):
                with zipfile.ZipFile(archive) as zipped:
                    for member, name in source.members.items():
                        with zipped.open(member) as content:
                            _write(job, content, folder / name)
                        del missing[member]
            else:
                with tarfile.open(archive, "r|*") as tar:
                    for item in tar:
                        if item.isreg() and item.name in missing and (packed := tar.extractfile(item)):
                            _write(job, packed, folder / missing.pop(item.name))
                        if not missing:
                            break
        except (
            KeyError,
            zipfile.BadZipFile,
            tarfile.TarError,
            lzma.LZMAError,
            zlib.error,
            EOFError,
            RuntimeError,
        ) as exc:
            raise Problem(
                t("The download of {name} is damaged. Please try again.", name=package.name)
            ) from exc
        if missing:
            raise Problem(t("The download of {name} is not complete. Please try again.", name=package.name))

    def _try_out(self, job: Job, package: Package, folder: Path) -> None:
        """Start the new programs or load the new library once, before they replace anything."""
        for program in package.programs:
            path = folder / f"{program}{self._ending(package)}"
            answer = self._first_words(package, path)
            if not answer:
                job.pause(1.0)  # A virus scanner may still hold the new file.
                answer = self._first_words(package, path)
            if not answer:
                raise Problem(t("{name} does not work on this computer.", name=package.name))
            if "--enable-nonfree" in answer:
                raise Problem(
                    t(
                        "This copy of {name} must not be passed on, so Veil does not use it.",
                        name=package.name,
                    )
                )

    def _first_words(self, package: Package, path: Path) -> str:
        """Return what a program, or the helper that loaded a library, says about its version."""
        if not package.tried_by:
            return self._ask(path, package.version_options)
        # -I and -S: no variables, no user packages and no installed ones.
        helper, *options = part_command(_CORE / package.tried_by, ["-I", "-S"])
        answer = self._ask(Path(helper), [*options, "--try", str(path)])
        return answer if re.search(package.version_pattern, answer) else ""

    def _take_away(self, package: Package, *, keep: bool = False) -> None:
        folder = self._folder / package.id
        if not folder.exists():
            return
        old = self._folder / f".veil-{secrets.token_hex(8)}"
        try:
            _rename(folder, old)
        except OSError as exc:
            raise Problem(
                t("{name} is being used. Try again when no task is running.", name=package.name)
            ) from exc
        if keep:
            shutil.rmtree(self._before(package.id), ignore_errors=True)
            _rename(old, self._before(package.id))
        shutil.rmtree(old, ignore_errors=True)


def _write(job: Job, content: IO[bytes], path: Path) -> None:
    from veil.core.fetch import CHUNK

    written = 0
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)  # The names come from the catalogue.
    with os.fdopen(os.open(path, new_file_flags(), 0o700), "wb") as file:
        while chunk := content.read(CHUNK):
            job.check()
            written += len(chunk)
            if written > MAX_UNPACKED:
                raise Problem("The download is larger than expected.")
            file.write(chunk)


def _rename(old: Path, new: Path) -> None:
    """Rename a folder. On Windows, a virus scanner may hold a new file for a moment."""
    for pause in (0.1, 0.3, 1.0, 2.0) if sys.platform == "win32" else ():
        try:
            old.rename(new)
            return
        except PermissionError:
            time.sleep(pause)
    old.rename(new)
