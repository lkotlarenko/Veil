# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Makes sure that Veil runs once, and lets a second start talk to the first.

The lock belongs to the running process, so it disappears with it, also after a crash. The
doorbell is a port that only this computer can reach. It answers whoever knows the secret from a
file that only the user can read, and it knows only a few words.
"""

from __future__ import annotations

import json
import os
import secrets
import socket
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

from veil.security.files import private_folder, write_private

WORDS = {"open", "quit", "restart"}
MAX_MESSAGE = 200
TIMEOUT = 5.0  # A second start waits this long for an answer.
SILENCE = 1.0  # Must be much shorter, or one silent caller keeps everybody else waiting.


def _lock(descriptor: int) -> bool:
    try:
        if sys.platform == "win32":
            import msvcrt

            msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


class Instance:
    def __init__(self, data: Path) -> None:
        self._data = private_folder(data)
        self._descriptor = -1
        self._bell: socket.socket | None = None

    @property
    def _card(self) -> Path:
        return self._data / "instance.json"

    # --- The running Veil ---

    def acquire(self) -> bool:
        """Become the only running Veil of this data folder. False if there is one already."""
        descriptor = os.open(self._data / "veil.lock", os.O_RDWR | os.O_CREAT, 0o600)
        if not _lock(descriptor):
            os.close(descriptor)
            return False
        self._descriptor = descriptor
        return True

    def listen(self, hear: Callable[[str], None]) -> None:
        """Answer the doorbell. ``hear`` gets one of the known words, in another thread."""
        bell = socket.create_server(("127.0.0.1", 0), backlog=4)
        self._bell, secret = bell, secrets.token_hex(32)
        card = {"pid": os.getpid(), "port": bell.getsockname()[1], "secret": secret}
        write_private(self._card, json.dumps(card).encode())

        def answer() -> None:
            while True:
                try:
                    caller, _ = bell.accept()
                except OSError:
                    return  # Closed.
                with caller:
                    try:
                        caller.settimeout(SILENCE)
                        said, _, word = (
                            caller.makefile("rb").readline(MAX_MESSAGE).decode("ascii").partition(" ")
                        )
                        word = word.strip()
                        if secrets.compare_digest(said, secret) and word in WORDS:
                            caller.sendall(b"ok\n")
                            hear(word)
                    except (OSError, ValueError):
                        pass

        threading.Thread(target=answer, name="doorbell", daemon=True).start()

    def release(self) -> None:
        if self._bell is not None:
            self._card.unlink(missing_ok=True)
            try:
                self._bell.shutdown(socket.SHUT_RDWR)  # Linux only wakes the waiting thread like this.
            except OSError:
                pass
            self._bell.close()
            self._bell = None
        if self._descriptor >= 0:
            os.close(self._descriptor)
            self._descriptor = -1

    # --- Everybody else ---

    def is_running(self) -> bool:
        """Tell whether another process has the lock."""
        if self._descriptor >= 0:
            return False
        free = self.acquire()
        self.release()
        return not free

    def pid(self) -> int:
        """Return the process that answers the doorbell, or 0."""
        try:
            return int(json.loads(self._card.read_bytes())["pid"])
        except (OSError, ValueError, KeyError, TypeError):
            return 0

    def ring(self, word: str) -> bool:
        """Say one word to the running Veil. False if nobody answers."""
        try:
            card = json.loads(self._card.read_bytes())
            with socket.create_connection(("127.0.0.1", int(card["port"])), TIMEOUT) as line:
                line.sendall(f"{card['secret']} {word}\n".encode())
                return line.recv(10) == b"ok\n"
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def wait_until_free(self, seconds: float) -> bool:
        deadline = time.monotonic() + seconds
        while self.is_running():
            if time.monotonic() > deadline:
                return False
            time.sleep(0.1)
        return True
