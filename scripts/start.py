#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sets Veil up on the first start, then runs it: ``python scripts/start.py``.

On Windows, a double-click is enough. The packages from requirements.txt go into
the folder .venv of this copy.
Nothing on the rest of the computer changes. pip checks every download against
the hashes in requirements.txt. This only uses the Python standard library.
"""

from __future__ import annotations

import ast
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENVIRONMENT = ROOT / ".venv"
REQUIREMENTS = ROOT / "requirements.txt"
STAMP = ENVIRONMENT / "veil-setup"
PYTHON = ENVIRONMENT / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def wanted() -> str:
    """Describe a complete setup. An update of Veil or Python changes it."""
    digest = hashlib.sha256(REQUIREMENTS.read_bytes()).hexdigest()
    return f"{sys.version_info.major}.{sys.version_info.minor} {digest}"


def is_ready() -> bool:
    try:
        return PYTHON.exists() and STAMP.read_text(encoding="utf-8") == wanted()
    except (OSError, UnicodeError):
        return False


def fail(message: str) -> None:
    print(f"\n{message}", file=sys.stderr, flush=True)
    if sys.platform == "win32" and len(sys.argv) == 1 and sys.stdin.isatty():
        input("\nPress Enter to close this window.")  # A double-click opened it.
    raise SystemExit(1)


def add_veil() -> None:
    """Let the Python of the environment find Veil in the folder src."""
    folder = subprocess.run(  # noqa: S603
        [str(PYTHON), "-c", "import sysconfig; print(ascii(sysconfig.get_path('purelib')))"],
        capture_output=True, text=True, check=True,
    ).stdout  # fmt: skip
    (Path(ast.literal_eval(folder)) / "veil.pth").write_text(f"{ROOT / 'src'}\n", encoding="utf-8")


def set_up() -> None:
    print("Setting up Veil. This happens once and needs the internet…", flush=True)
    if ENVIRONMENT.exists():
        if not (ENVIRONMENT / "pyvenv.cfg").is_file():
            fail(f"The folder {ENVIRONMENT} was not made by Veil. Please move it away and try again.")
        shutil.rmtree(ENVIRONMENT)
    log = ROOT / "setup.log"
    commands = (
        [sys.executable, "-m", "venv", str(ENVIRONMENT)],
        [str(PYTHON), "-m", "pip", "install", "--disable-pip-version-check", "--no-input",
         "--require-hashes", "--only-binary", ":all:", "-r", str(REQUIREMENTS)],
    )  # fmt: skip
    with log.open("w", encoding="utf-8") as output:
        for command in commands:
            try:
                code = subprocess.run(command, stdout=output, stderr=output, check=False).returncode  # noqa: S603
            except OSError as exc:
                output.write(str(exc))
                code = 1
            if code:
                hint = (
                    "On Debian and Ubuntu, install the package python3-venv first."
                    if command is commands[0] and sys.platform == "linux"
                    else "Check your internet connection and try again."
                )
                fail(f"Veil could not be set up. {hint}\nDetails are in {log}.")
    log.unlink()
    add_veil()
    STAMP.write_text(wanted(), encoding="utf-8")
    print("Veil is ready.", flush=True)


def has_desktop() -> bool:
    """Tell whether a browser can be opened here."""
    return (
        sys.platform in {"win32", "darwin"}
        or bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    ) and not os.environ.get("SSH_CONNECTION")


def main() -> None:
    if sys.version_info < (3, 11):  # noqa: UP036 - this file also runs with an old Python
        fail("Veil needs Python 3.11 or newer.")
    arguments = sys.argv[1:]
    if not is_ready():
        set_up()
    if arguments == ["--setup-only"]:
        return
    command = [str(PYTHON), "-m", "veil", *(["--open"] if has_desktop() else []), *arguments]
    if os.name == "posix":
        os.execv(command[0], command)  # noqa: S606 - replaces this process, so signals reach Veil
    try:
        raise SystemExit(subprocess.run(command, check=False).returncode)  # noqa: S603
    except KeyboardInterrupt:
        raise SystemExit(0) from None


if __name__ == "__main__":
    main()
