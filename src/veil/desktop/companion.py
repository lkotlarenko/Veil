# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The small program behind the tray icon. It starts Veil, watches it and shows its state.

It waits for the system, for Veil or for a second start, and never looks at a clock, so it
uses no processor time while nothing happens.
"""

from __future__ import annotations

import logging
import os
import sys
import threading
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from veil import __version__
from veil.core.diagnostics.crash import GIVE_UP_AFTER, CrashBook
from veil.core.i18n import N, speaking, t
from veil.core.process import ProcessError, RunningProcess
from veil.core.start_options import StartOptions
from veil.core.system_language import system_language
from veil.core.versions import READY
from veil.desktop import dialogs
from veil.desktop.control import read_line, write_line
from veil.desktop.instance import Instance
from veil.desktop.menu import Make, Tray, view

RESTART = 75  # Veil ends with this code if the launcher should start the newest version.
LONGEST_WAIT = 30.0  # After several crashes in a row, Veil gets this many seconds to recover.
PATIENCE = 10.0

log = logging.getLogger("veil.companion")


class Companion:
    """``command`` starts Veil itself. ``make`` creates the icon, see tray.py."""

    def __init__(
        self, command: Sequence[str], data: Path, make: Make, *, open_at_start: bool = False,
        tell: Callable[[str, str], None] = dialogs.tell, book: CrashBook | None = None,
    ) -> None:  # fmt: skip
        self._command = list(command)
        self._instance = Instance(data)
        self._show_message = tell
        self._book = book
        self._called = threading.Event()  # Ends the wait before another try.
        self._lock = threading.RLock()
        self._veil: RunningProcess | None = None
        self._state: dict[str, Any] | None = None
        self._language = system_language()  # Until the owner chooses another one.
        self._stopping = False  # Somebody asked Veil to end, so its end is no surprise.
        self._again = False
        # What to open as soon as Veil runs.
        self._place: str | None = "" if open_at_start else None
        self._tried = READY in os.environ  # The launcher is watching this start.
        self.code = 0
        self._shown = StartOptions.read(data).icon
        self._tray: Tray = make(self.click)

    def run(self) -> int:
        """Stay until somebody quits. Return RESTART if the launcher should take over."""
        if not self._instance.acquire():
            self._instance.ring("open")
            return 0
        try:
            self._instance.listen(self._hear)
            self._start()
            self._tray.run()
        finally:
            self._end_veil()
            self._instance.release()
        return self.code

    def _hear(self, word: str) -> None:
        self.click({"open": "open", "quit": "quit", "restart": "restart"}[word])

    # --- Veil itself ---

    def _start(self) -> None:
        with self._lock:
            if self._veil is not None:
                return
            self._stopping = self._again = False
            self._called.set()
            self._called = threading.Event()
            try:
                self._veil = RunningProcess(self._command, None, dict(os.environ), talk=True)
            except ProcessError as exc:
                log.warning("Veil could not be started: %s", exc)
                self._leave(1)
                return
            threading.Thread(target=self._watch, args=(self._veil,), daemon=True).start()
        self._draw()

    def _watch(self, veil: RunningProcess) -> None:
        """Follow one run of Veil to its end."""
        problem, answered = "", False
        while (message := read_line(veil.messages)) is not None:
            if "problem" in message:
                problem = str(message["problem"])
                continue
            with self._lock:
                self._state, answered = message, True
                self._language = str(message.get("language") or "") or system_language()
                place, self._place = self._place, None
                os.environ.pop(READY, None)  # Veil answered the launcher. Later starts are normal ones.
            self._draw()
            if place is not None:
                self._ask({"do": "open", "place": place})
        code = veil.wait(PATIENCE)
        veil.close()
        with self._lock:
            self._veil = self._state = None
            stopping, again = self._stopping, self._again
        log.info("Veil ended with %s.", code)
        if code == RESTART:
            self._leave(RESTART)
        elif again:
            self._start()
        elif stopping:
            self._draw()
        elif code == 0:
            self._leave(0)  # It was ended in the browser.
        elif not problem and not self._tried and self._recover(code):
            pass
        elif not answered:
            # It never worked. If the launcher is trying a new version, it has to know.
            if not self._tried:
                self._tell(N("Veil could not start"), problem or N("Restart the computer and try again."))
            self._leave(1)
        else:
            self._draw()

    def _recover(self, code: int | None) -> bool:
        """Start Veil again after a crash, each time a little later. Return whether that is still worth a try."""
        if self._book is None or self._book.conclude(code) is None:
            return False  # It never began, so there is nothing to go on from.
        times = self._book.in_a_row()
        if times >= GIVE_UP_AFTER:
            self._draw()
            self._tell(N("Veil has stopped"), N("It stopped several times in a row, also in safe mode. Restart the computer, then open Veil again. If that does not help, install the newest version. Your data stays as it is."))  # fmt: skip
            return True
        with self._lock:
            called = self._called
        self._draw()
        if times < 2 or not called.wait(min(2.0**times, LONGEST_WAIT)):
            self._start()
        return True

    def _ask(self, message: dict[str, Any]) -> None:
        with self._lock:
            if self._veil is not None:
                try:
                    write_line(self._veil.questions, message)
                except (OSError, ValueError):
                    pass  # It is ending. The watching thread notices it.

    def _end_veil(self) -> None:
        with self._lock:
            veil, self._stopping = self._veil, True
        if veil is not None:
            self._ask({"do": "quit"})
            if veil.wait(PATIENCE) is None:
                veil.stop()

    def _leave(self, code: int) -> None:
        self._called.set()
        self.code = code
        self._tray.stop()

    # --- The icon ---

    def _draw(self) -> None:
        with self._lock:
            state, busy = self._state, self._veil is not None
            if state is not None:
                self._shown = state.get("icon") is not False
            shown = self._shown
        with speaking(self._language):
            self._tray.show(replace(view(state, __version__, busy=busy), shown=shown))

    def _tell(self, title: str, text: str) -> None:
        with speaking(self._language):
            self._show_message(t(title), t(text))

    def click(self, item: str) -> None:
        """Do what a line of the menu says. May be called from any thread."""
        with self._lock:
            state = self._state
        places = {
            "open": "",
            "updates": "settings/updates",
            "connect": "settings/connect",
        }
        if item in places:
            if state is None:
                self._place = places[item]
                self._start()
            else:
                self._ask({"do": "open", "place": places[item]})
        elif item in {"network", "startup"} and state is not None:
            on = state.get("network") if item == "network" else state.get("startup") == "on"
            self._ask({"do": item, "on": not on})
        elif item == "start":
            self._start()
        elif item == "restart" and state and state.get("installed"):
            self._ask({"do": "restart"})  # Through the launcher, which also knows about a new version.
        elif item in {"stop", "restart"}:
            with self._lock:
                self._stopping, self._again = True, item == "restart"
            self._ask({"do": "quit"})
        elif item == "quit":
            self._leave(0)


def server_command(options: Sequence[str]) -> list[str]:
    """Return how the tray program starts Veil itself."""
    from veil.core.packaged import is_packaged

    start = [sys.executable] if is_packaged() else [sys.executable, "-m", "veil"]
    return [*start, "--supervised", *options]
