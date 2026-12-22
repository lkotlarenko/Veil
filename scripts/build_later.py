#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Builds the update file of a version that does not exist: ``build_later.py FOLDER``.

It is this source with a higher number. tests/installed.py uses it to try a real update before a
release. It is never published.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NEEDED = ("src", "scripts", "packaging", "LICENSE", "THIRD_PARTY_NOTICES.md")

sys.path.insert(0, str(ROOT / "src"))
from veil import __version__  # noqa: E402 - needs the path above


def main(folder: Path) -> None:
    copy = folder / "source"
    copy.mkdir(parents=True)
    for name in NEEDED:
        if (ROOT / name).is_dir():
            shutil.copytree(ROOT / name, copy / name, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copy(ROOT / name, copy / name)
    major, minor, patch = __version__.split(".")
    later = f'__version__ = "{major}.{minor}.{int(patch) + 1}"\n'
    (copy / "src" / "veil" / "__init__.py").write_text(later, "utf-8")
    for script, *options in (["build_app.py"], ["build_installer.py", "update"]):
        command = [sys.executable, str(copy / "scripts" / script), str(folder), *options]
        subprocess.run(command, check=True)  # noqa: S603 - fixed arguments


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(Path(sys.argv[1]).resolve())
