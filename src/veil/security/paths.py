# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The only place where a path from a client becomes a real file."""

from __future__ import annotations

import os
import re
import stat
import unicodedata
from collections.abc import Iterable
from io import FileIO
from pathlib import Path
from typing import BinaryIO

_DRIVE = re.compile(r"^[A-Za-z]:")
MAX_PATH_LENGTH = 4096
MAX_FOLDER_NAME = 100
# Signs that some system does not allow in a name, halves of a character, and signs that turn a text around.
_NOT_IN_NAMES = re.compile(
    '[<>:"/\\\\|?*\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069\ud800-\udfff]'
)
_DEVICES = re.compile(
    r"(con|prn|aux|nul|conin\$|conout\$|(com|lpt)[0-9\u00b9\u00b2\u00b3])\s*(\..*)?", re.IGNORECASE
)


def is_safe_relative(value: object) -> bool:
    """Check a path as text, before the filesystem or the network is touched.

    On Windows, merely looking up ``\\\\server\\share`` sends the user's
    credentials to that server, so this must run first.
    """
    if not isinstance(value, str) or not value or len(value) > MAX_PATH_LENGTH or "\0" in value:
        return False
    if value.startswith(("/", "\\", "~")) or _DRIVE.match(value):
        return False
    if os.name == "nt" and ":" in value:
        return False
    return ".." not in re.split(r"[/\\]", value)


def resolve_inside(root: Path, relative: object, *, folder: bool = False) -> Path | None:
    """Return the regular file at ``relative``, or the folder, if it really is inside ``root``."""
    if not is_safe_relative(relative):
        return None
    try:
        real_root = root.resolve(strict=True)
        candidate = (real_root / str(relative)).resolve(strict=True)
        if candidate.is_relative_to(real_root) and (candidate.is_dir() if folder else candidate.is_file()):
            return candidate
    except (OSError, RuntimeError, ValueError):
        pass
    return None


def open_regular(path: Path) -> tuple[BinaryIO, os.stat_result]:
    """Open a resolved path. Fail if it was swapped for a link or a device."""
    flags = (
        os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    )
    descriptor = os.open(path, flags)
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise OSError("not a regular file")
        return os.fdopen(descriptor, "rb"), info
    except BaseException:
        os.close(descriptor)
        raise


def open_for_changes(path: Path) -> FileIO:
    """Open an existing file of Veil itself, without a buffer. Fail if it was swapped for a link or a device."""
    flags = os.O_RDWR | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags | getattr(os, "O_NONBLOCK", 0))
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise OSError("not a regular file")
        return FileIO(descriptor, "r+b")
    except BaseException:
        os.close(descriptor)
        raise


def typed_folder(text: object) -> Path | None:
    """Return the folder whose address the owner typed, or nothing.

    This is the only address that Veil ever takes as text. It allows no more than choosing by clicking: folders on
    drives of this computer that are not hidden. Shares of other computers are refused before anything looks at them,
    because Windows would send the user's password hash there.
    """
    if not isinstance(text, str):
        return None
    text = text.strip().strip('"').strip()
    if (
        not text
        or len(text) > MAX_PATH_LENGTH
        or any(ord(letter) < 32 or ord(letter) == 127 for letter in text)
    ):
        return None
    if text.startswith("~/"):
        text = f"{Path.home()}{text[1:]}"
    rest = text[2:] if os.name == "nt" and _DRIVE.match(text) else text if os.name != "nt" else ""
    separators = r"[/\\]" if os.name == "nt" else "/"
    if not re.match(f"{separators}(?!{separators})", rest) or (os.name == "nt" and ":" in rest):
        return None
    if not _is_visible(re.split(separators, rest)):
        return None
    try:
        path = Path(text).resolve(strict=True)
        # A link may lead somewhere else, so what it leads to is checked as well.
        if path.is_dir() and not str(path).startswith(("\\\\", "//")) and _is_visible(path.parts[1:]):
            return path
    except (OSError, RuntimeError, ValueError):
        pass
    return None


def _is_visible(parts: Iterable[str]) -> bool:
    return not any(part.startswith((".", "$")) for part in parts)


def usable_name(name: object) -> bool:
    """Check the name of a new file or folder. It must be a single visible part of a path."""
    return is_safe_relative(name) and not re.search(r"[/\\]", str(name)) and not str(name).startswith(".")


def folder_inside(root: Path, name: str) -> Path | None:
    """Return the folder ``name`` directly inside ``root``, and make it if needed.

    None if it is something else, such as a link to another place.
    """
    if not usable_name(name):
        return None
    real_root = root.resolve(strict=True)
    path = real_root / name
    path.mkdir(exist_ok=True)
    return path if path.resolve(strict=True) == path and path.is_dir() else None


def portable_name(name: object) -> bool:
    """Check the name of a new folder strictly: every system can have it, and it means the same everywhere."""
    return (
        usable_name(name)
        and isinstance(name, str)
        and len(name) <= MAX_FOLDER_NAME
        and not _NOT_IN_NAMES.search(name)
        and not _DEVICES.fullmatch(name)
        and name == name.strip()
        and not name.endswith(".")
    )


def folded(name: str) -> str:
    """Return the same text for names that some system takes for the same one, such as "Trip" and "trip"."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", name).casefold())


def exact_folder(root: Path, relative: str) -> Path | None:
    """Return the folder at ``relative`` in ``root``, if no part of the way below ``root`` is a link. For changes."""
    try:
        real_root = root.resolve(strict=True)
        if not relative:
            return real_root if real_root.is_dir() else None
    except (OSError, RuntimeError):
        return None
    found = resolve_inside(real_root, relative, folder=True)
    return found if found is not None and found == real_root / relative else None


def names_like(folder: Path, name: str) -> list[str]:
    """Return the names in ``folder`` that some system takes for ``name``."""
    wanted = folded(name)
    with os.scandir(folder) as entries:
        return [entry.name for entry in entries if folded(entry.name) == wanted]


def make_folder(root: Path, relative: str, name: str) -> Path | None:
    """Make a new folder inside of the folder at ``relative``, or return None if the name is taken.

    Another program can put a link in the way at any time. So the way is checked before and after. What came to be in
    another place is empty, and goes again.
    """
    parent = exact_folder(root, relative)
    if parent is None or not portable_name(name):
        raise OSError("not a folder for this")
    if names_like(parent, name):
        return None
    path = parent / name
    try:
        path.mkdir()
    except FileExistsError:
        return None
    if exact_folder(root, relative) != parent or exact_folder(parent, name) != path:
        path.rmdir()
        raise OSError("the folder changed in the meantime")
    if len(names_like(parent, name)) > 1:  # Somebody else made "trip" while Veil made "Trip".
        path.rmdir()
        return None
    return path


def new_file_flags() -> int:
    """Open a file for writing only if nothing has this name, not even a link."""
    return os.O_RDWR | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
