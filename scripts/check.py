#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Runs the checks of CI on this computer: ``python scripts/check.py``.

The tests run in the finished archive of a release, so a file that is missing in it shows here, too.
Words after it go to ``tests.run``: ``python scripts/check.py page`` only runs the tests in a browser.
"""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
import tarfile
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import release_pack

ROOT = Path(__file__).resolve().parents[1]
SYSTEMS = ("linux", "darwin", "win32")


def steps() -> list[tuple[str, list[str] | None]]:
    """Return every check, without a command if its tool is not installed."""

    def python(module: str, *options: str) -> list[str] | None:
        return [sys.executable, "-m", module, *options] if importlib.util.find_spec(module) else None

    npm = shutil.which("npm") if (ROOT / "tests" / "types" / "node_modules").is_dir() else None
    return [
        ("Style", python("ruff", "check", ".")),
        ("Format", python("ruff", "format", "--check", ".")),
        ("Translations", [sys.executable, "scripts/i18n_check.py"]),
        *((f"Types on {system}", python("mypy", "--platform", system, "--cache-dir", f".mypy_cache/{system}")) for system in SYSTEMS),
        ("Types of the page", [npm, "--prefix", "tests/types", "run", "--silent", "check"] if npm else None),
    ]  # fmt: skip


def look(step: tuple[str, list[str] | None]) -> tuple[str, bool, str]:
    name, command = step
    if not command:
        return name, True, "skipped, the tool is not installed"
    done = subprocess.run(command, cwd=ROOT, check=False, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")  # noqa: S603  # fmt: skip
    return name, done.returncode == 0, done.stdout.strip() if done.returncode else "passed"


def main() -> None:
    failed = []
    (ROOT / "dist").mkdir(exist_ok=True)
    # The quick ones first and beside each other, so most mistakes show within a minute.
    with ThreadPoolExecutor() as pool:
        for name, good, text in pool.map(look, steps()):
            print(f"== {name}: {text}", flush=True)
            failed += [] if good else [name]
    if failed:
        raise SystemExit(f"\nFailed: {', '.join(failed)}. The tests come after that.")
    if importlib.util.find_spec("xdist") is None:
        raise SystemExit("\nInstall the packages of requirements-dev.txt for the tests.")
    print("== Tests in the finished archive", flush=True)
    with tempfile.TemporaryDirectory(
        prefix="veil-check-", dir=ROOT / "dist", ignore_cleanup_errors=True
    ) as place:
        with tarfile.open(release_pack.build(ROOT, Path(place) / "packed")) as archive:
            archive.extractall(place, filter="data")
        unpacked = next(folder for folder in Path(place).iterdir() if (folder / "pyproject.toml").is_file())
        if subprocess.run([sys.executable, "-m", "tests.run", *sys.argv[1:]], cwd=unpacked, check=False).returncode:  # noqa: S603  # fmt: skip
            raise SystemExit("\nFailed: Tests")
    print("\nEverything passed.")


if __name__ == "__main__":
    main()
