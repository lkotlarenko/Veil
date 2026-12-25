# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Puts restored data in place while Veil is not running, and takes it back if Veil does not work with it.

Everything happens in one folder next to the data. ``new`` is what a backup brought, ``old`` what was there before, and
``state.json`` says which step comes next. Files are only ever renamed. A step can be repeated from any point, because
its source holds nothing but what this step has to move. So a power cut at any moment loses nothing.
"""

from __future__ import annotations

import json
import logging
import shutil
import time
from collections.abc import Iterator, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from veil.security.files import private_folder, replace, write_private

log = logging.getLogger("veil")
DATABASE = "veil.db"
KEEP = 14 * 24 * 3600.0  # So long, the owner can go back to the data from before.
READY = "ready"  # The owner has not decided yet.
ASIDE, PLACING, TRYING, DONE = "aside", "placing", "trying", "done"  # The way to the new data.
CLEARING, RETURNING = "clearing", "returning"  # The way back.
UNDONE, FAILED = "undone", "failed"


@dataclass(frozen=True)
class Group:
    """Files of an addon. ``place`` is below the data. With ``flat``, folders in it are not meant.

    ``kept`` ones stay where they are, because the backup did not bring them. But the way back remembers them, in case the
    addon deletes some that it no longer knows.
    """

    name: str
    place: str
    flat: bool
    kept: bool = False


def _databases(said: dict[str, Any]) -> list[str]:
    """What is swapped. Versions before 1.6.0 only had one database and did not write that down."""
    return [str(name) for name in said.get("databases", [DATABASE])]


class Swap:
    def __init__(self, data: Path) -> None:
        self._data = data
        self.folder = data / "backups" / "restore"
        self.new, self.old, self._gone = self.folder / "new", self.folder / "old", self.folder / "gone"

    def read(self) -> dict[str, Any]:
        try:
            said = json.loads((self.folder / "state.json").read_bytes())
        except (OSError, ValueError):
            return {}
        return said if isinstance(said, dict) and isinstance(said.get("groups"), list) else {}

    @property
    def state(self) -> str:
        return str(self.read().get("state", ""))

    def _write(self, said: dict[str, Any], state: str, end: str = "") -> dict[str, Any]:
        said = {**said, "state": state, "at": time.time(), "end": end or said.get("end", "")}
        write_private(self.folder / "state.json", json.dumps(said).encode())
        return said

    # --- What the owner decides ---

    def begin(self) -> Path:
        """Return an empty folder for the new data. What an earlier restore left stays until the new data is complete."""
        self.abandon()
        private_folder(self.folder)
        return private_folder(self.new)

    def abandon(self) -> None:
        """Forget new data that is not in use."""
        if self.state in {"", READY}:
            self.forget()
        else:
            shutil.rmtree(self.new, ignore_errors=True)

    def ready(
        self, groups: Sequence[Group], about: dict[str, Any], databases: Sequence[str] = (DATABASE,)
    ) -> None:
        """Everything is complete in ``new``. ``databases`` are their places below the data."""
        for folder in (self.old, self._gone):
            shutil.rmtree(folder, ignore_errors=True)
        said = {"groups": [asdict(group) for group in groups], "about": about, "databases": list(databases)}
        self._write(said, READY)

    def go(self) -> bool:
        """Use the new data at the next start."""
        said = self.read()
        if said.get("state") != READY or not all((self.new / name).is_file() for name in _databases(said)):
            return False
        self._write(said, ASIDE)
        return True

    def go_back(self) -> bool:
        """Use the data from before at the next start."""
        said = self.read()
        if said.get("state") != DONE or not (self.old / DATABASE).is_file():
            return False
        self._write(said, CLEARING, UNDONE)
        return True

    def leave_out(self, place: str, name: str) -> None:
        """Forget what lies in this folder below the data, and that its owner ``name`` was in the backup."""
        if not (said := self.read()):
            return

        def outside(path: object) -> bool:
            return path != place and not str(path).startswith(f"{place}/")

        about = said["about"]
        said["databases"] = [path for path in _databases(said) if outside(path)]
        said["groups"] = [group for group in said["groups"] if outside(group["place"])]
        said["about"] = {**about, "profiles": [other for other in about.get("profiles", []) if other != name]}
        write_private(self.folder / "state.json", json.dumps(said).encode())

    def forget(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)

    # --- While Veil is not running ---

    def apply(self) -> str:
        """Do what was decided. Called at every start, before anything is opened. Return the state."""
        said = self.read()
        state = said.get("state", "")
        if state in {"", READY} or (state == DONE and time.time() - float(said.get("at") or 0) > KEEP):
            if self.folder.exists():
                self.forget()
            return ""
        if state == TRYING:  # Veil ended before it worked with the new data.
            said = self._write(said, CLEARING, FAILED)
        try:
            self._go_on(said)
        except OSError:
            if said["state"] not in {ASIDE, PLACING}:
                raise
            log.exception("The restored data could not be put in place")
            state = self.state
            self._go_on(self._write(said, CLEARING if state == PLACING else RETURNING, FAILED))
        return self.state

    def _go_on(self, said: dict[str, Any]) -> None:
        if said["state"] == ASIDE:
            self._remember(said)
            self._move(said, self._data, self.old)
            said = self._write(said, PLACING)
        if said["state"] == PLACING:
            self._move(said, self.new, self._data)
            said = self._write(said, TRYING)
        if said["state"] == CLEARING:
            self._move(said, self._data, self._gone)
            said = self._write(said, RETURNING)
        if said["state"] == RETURNING:
            self._bring_back(said)
            self._move(said, self.old, self._data)
            for folder in (self._gone, self.new, self.old):
                shutil.rmtree(folder, ignore_errors=True)
            self._write(said, said["end"])

    def confirm(self) -> None:
        """Veil works with the new data."""
        said = self.read()
        if said.get("state") == TRYING:
            shutil.rmtree(self.new, ignore_errors=True)
            self._write(said, DONE)

    def take_back(self) -> bool:
        """Return to the data from before, because Veil does not work with the new data."""
        said = self.read()
        if said.get("state") != TRYING:
            return False
        self._go_on(self._write(said, CLEARING, FAILED))
        return True

    @staticmethod
    def _groups(said: dict[str, Any], kept: bool) -> list[Group]:
        return [group for group in (Group(**value) for value in said["groups"]) if group.kept == kept]

    def _move(self, said: dict[str, Any], source: Path, target: Path) -> None:
        # The log of the database first: applied to another database, it would destroy it.
        found = [
            f"{name}{ending}" for name in _databases(said) for ending in ("-wal", "-shm", "")
            if (source / f"{name}{ending}").is_file()
        ]  # fmt: skip
        for group in self._groups(said, kept=False):
            if (source / group.place).is_dir():
                found += [
                    f"{group.place}/{entry.name}" for entry in sorted((source / group.place).iterdir())
                    if not group.flat or entry.is_file()
                ]  # fmt: skip
        for name in found:
            private_folder((target / name).parent)
            replace(source / name, target / name)

    def _files(self, said: dict[str, Any], root: Path) -> Iterator[Path]:
        for group in self._groups(said, kept=True):
            folder = root / group.place
            for path in folder.glob("*" if group.flat else "**/*"):
                if path.is_file() and not path.is_symlink():
                    yield path.relative_to(root)

    def _remember(self, said: dict[str, Any]) -> None:
        """Give files that stay a second name, which needs no space. Not every disk can do that."""
        for name in self._files(said, self._data):
            target = self.old / name
            private_folder(target.parent)
            try:
                target.hardlink_to(self._data / name)
            except FileExistsError:
                continue
            except OSError:
                return

    def _bring_back(self, said: dict[str, Any]) -> None:
        for name in list(self._files(said, self.old)):
            if not (self._data / name).exists():
                private_folder((self._data / name).parent)
                replace(self.old / name, self._data / name)

    def size(self) -> int:
        """How much the data from before takes up."""
        found = (path.lstat() for path in self.old.rglob("*") if path.is_file())
        return sum(file.st_size for file in found if file.st_nlink == 1)
