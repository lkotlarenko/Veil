# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The real FFmpeg, yt-dlp, Deno and Tesseract for tests, see fetch_tools.py."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import threading
from pathlib import Path

import pytest

from veil.app import Application
from veil.security.trusted_keys import TrustedKey

FOLDER = os.environ.get("VEIL_TEST_TOOLS", "")
needs_tools = pytest.mark.skipif(not FOLDER, reason="VEIL_TEST_TOOLS does not name a folder with FFmpeg")
# There is none for every kind of computer.
needs_tesseract = pytest.mark.skipif(
    not (Path(FOLDER) / "tesseract" / "veil.json").is_file(), reason="VEIL_TEST_TOOLS has no Tesseract"
)


def use_tools(app: Application) -> None:
    """Let this Veil use the fetched programs, as if its owner had set them up."""
    folder = Path(FOLDER).resolve()
    app.binaries._folder = folder
    if (folder / "candidate.json").is_file():  # See candidate.py.
        key = json.loads((folder / "candidate.json").read_bytes())
        app.binaries._signed["yt-dlp"]._keys = {key["id"]: TrustedKey(key["public"])}


def program(name: str) -> str:
    """The path of one of the fetched programs."""
    return str(Path(FOLDER).resolve() / "ffmpeg" / f"{name}{'.exe' if os.name == 'nt' else ''}")


def film(path: Path, *options: str, seconds: float = 2, size: str = "320x240", sound: bool = True) -> Path:
    """Make a short test film with FFmpeg. ``options`` choose the formats."""
    path.parent.mkdir(parents=True, exist_ok=True)
    command = [program("ffmpeg"), "-v", "error", "-y"]
    command += ["-f", "lavfi", "-i", f"testsrc2=duration={seconds}:size={size}:rate=25"]
    if sound:
        command += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
    subprocess.run([*command, *options, str(path)], check=True, timeout=60)
    return path


class Listener:
    """A private server on this computer that nobody may reach."""

    def __init__(self, seen: list[str]) -> None:
        self._seen = seen
        self._socket = socket.create_server(("127.0.0.1", 0))
        self._thread = threading.Thread(target=self._accept, daemon=True)

    def _accept(self) -> None:
        try:
            while True:
                connection, address = self._socket.accept()
                connection.close()
                self._seen.append(str(address))
        except OSError:
            pass

    def __enter__(self) -> int:
        self._thread.start()
        return int(self._socket.getsockname()[1])

    def __exit__(self, *_: object) -> None:
        self._socket.close()
