# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Runs the tests in several processes, in the same way on GitHub and on your computer.

``python -m tests.run``              everything that this computer can run
``python -m tests.run page``         only the tests in a real browser
``python -m tests.run rest 1/2``     the first half of all the others
What follows ``--`` goes to pytest. All files that the tests make are in one folder, which is deleted at the end.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOTHING_FOUND = 5  # How pytest says that no test fits.
ROOM = 3 * 1024**3  # What the tests need, and what always stays free.


def processes() -> int:
    """A computer of GitHub does nothing else. On your own, half of it stays free."""
    here = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 2
    return here if os.environ.get("CI") else max(2, min(8, here // 2))


def place() -> str | None:
    """On many Linux computers /tmp is in the memory, and too small."""
    if own := os.environ.get("TMPDIR"):
        return own
    return "/var/tmp" if sys.platform == "linux" else None  # noqa: S108 - only for a private folder in it


def run(folder: Path, options: list[str]) -> int:
    known = {"TMPDIR": str(folder), "TEMP": str(folder), "TMP": str(folder)}
    command = [
        sys.executable,
        "-m",
        "pytest",
        "-p",
        "no:cacheprovider",
        f"--basetemp={folder / 't'}",
        *options,
    ]
    code = subprocess.run(command, cwd=ROOT, env={**os.environ, **known}, check=False).returncode
    return 0 if code == NOTHING_FOUND else code


def main(words: list[str]) -> int:
    own, more = (words[: words.index("--")], words[words.index("--") + 1 :]) if "--" in words else (words, [])
    kind = next((word for word in own if word in {"page", "rest"}), "")
    part = next((word for word in own if "/" in word), "1/1")
    # The page and the rest never share a process. A browser keeps its loop running there, which disturbs others.
    kinds = [kind] if kind else ["rest", "page"]
    if shutil.disk_usage(place() or tempfile.gettempdir()).free < ROOM:
        print("There is not enough free space for the tests. They need 3 GB.")
        return 1
    folder = Path(tempfile.mkdtemp(prefix="veil-", dir=place()))
    try:
        together = ["-n", str(processes()), "--dist", "worksteal", "-m", "not alone"]
        return max(
            run(folder, ["tests", f"--kind={kind}", f"--part={part}", *more, *how])
            for kind in kinds
            for how in (
                together,
                ["-m", "alone", "-o", "faulthandler_timeout=240"],
            )  # A large model takes its time.
        )
    finally:
        for _ in range(20):  # A program that just ended may hold a file for a moment, above all on Windows.
            shutil.rmtree(folder, ignore_errors=True)
            if not folder.exists():
                break
            time.sleep(0.5)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
