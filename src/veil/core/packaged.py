# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Differences between Veil from an installer and Veil from its source folder."""

from __future__ import annotations

import sys
import traceback
from collections.abc import Callable
from pathlib import Path

_PACKAGE = Path(__file__).resolve().parents[1]
RUN = "--run-part"
# Files of Veil that are started as their own process and never imported by it.
PARTS = (
    "veil.core.backup.copy_worker",
    "veil.core.community.sql_worker",
    "veil.core.media.picture_worker",
    "veil.core.media.speech_worker",
    "veil.core.media.text_worker",
    "veil.core.media.animated_worker",
    "veil.addons.editor.edit_worker",
    "veil.addons.editor.motion_worker",
    "veil.addons.cards.reader",
    "veil.addons.folio.book_worker",
    "veil.addons.folio.backup_reader",
    "veil.core.pdf.pdf_worker",
    "veil.core.sheets.sheet_worker",
    "veil.core.text.words_worker",
    "veil.addons.tunes.tag_worker",
    "veil.addons.books.book_worker",
    "veil.addons.docs.docs_worker",
    "veil.addons.health.export_worker",
    "veil.addons.downloader.runner",
    "veil.security.trust_check",
)


def is_packaged() -> bool:
    return bool(getattr(sys, "frozen", False))


def part_command(script: Path, options: list[str]) -> list[str]:
    """Return how to run a Python file of Veil in its own process.

    ``options`` are for Python. An installed Veil brings its own Python, which always ignores the
    variables, packages and folders of the user.
    """
    if not is_packaged():
        return [sys.executable, *options, str(script)]
    name = ".".join(("veil", *script.relative_to(_PACKAGE).with_suffix("").parts))
    if name not in PARTS:
        raise ValueError("This part cannot run alone.")
    return [sys.executable, RUN, name]


def part_folder(script: Path) -> Path:
    """Return the folder in which such a part starts.

    An installed Veil keeps its Python files inside the program. The folder of a script is only there if it also holds
    other files, so a part must never be started in it.
    """
    return Path(sys.executable).parent if is_packaged() else script.parent


def run_part(arguments: list[str]) -> bool:
    """Be such a part if the command line says so. Called before anything else is loaded."""
    if arguments[:1] != [RUN]:
        return False
    import runpy

    name = arguments[1]
    if name not in PARTS:
        raise SystemExit(2)
    sys.argv[1:] = arguments[2:]
    without_window(lambda: runpy.run_module(name, run_name="__main__"))
    return True


def without_window(main: Callable[[], object]) -> None:
    """Run a program, and end it with a fault if an error is left over.

    An installed Veil has no console. For an error that nobody caught, Windows would show a box with technical words and
    wait until somebody closes it. Veil would neither end nor know that anything went wrong.
    """
    try:
        main()
    except Exception as exc:
        traceback.print_exc()  # Without a place to print, nothing happens.
        raise SystemExit(1) from exc
