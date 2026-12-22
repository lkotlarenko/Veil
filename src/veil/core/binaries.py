# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finds the programs that addons need, and fetches missing ones if the owner wants that.

A download only counts if its SHA-256 is the one in ``binary_catalog.py``, or for yt-dlp the one in a
signed manifest, see ``signed_programs.py``. Nothing is unpacked or started before that.
"""

from __future__ import annotations

import hashlib
import json
import lzma
import os
import platform
import re
import secrets
import shutil
import sys
import tarfile
import threading
import time
import zipfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import IO, Any

from veil.core.binary_catalog import ANY, PACKAGES, Package, Source
from veil.core.errors import Problem
from veil.core.fetch import CHUNK, fetch_exactly
from veil.core.jobs import DISK_RESERVE, UNFINISHED, Job, JobEngine, JobHandler
from veil.core.process import ProcessError, find_binary, run
from veil.core.signed_programs import SignedProgram
from veil.security.files import private_folder, write_private
from veil.security.outbound import OutboundClient
from veil.security.paths import new_file_flags
from veil.security.trusted_keys import TRUSTED_KEYS, TrustedKey
from veil.security.updates import only

OWNER = "veil"  # The jobs belong to Veil itself, not to an addon.
KIND = "programs"
MAX_UNPACKED = 512 * 1024**2  # For one file.
UNPACKED_FACTOR = 5  # How much larger the programs are than their download, generously.
CHECK_TIMEOUT = 60.0  # Virus scanners look at a new program first.
_MANIFEST = "veil.json"
_SYSTEMS = {"linux": "linux", "darwin": "macos", "win32": "windows"}
_MACHINES = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}


def this_computer() -> str:
    """Return the kind of this computer as used in the catalogue."""
    system = _SYSTEMS.get(sys.platform, sys.platform)
    return f"{system}-{_MACHINES.get(platform.machine().lower(), 'other')}"


def _anywhere(url: str) -> bool:
    return True


def _numbers(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version)[:4])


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
        self._lock = threading.RLock()
        self._versions: dict[tuple[str, int, int], str | None] = {}
        jobs.register(OWNER, {KIND: JobHandler(run=self._install_all, keep=3600.0, max_bytes=4 * 1024**3)})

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

    def files(self, package_id: str) -> list[Path]:
        """Return the unpacked downloads of a package. They are compared with their checksums each time."""
        package = self._present(package_id)
        paths = [self._folder / package.id / source.name for source in self._sources(package)]
        for path, source in zip(paths, self._sources(package), strict=True):
            try:
                intact = path.stat().st_size == source.size and _digest(path) == source.sha256
            except OSError:
                intact = False
            if not intact:
                raise Problem(f"{package.name} is missing or damaged. Set it up again in the settings.")
        return paths

    def _present(self, package_id: str) -> Package:
        """Describe the version that is set up, which can be newer than the one in the catalogue."""
        signed = self._signed.get(package_id)
        return signed.of_folder(self._folder / package_id) if signed else self._packages[package_id]

    def _newest(self, package_id: str) -> Package:
        signed = self._signed.get(package_id)
        return signed.newest if signed else self._packages[package_id]

    def _sources(self, package: Package) -> tuple[Source, ...]:
        return package.sources.get(self._computer) or package.sources.get(ANY) or ()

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
        name = f"{program}.exe" if self._computer.startswith("windows") else program
        path = self._folder / package.id / name
        return path if path.is_file() else None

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
        return result.output.decode("utf-8", "replace") if result.code == 0 else ""

    def _examine(self, package: Package, path: Path) -> str | None:
        answer = self._ask(path, package.version_options)
        if not answer:
            return None
        match = re.search(package.version_pattern, answer)
        version = match.group(1) if match else "unknown"
        if match and _numbers(version) < package.minimum:
            return None
        if package.needs and set(package.needs) - set(self._ask(path, package.probe).split()):
            return None
        return version

    # --- For the page ---

    def public(self, needed_by: dict[str, list[str]]) -> list[dict[str, Any]]:
        """Describe all programs. ``needed_by`` has the names of addons for each program."""
        busy = {
            package_id: job.id
            for job in self._jobs.all()
            if job.addon == OWNER and job.state in UNFINISHED
            for package_id in job.result.get("programs", ())
        }
        described = []
        for package in self._packages.values():
            own = self._own_version(package)
            system = None if own else next(iter(self._of_system(package).values()), None)
            newest = self._newest(package.id)
            size = sum(source.size for source in self._sources(newest))
            described.append({
                "id": package.id, "name": package.name, "purpose": package.purpose, "licence": package.licence,
                "homepage": package.homepage, "state": "own" if own else "system" if system else "missing",
                "version": own or (self._version(package, system) if system else "") or "",
                "newest": newest.version, "size": size, "offered": bool(size),
                "outdated": bool(own) and _numbers(own) < _numbers(newest.version), "job": busy.get(package.id, ""),
                "can_look": package.id in self._signed, "previous": self._previous(package.id),
                "needed_by": sorted({name for program in package.programs for name in needed_by.get(program, ())}),
            })  # fmt: skip
        return described

    # --- Fetching ---

    def install(self, package_ids: object) -> Job:
        """Fetch programs in the background. Only the owner starts this, with a click."""
        if not isinstance(package_ids, list) or not package_ids or len(package_ids) > len(self._packages):
            raise Problem("Unknown program.")
        wanted = list(dict.fromkeys(item for item in package_ids if isinstance(item, str)))
        packages = [self._newest(item) for item in wanted if item in self._packages]
        if len(packages) != len(package_ids):
            raise Problem("Unknown program.")
        for package in packages:
            if not self._sources(package):
                raise Problem(
                    f"There is no ready-made copy of {package.name} for this kind of computer."
                    " Install it with the software manager of your system. Veil finds it then."
                )
        names = " and ".join(filter(None, [", ".join(p.name for p in packages[:-1]), packages[-1].name]))
        with self._lock:
            for job in self._jobs.all():
                if job.addon == OWNER and job.state in UNFINISHED:
                    return job  # A second click changes nothing.
            return self._jobs.submit(
                OWNER, KIND, {"programs": wanted}, title=f"Setting up {names}", total=len(packages)
            )

    def remove(self, package_id: str) -> None:
        """Delete Veil's own copy. Programs of the system are never touched."""
        package = self._packages.get(package_id)
        if package is None:
            raise Problem("Unknown program.")
        self._take_away(package)
        shutil.rmtree(self._before(package_id), ignore_errors=True)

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
        size = sum(source.size for package in packages for source in self._sources(package))
        if shutil.disk_usage(self._folder).free < DISK_RESERVE + size * (UNPACKED_FACTOR + 1):
            raise Problem("There is not enough free disk space.")
        for number, package in enumerate(packages):
            job.progress(done=number, current=package.name)
            self._install(job, package)
        job.progress(done=len(packages))
        return {"programs": params["programs"]}

    def _install(self, job: Job, package: Package) -> None:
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
            if package.version_options:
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
        missing = dict(source.members)
        try:
            if archive.name.endswith(".zip"):
                with zipfile.ZipFile(archive) as zipped:
                    for member, name in source.members.items():
                        with zipped.open(member) as content:
                            _write(job, content, folder / name)
                        del missing[member]
            else:
                with tarfile.open(archive, "r|xz") as tar:
                    for item in tar:
                        if item.isreg() and item.name in missing and (packed := tar.extractfile(item)):
                            _write(job, packed, folder / missing.pop(item.name))
                        if not missing:
                            break
        except (KeyError, zipfile.BadZipFile, tarfile.TarError, lzma.LZMAError, EOFError) as exc:
            raise Problem(f"The download of {package.name} is damaged. Please try again.") from exc
        if missing:
            raise Problem(f"The download of {package.name} is not complete. Please try again.")

    def _try_out(self, job: Job, package: Package, folder: Path) -> None:
        """Start the new programs once, before they replace anything."""
        ending = ".exe" if self._computer.startswith("windows") else ""
        for program in package.programs:
            path = folder / f"{program}{ending}"
            answer = self._ask(path, package.version_options)
            if not answer:
                job.pause(1.0)  # A virus scanner may still hold the new file.
                answer = self._ask(path, package.version_options)
            if not answer:
                raise Problem(f"{package.name} does not work on this computer.")
            if "--enable-nonfree" in answer:
                raise Problem(f"This copy of {package.name} must not be passed on, so Veil does not use it.")

    def _take_away(self, package: Package, *, keep: bool = False) -> None:
        folder = self._folder / package.id
        if not folder.exists():
            return
        old = self._folder / f".veil-{secrets.token_hex(8)}"
        try:
            _rename(folder, old)
        except OSError as exc:
            raise Problem(f"{package.name} is being used. Try again when no task is running.") from exc
        if keep:
            shutil.rmtree(self._before(package.id), ignore_errors=True)
            _rename(old, self._before(package.id))
        shutil.rmtree(old, ignore_errors=True)


def _write(job: Job, content: IO[bytes], path: Path) -> None:
    written = 0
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
