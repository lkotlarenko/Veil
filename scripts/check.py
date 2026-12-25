#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Runs the checks of CI on this computer: ``python scripts/check.py``."""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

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
        *((f"Types on {system}", python("mypy", "--platform", system)) for system in SYSTEMS),
        ("Types of the page", [npm, "--prefix", "tests/types", "run", "--silent", "check"] if npm else None),
        ("Tests", python("pytest", "-q")),
    ]


def main() -> None:
    failed = []
    for name, command in steps():
        print(f"\n== {name}{'' if command else ': skipped, the tool is not installed'}", flush=True)
        if command and subprocess.run(command, cwd=ROOT, check=False).returncode:  # noqa: S603
            failed.append(name)
    if failed:
        raise SystemExit(f"\nFailed: {', '.join(failed)}")
    print("\nEverything passed.")


if __name__ == "__main__":
    main()
