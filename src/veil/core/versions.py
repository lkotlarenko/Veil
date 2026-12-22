# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The versions of an installed Veil: where they are, and which one runs.

Every version has its own folder, so an update never touches the version that is running.
``state.json`` says which one to start. The launcher reads this file too, so it only uses
the standard library, and later versions may add to the state but never change its meaning.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from veil.security.files import patiently, private_folder, replace, write_private

PROGRAM = "veil-app.exe" if sys.platform == "win32" else "veil-app"
MAX_STATE = 64 * 1024
MAX_FAILED = 20
_VERSION = re.compile(r"\d{1,4}\.\d{1,4}\.\d{1,4}")
# Written into manifests. A version that needs a newer launcher has to come with its installer.
PROTOCOL = 1
# The option with which an installed version starts a new one for the first time, see core/updates.py.
WARM_UP = "--warm-up"
# What the launcher tells the version that it starts.
LAUNCHER, HOME, BUNDLED, READY = "VEIL_LAUNCHER", "VEIL_APP_HOME", "VEIL_BUNDLED", "VEIL_READY"


def launcher_command() -> list[str]:
    """Return how to start the launcher of this process, or an empty list if there is none."""
    try:
        command = json.loads(os.environ[LAUNCHER])["command"]
    except (KeyError, ValueError, TypeError):
        return []
    return [str(part) for part in command] if isinstance(command, list) else []


def is_version(name: str) -> bool:
    return bool(_VERSION.fullmatch(name))


def numbers(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


@dataclass
class State:
    """What the launcher has to know. ``pending`` is installed, but has not proven itself yet."""

    current: str = ""
    previous: str = ""
    pending: str = ""
    trying: bool = False  # The pending version was started and has not answered yet.
    failed_versions: dict[str, float] = field(default_factory=dict)
    sequence: int = 0  # The highest number of a manifest that proved itself here.
    pending_sequence: int = 0
    notice: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_json(cls, data: bytes) -> State:
        """Read a state. Raises ValueError if it makes no sense."""
        content = json.loads(data)
        if not isinstance(content, dict):
            raise ValueError("Not a state.")
        state = cls()
        for item in fields(cls):
            value = content.get(item.name, getattr(state, item.name))
            if type(value) is not type(getattr(state, item.name)):
                raise ValueError("Not a state.")
            setattr(state, item.name, value)
        if any(name and not is_version(name) for name in (state.current, state.previous, state.pending)):
            raise ValueError("Not a version.")
        state.failed_versions = {
            str(name): float(moment)
            for name, moment in list(state.failed_versions.items())[-MAX_FAILED:]
            if is_version(str(name))
        }
        return state


class Versions:
    """``home`` belongs to Veil and holds the state and the updates. ``bundled`` came with the installer."""

    def __init__(self, home: Path, bundled: Path) -> None:
        self.home = home
        self.bundled = bundled

    @classmethod
    def of_this_process(cls) -> Versions | None:
        """Return the versions if a launcher started this process, else None."""
        home, bundled = os.environ.get(HOME, ""), os.environ.get(BUNDLED, "")
        return cls(Path(home), Path(bundled)) if home and bundled else None

    # --- Folders ---

    @property
    def updates(self) -> Path:
        return self.home / "versions"

    def folder(self, version: str) -> Path | None:
        """Return the folder of a version that can be started."""
        if is_version(version):
            for place in (self.updates, self.bundled):
                if (place / version / PROGRAM).is_file():
                    return place / version
        return None

    def available(self) -> list[str]:
        """Return all versions that can be started, the newest first."""
        found = set()
        for place in (self.updates, self.bundled):
            if place.is_dir():
                found |= {path.name for path in place.iterdir() if self.folder(path.name)}
        return sorted(found, key=numbers, reverse=True)

    # --- State ---

    @property
    def _file(self) -> Path:
        return self.home / "state.json"

    def load(self) -> State:
        try:
            with patiently(lambda: self._file.open("rb")) as file:
                return State.from_json(file.read(MAX_STATE))
        except (OSError, ValueError):
            return State()

    def save(self, state: State) -> None:
        private_folder(self.home)
        write_private(self._file, json.dumps(asdict(state), indent=1).encode())

    # --- Changes ---

    def install(self, folder: Path, version: str, sequence: int) -> None:
        """Take over a complete folder as the next version to try."""
        if not is_version(version) or not (folder / PROGRAM).is_file():
            raise ValueError("Not a version of Veil.")
        state = self.load()
        target = self.updates / version
        bundled = self.bundled != self.updates and (self.bundled / version).exists()
        if bundled or version in {state.current, state.previous}:
            raise ValueError("This version is already there.")
        self._remove(target)
        private_folder(self.updates)
        replace(folder, target)
        state.pending, state.trying, state.pending_sequence = version, False, sequence
        state.failed_versions.pop(version, None)
        state.notice = {}
        self.save(state)

    def choose(self) -> State:
        """Decide what to start. Also notices versions that an installer added."""
        state, available = self.load(), self.available()
        if not self.folder(state.current):
            # The first start, or the state was lost.
            usable = [name for name in available if name not in state.failed_versions] or available
            state.current = usable[-1] if usable else ""
            state.trying = False
        if not self.folder(state.pending):
            state.pending, state.trying, state.pending_sequence = "", False, 0
        newer = [
            name for name in available
            if name not in state.failed_versions and state.current and numbers(name) > numbers(state.current)
        ]  # fmt: skip
        if newer and not state.pending:
            state.pending = newer[0]
        return state

    def promote(self, state: State) -> None:
        """The pending version works. Keep the one before it for emergencies and remove older ones."""
        state.previous, state.current = state.current, state.pending
        state.pending, state.trying = "", False
        state.sequence, state.pending_sequence = max(state.sequence, state.pending_sequence), 0
        state.notice = {"kind": "updated", "version": state.current}
        self.save(state)
        self.clean_up(state)

    def give_up(self, state: State, reason: str) -> None:
        """The pending version does not work. It is never tried again by itself."""
        self._remove(self.updates / state.pending)
        state.failed_versions[state.pending] = time.time()
        state.notice = {"kind": "failed", "version": state.pending, "reason": reason}
        state.pending, state.trying, state.pending_sequence = "", False, 0
        self.save(state)

    def forget_failures(self) -> None:
        """The owner ran an installer, so everything may be tried again."""
        state = self.load()
        state.failed_versions = {}
        self.save(state)

    def clean_up(self, state: State) -> None:
        """Remove what nobody needs any more. What came with the installer is left to its uninstaller."""
        keep = {state.current, state.previous, state.pending}
        if self.updates.is_dir():
            for path in self.updates.iterdir():
                if path.name not in keep and is_version(path.name):
                    self._remove(path)

    @staticmethod
    def _remove(path: Path) -> None:
        """Remove a folder completely, or leave it as something that nobody starts."""
        if path.is_symlink():
            path.unlink()
        elif path.exists():
            try:
                (path / PROGRAM).unlink(missing_ok=True)
            except OSError:
                return  # Windows still uses it. The next start tries again.
            shutil.rmtree(path, ignore_errors=True)
