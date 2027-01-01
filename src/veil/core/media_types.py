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
    ".apng": "image/png",  # Every PNG can move. Browsers find out themselves.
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
# Sound is only shown when somebody looks for it, and never taken from online sources.
AUDIO = {
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
    ".opus": "audio/ogg",
}
KINDS = ("image", "video", "audio")
# Plain text is no media. The Gallery never shows it, and browsers only ever get it as a download or as JSON.
TEXT = {
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".opml": "text/x-opml",
    ".csv": "text/csv",
    ".tsv": "text/tab-separated-values",
    ".json": "application/json",
    ".log": "text/plain",
}
# Packages with cards to learn. Only an addon that says so ever opens one.
DECKS = (".apkg", ".colpkg")
# Pictures that can be the page of a comic.
PAGES = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".bmp", ".heic", ".heif")
# Comics and books. A plain .zip can be anything, so only folders of comics are searched for those.
BOOKS = (".cbz", ".pdf")
# Books that are mostly text, in formats of other reading programs.
EBOOKS = (".epub", ".fb2", ".mobi", ".azw", ".azw3", ".prc")
# Web pages can contain scripts, so addons by other people never make them.
WEB_PAGES = (".html", ".htm")
# Texts of other writing programs. Only an addon with a locked-in helper opens them.
DOCUMENTS = (".docx", ".odt", *WEB_PAGES)
# Tables of other programs, see core/sheets. Tables with separated values are text.
TABLES = (".xlsx",)
# Programs and settings as people write them. Veil only ever reads them as text, and never runs them.
CODE = (
    ".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".css", ".scss", ".java", ".kt", ".c", ".h", ".cpp", ".hpp", ".cs", ".go", ".rs",
    ".rb", ".php", ".swift", ".lua", ".pl", ".r", ".dart", ".sh", ".fish", ".ps1", ".bat", ".sql", ".yaml", ".yml", ".toml", ".ini",
    ".conf", ".tex", ".vue", ".svelte", ".diff", ".patch",
)  # fmt: skip
BACKUPS = (".aib",)
# What is said in a video. A page only gets plain text from these, see core/subtitles.py.
SUBTITLES = (".srt", ".vtt", ".ass", ".ssa")
CALENDARS = (".ics", ".ical")
# What a phone or another program saves about itself, as a whole. Only an addon with a locked-in helper opens them.
EXPORTS = (".xml", ".zip")
# Programs for an addon that only runs them locked in.
EXTENSION_FILES = (".aix",)
# Addons by other people, see core/community.
ADDON = "addon"
ADDON_FILES = (".veiladdon",)
FILE_KINDS = (
    *KINDS,
    "text",
    "deck",
    "book",
    "ebook",
    "document",
    "table",
    "backup",
    "extension",
    "subtitle",
    "calendar",
    "export",
    "code",
)
_OTHER_NAMES = {
    "image/jpg": "image/jpeg",
    "image/pjpeg": "image/jpeg",
    "image/x-png": "image/png",
    "image/x-ms-bmp": "image/bmp",
    "video/x-m4v": "video/mp4",
}
# Some servers do not say what they send. Then the file extension decides.
_UNKNOWN = {"", "application/octet-stream", "binary/octet-stream"}


def picture_type(head: bytes) -> str:
    """Return the type of a picture that its first bytes show, or nothing. Browsers can open all of these."""
    for start, name in (
        (b"\x89PNG\r\n\x1a\n", "image/png"),
        (b"\xff\xd8\xff", "image/jpeg"),
        (b"GIF87a", "image/gif"),
        (b"GIF89a", "image/gif"),
    ):
        if head.startswith(start):
            return name
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head[4:8] == b"ftyp" and head[8:12] in {b"avif", b"avis"}:
        return "image/avif"
    if head[:2] == b"BM" and head[6:10] == b"\0\0\0\0":
        return "image/bmp"
    return ""


def looks_like_media(head: bytes) -> bool:
    """Tell from its first bytes whether a file can be a picture or video, whatever its name says."""
    return (
        head.startswith(
            (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"GIF87a", b"GIF89a", b"BM", b"\x1aE\xdf\xa3")
        )
        or (head[:4] == b"RIFF" and head[8:12] in {b"WEBP", b"AVI "})
        or head[4:8] in {b"ftyp", b"moov", b"mdat", b"wide", b"free"}
    )


def ending_for(url: str, media_type: str) -> str:
    """Return the ending for a file from the internet. Its type decides if its address has none."""
    ending = PurePosixPath(urlsplit(url).path).suffix.lower()
    fitting = (name for name, value in EXTENSIONS.items() if value == safe_media_type(media_type, url))
    return ending if ending in EXTENSIONS else next(fitting, "")


def is_page(name: str) -> bool:
    """Tell whether a file can be a page. Hidden files and leftovers of macOS are none."""
    path = PurePosixPath(name)
    return path.suffix.lower() in PAGES and not any(part.startswith((".", "__MACOSX")) for part in path.parts)


def type_for_name(name: str) -> str | None:
    return EXTENSIONS.get(PurePosixPath(name).suffix.lower())


def local_type(name: str) -> str | None:
    """Return the type of a file on this computer, also for sound."""
    return type_for_name(name) or AUDIO.get(PurePosixPath(name).suffix.lower())


def kind_of(name: str) -> str | None:
    """Return one of ``FILE_KINDS``."""
    ending = PurePosixPath(name).suffix.lower()
    if name.lower().endswith(".fb2.zip"):  # These books are often packed.
        return "ebook"
    if ending in TEXT:
        return "text"
    if ending in DECKS:
        return "deck"
    if ending in BOOKS:
        return "book"
    if ending in EBOOKS:
        return "ebook"
    if ending in DOCUMENTS:
        return "document"
    if ending in TABLES:
        return "table"
    if ending in BACKUPS:
        return "backup"
    if ending in EXTENSION_FILES:
        return "extension"
    if ending in ADDON_FILES:
        return ADDON
    if ending in SUBTITLES:
        return "subtitle"
    if ending in CALENDARS:
        return "calendar"
    if ending in EXPORTS:
        return "export"
    if ending in CODE:
        return "code"
    mime = local_type(name)
    return mime.partition("/")[0] if mime else None


def safe_media_type(content_type: str, url: str) -> str | None:
    """Return the type to show remote media as, or None if it must be refused."""
    value = content_type.split(";", 1)[0].strip().lower()
    value = _OTHER_NAMES.get(value, value)
    if value in SAFE_TYPES:
        return value
    return type_for_name(urlsplit(url).path) if value in _UNKNOWN else None
