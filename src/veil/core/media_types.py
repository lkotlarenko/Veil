# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which files Veil shows, and as what type.

SVG is missing on purpose: it can contain scripts.
"""

from __future__ import annotations

from pathlib import PurePosixPath
from urllib.parse import urlsplit

EXTENSIONS = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
    ".avif": "image/avif",
    ".heic": "image/heic",
    ".heif": "image/heic",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mkv": "video/x-matroska",
    ".mov": "video/quicktime",
    ".m4v": "video/mp4",
    ".avi": "video/x-msvideo",
}
SAFE_TYPES = frozenset(EXTENSIONS.values())
_OTHER_NAMES = {
    "image/jpg": "image/jpeg",
    "image/pjpeg": "image/jpeg",
    "image/x-png": "image/png",
    "image/x-ms-bmp": "image/bmp",
    "video/x-m4v": "video/mp4",
}
# Some servers do not say what they send. Then the file extension decides.
_UNKNOWN = {"", "application/octet-stream", "binary/octet-stream"}


def type_for_name(name: str) -> str | None:
    return EXTENSIONS.get(PurePosixPath(name).suffix.lower())


def safe_media_type(content_type: str, url: str) -> str | None:
    """Return the type to show remote media as, or None if it must be refused."""
    value = content_type.split(";", 1)[0].strip().lower()
    value = _OTHER_NAMES.get(value, value)
    if value in SAFE_TYPES:
        return value
    return type_for_name(urlsplit(url).path) if value in _UNKNOWN else None
