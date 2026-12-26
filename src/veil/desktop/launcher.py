# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Starts the right version of an installed Veil, and goes back if a new one does not work.

This program itself is only replaced by an installer, so it does as little as possible and
uses nothing but the standard library. A new version gets one try: it has to start, bring the
database up to date and answer within ``PATIENCE``. Otherwise its folder is marked, the data
returns to the copy from before, and the old version starts. A mark also remains if the
computer was switched off in the middle, so there is never an endless loop of tries.
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import signal
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from veil.core import snapshot
from veil.core.folders import Folders
from veil.core.i18n import N, speaking, t
from veil.core.packaged import without_window
from veil.core.process import OwnProgram, ProcessError, become, end_process
from veil.core.system_language import system_language
from veil.core.versions import BUNDLED, HOME, LAUNCHER, PROGRAM, PROTOCOL, READY, State, Versions
from veil.desktop import dialogs, uninstall
from veil.desktop.instance import Instance

PATIENCE = 90.0  # A slow computer may check every new file first.
ENDING = 8.0
INSTALLED = "--installed"  # Only installers use this and the next two.
FORGET_DATA, FORGET_PROGRAMS = "--forget-data", "--forget-programs"
PAUSE = 0.05

log = logging.getLogger("veil.launcher")


def program(folder: Path) -> list[str]:
    return [str(folder / PROGRAM)]


def is_healthy(port: int) -> bool:
    """Ask Veil itself, like a browser would."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request("GET", "/api/health")
        return bool(json.loads(connection.getresponse().read(100)) == {"ok": True})
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        connection.close()


class Launcher:
    def __init__(
        self,
        versions: Versions,
        data: Path,
        own_command: Sequence[str],
        *,
        program: Callable[[Path], list[str]] = program,
        patience: float = PATIENCE,
        environment: Mapping[str, str] | None = None,
    ) -> None:
        self._versions = versions
        self._data = data
        self._program = program
        self._patience = patience
        self._environment = {
            **(os.environ if environment is None else environment),
            LAUNCHER: json.dumps({"command": list(own_command), "protocol": PROTOCOL}), HOME: str(versions.home), BUNDLED: str(versions.bundled),
            # A packaged program must not take the folders of its parent for its own.
            "PYINSTALLER_RESET_ENVIRONMENT": "1",
        }  # fmt: skip
        self._environment.pop(READY, None)
        self._new: OwnProgram | None = None
        self._asked_to_end = False

    @property
    def _copy(self) -> Path:
        return self._versions.home / "snapshot"

    def run(self, options: Sequence[str]) -> int:
        """Start Veil. On Linux and macOS, this only returns after a new version was tried."""
        state = self._versions.choose()
        if state.trying:
            log.warning("The last try of %s was interrupted.", state.pending)
            self._go_back(state, "interrupted")
        elif state.pending and (new := self._try(state, options)):
            return self._stay(new)
        if self._asked_to_end:
            return 0
        self._versions.save(state)
        folder = self._versions.folder(state.current)
        if folder is None:
            raise ProcessError(
                "A part of Veil is missing. Please install Veil again. Your data is still there."
            )
        become([*self._program(folder), *options], self._environment)
        return 0

    # --- A new version ---

    def _try(self, state: State, options: Sequence[str]) -> OwnProgram | None:
        folder = self._versions.folder(state.pending)
        assert folder is not None  # noqa: S101 - checked in choose
        try:
            snapshot.take(self._data, self._copy)
        except OSError as exc:
            log.warning("No copy of the data: %s", type(exc).__name__)
            # The new version is not to blame, so the next start may try again.
            state.notice = {"kind": "no_copy", "version": state.pending}
            return None
        state.trying = True
        self._versions.save(state)
        ready = self._versions.home / "ready.json"
        ready.unlink(missing_ok=True)
        log.info("Trying %s.", state.pending)
        new = None
        self._listen()
        try:
            new = OwnProgram([*self._program(folder), *options], {**self._environment, READY: str(ready)})
            self._new = new
            reason = self._watch(new, ready, state.pending)
        except ProcessError:
            reason = "start"
        ready.unlink(missing_ok=True)
        if new is not None and not reason:
            log.info("%s works.", state.pending)
            self._versions.promote(state)
            return new
        if new is not None:
            new.end(ENDING)
        if self._asked_to_end:
            # The system ends everything, for example to shut down. The next start tries again.
            log.info("The try of %s was ended by the system.", state.pending)
            self._put_back()
            state.trying = False
            self._versions.save(state)
            return None
        log.warning("%s does not work: %s", state.pending, reason)
        self._go_back(state, reason)
        return None

    def _watch(self, new: OwnProgram, ready: Path, version: str) -> str:
        """Return an empty text if the new version answers correctly, otherwise what was wrong."""
        deadline = time.monotonic() + self._patience
        while time.monotonic() < deadline:
            if self._asked_to_end:
                return "asked"
            if new.code is not None:
                return "ended"
            try:
                answer: Any = json.loads(ready.read_bytes())
                if answer["version"] != version:
                    return "version"
                if is_healthy(int(answer["port"])):
                    return ""
            except (OSError, ValueError, KeyError, TypeError):
                pass
            time.sleep(PAUSE)
        return "late"

    def _go_back(self, state: State, reason: str) -> None:
        """Return to the version and the data from before."""
        self._put_back()
        self._versions.give_up(state, reason)

    def _put_back(self) -> None:
        instance = Instance(self._data)
        if not instance.wait_until_free(1.0):
            # A part of the new version is left. It would write into the data that comes back.
            if pid := instance.pid():
                end_process(pid)
            instance.wait_until_free(ENDING)
        if self._copy.is_dir():
            snapshot.put_back(self._copy, self._data)

    def _listen(self) -> None:
        """Pass on that the system wants Veil to end. The new version would stay behind otherwise."""
        if sys.platform != "win32":
            for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
                signal.signal(number, self._end)

    def _end(self, *_: object) -> None:
        self._asked_to_end = True
        if self._new is not None:
            self._new.ask_to_end()

    @staticmethod
    def _stay(new: OwnProgram) -> int:
        """Remain until the new version ends, because the system may be watching this process."""
        return 0 if sys.platform == "win32" else max(0, new.wait())


def places(launcher: Path, data: Path) -> Versions:
    """Return where versions are. Only on Windows, updates go into the folder of the installation.

    On macOS that would break the signature of the app, and on Linux it belongs to the system.
    """
    folder = launcher.parent
    if sys.platform == "win32":
        return Versions(folder, folder / "versions")
    if sys.platform == "darwin":
        return Versions(data / "app", folder.parent / "Resources" / "versions")
    return Versions(data / "app", folder / "versions")


def main() -> None:
    options = sys.argv[1:]
    here = Path(sys.executable).resolve()
    chosen = options[options.index("--data-dir") + 1] if "--data-dir" in options[:-1] else ""
    folders = Folders.for_user(chosen).create()
    log_file = folders.logs / "launcher.log"
    if log_file.is_file() and log_file.stat().st_size > 100_000:
        log_file.unlink()
    logging.basicConfig(
        filename=log_file, level=logging.INFO, format="%(asctime)s %(message)s", encoding="utf-8"
    )
    instance = Instance(folders.data)
    if "--quit" in options:
        # Installers use this. A Veil that does not answer is left to them.
        instance.ring("quit")
        raise SystemExit(0 if instance.wait_until_free(15) else 1)
    if FORGET_DATA in options or FORGET_PROGRAMS in options:
        # The uninstaller of Windows asked the person before.
        logging.shutdown()
        if instance.is_running():
            raise SystemExit(1)
        if FORGET_DATA in options:
            uninstall.remove_data(folders)
        else:
            uninstall.remove_program_files(folders)
        return
    if instance.is_running():
        # A second click on the icon shows the Veil that is already running.
        if "--background" not in options:
            instance.ring("open")
        return
    # An AppImage is mounted at another place each time. Only its file stays the same.
    own = os.environ.get("APPIMAGE") if sys.platform == "linux" else None
    try:
        versions = places(here, folders.data)
        if INSTALLED in options:
            versions.forget_failures()
        launcher = Launcher(versions, folders.data, [own or str(here)])
        code = launcher.run([option for option in options if option != INSTALLED] or ["--open"])
    except (OSError, ProcessError) as exc:
        log.exception("Veil could not start.")
        text = str(exc) if isinstance(exc, ProcessError) else N("Restart the computer and try again.")
        with speaking(system_language()):
            dialogs.tell(t("Veil could not start"), t(text))
        raise SystemExit(1) from exc
    raise SystemExit(code)


if __name__ == "__main__":
    without_window(main)
