# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The real FFmpeg, yt-dlp and Deno for tests, see fetch_tools.py."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from veil.app import Application

FOLDER = os.environ.get("VEIL_TEST_TOOLS", "")
needs_tools = pytest.mark.skipif(not FOLDER, reason="VEIL_TEST_TOOLS does not name a folder with FFmpeg")


def use_tools(app: Application) -> None:
    """Let this Veil use the fetched programs, as if its owner had set them up."""
    app.binaries._folder = Path(FOLDER).resolve()


def film(path: Path, *options: str, seconds: float = 2, size: str = "320x240", sound: bool = True) -> Path:
    """Make a short test film with FFmpeg. ``options`` choose the formats."""
    ending = ".exe" if os.name == "nt" else ""
    path.parent.mkdir(parents=True, exist_ok=True)
    command = [str(Path(FOLDER).resolve() / "ffmpeg" / f"ffmpeg{ending}"), "-v", "error", "-y"]
    command += ["-f", "lavfi", "-i", f"testsrc2=duration={seconds}:size={size}:rate=25"]
    if sound:
        command += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
    subprocess.run([*command, *options, str(path)], check=True, timeout=60)
    return path
