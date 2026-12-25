# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The language of this computer, for what Veil says before anybody opened a page: the menu of its icon and short messages."""

from __future__ import annotations

import os
import sys
from functools import cache

from veil.core.i18n import ENGLISH, choose

_MAC_TEXTS = "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
_UTF8 = 0x08000100
_LONGEST = 100


@cache
def system_language() -> str:
    """Return the language of Veil that fits best. It stays the same until Veil starts again."""
    try:
        if sys.platform == "win32":
            wishes = _of_windows()
        elif sys.platform == "darwin":
            wishes = _of_mac()
        else:
            wishes = of_environment()
    except (OSError, AttributeError, ValueError):
        return ENGLISH  # Then Veil is only not understood as well.
    return choose(",".join(wishes))


def of_environment() -> list[str]:
    """What a desktop of Linux says, such as ``pt_BR.UTF-8``."""
    said = next((os.environ[name] for name in ("LC_ALL", "LC_MESSAGES", "LANG") if os.environ.get(name)), "")
    first = said.split(".")[0].split("@")[0]
    if first in {"", "C", "POSIX"}:
        return []
    # A list of wishes, which only counts if the system speaks a language at all.
    more = [name for name in os.environ.get("LANGUAGE", "").split(":") if name]
    return [name.split(".")[0].replace("_", "-") for name in (*more, first)]


def _of_windows() -> list[str]:
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    count, size, by_name = wintypes.ULONG(), wintypes.ULONG(), 0x8
    ask = ctypes.windll.kernel32.GetUserPreferredUILanguages
    if not ask(by_name, ctypes.byref(count), None, ctypes.byref(size)) or not size.value:
        return []
    names = ctypes.create_unicode_buffer(size.value)
    if not ask(by_name, ctypes.byref(count), names, ctypes.byref(size)):
        return []
    return [name for name in "".join(names[: size.value]).split("\0") if name]


def _of_mac() -> list[str]:
    import ctypes

    texts = ctypes.CDLL(_MAC_TEXTS)
    texts.CFLocaleCopyPreferredLanguages.restype = ctypes.c_void_p
    texts.CFArrayGetCount.argtypes, texts.CFArrayGetCount.restype = [ctypes.c_void_p], ctypes.c_long
    texts.CFArrayGetValueAtIndex.argtypes = [ctypes.c_void_p, ctypes.c_long]
    texts.CFArrayGetValueAtIndex.restype = ctypes.c_void_p
    texts.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
    texts.CFStringGetCString.restype = ctypes.c_bool
    texts.CFRelease.argtypes, texts.CFRelease.restype = [ctypes.c_void_p], None
    found: list[str] = []
    if not (wishes := texts.CFLocaleCopyPreferredLanguages()):
        return found
    try:
        for index in range(min(texts.CFArrayGetCount(wishes), 20)):
            name = ctypes.create_string_buffer(_LONGEST)
            if texts.CFStringGetCString(texts.CFArrayGetValueAtIndex(wishes, index), name, _LONGEST, _UTF8):
                found.append(name.value.decode("utf-8", "replace"))
    finally:
        texts.CFRelease(wishes)
    return found
