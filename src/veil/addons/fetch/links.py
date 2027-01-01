# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finds links in a text, and asks servers what is behind them."""

from __future__ import annotations

import html
import mimetypes
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from email.message import Message
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import unquote, urlsplit

from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.zipping import safe_name
from veil.security.outbound import OutboundClient, OutboundError, page_address

MAX_TEXT = 2_000_000
MAX_LINKS = 500
MAX_LINK = 4000
# A file is wanted exactly as it is. Without this, servers may send a packed version of it.
HEADERS = {"User-Agent": "Veil", "Accept": "*/*", "Accept-Encoding": "identity"}
LOGIN = {401, 403}  # What servers say to strangers.
CHECKSUMS = {64: "sha256", 32: "md5"}
_LINK = re.compile(r"https?://[^\s<>\"'`\x00-\x1f\x7f]+", re.IGNORECASE)
_SUM = re.compile(r"(?<![0-9A-Za-z])(?:[0-9a-fA-F]{64}|[0-9a-fA-F]{32})(?![0-9A-Za-z])")
_RANGE = re.compile(r"bytes (\d{1,18})-(\d{1,18})/(\d{1,18}|\*)")
_PAIRS = {")": "(", "]": "[", "}": "{"}
_TYPES = mimetypes.MimeTypes()  # Without the lists of this computer, so that all systems do the same.


@dataclass(frozen=True)
class Link:
    url: str
    checksum: str = ""


def _trimmed(url: str) -> str:
    """Without the signs of the sentence around it. Closing brackets stay if the link has the opening one."""
    while url and (
        url[-1] in ".,;:!?*_" or (url[-1] in _PAIRS and url.count(url[-1]) > url.count(_PAIRS[url[-1]]))
    ):
        url = url[:-1]
    return url


def find_links(text: str) -> list[Link]:
    """All links of a text, each once. A line with one link and one checksum belongs together."""
    if len(text) > MAX_TEXT:
        raise Problem("This text is too long. Use a shorter one.", status=413)
    found: dict[str, Link] = {}
    for line in text.splitlines():
        urls = [_trimmed(html.unescape(match.group())) for match in _LINK.finditer(line)]
        sums = _SUM.findall(_LINK.sub(" ", line)) if len(urls) == 1 else []
        for url in urls:
            if len(url) <= MAX_LINK and len(url) > len("https://") and url not in found:
                found[url] = Link(url, sums[0].lower() if len(sums) == 1 else "")
                if len(found) > MAX_LINKS:
                    raise Problem(
                        t("There are more than {most} links in this text. Use fewer at once.", most=MAX_LINKS)
                    )
    return list(found.values())


def checked_link(value: object) -> str:
    """Refuse everything that is no usual web address. The outbound client checks where it really leads."""
    if not isinstance(value, str) or not 0 < len(value) <= MAX_LINK:
        raise Problem("This is not a link that Veil can load.")
    try:
        parts = page_address(value)
    except OutboundError as exc:
        raise Problem(str(exc)) from exc
    if parts.port != (443 if value.lower().startswith("https:") else 80):
        raise Problem("Only standard web addresses are allowed, without a port number.")
    return value


def checked_sum(value: object) -> str:
    """A SHA-256 or MD5 checksum, or an empty text."""
    text = re.sub(r"\s", "", value).lower() if isinstance(value, str) and len(value) < 200 else "?"
    text = text.removeprefix("sha256:").removeprefix("md5:")
    if text and (len(text) not in CHECKSUMS or not re.fullmatch(r"[0-9a-f]+", text)):
        raise Problem("This is not a SHA-256 or MD5 checksum. It has 64 or 32 signs from 0 to 9 and a to f.")
    return text


def checked_name(value: object) -> str:
    """A name for a file that works on every system."""
    name = safe_name(value if isinstance(value, str) else "", "").lstrip(".- ")
    if not name:
        raise Problem("Give the file a name.")
    return name


def content_range(headers: Message) -> tuple[int, int, int] | None:
    """The first byte, the byte after the last one and the size of the whole file, or None."""
    match = _RANGE.fullmatch((headers.get("Content-Range") or "").strip())
    if not match or match[3] == "*":
        return None
    first, last, size = int(match[1]), int(match[2]) + 1, int(match[3])
    return (first, last, size) if first < last <= size else None


def whole_size(headers: Message) -> int:
    """The size that an answer with the whole file announces, or -1."""
    text = (headers.get("Content-Length") or "").strip()
    return int(text) if re.fullmatch(r"\d{1,18}", text) else -1


def name_of(url: str, headers: Message) -> str:
    """What the server or the link calls the file."""
    name = headers.get_filename("") if headers.get("Content-Disposition") else ""
    if name:
        try:  # Many servers send the name as it is, and headers are read as Latin-1.
            name = name.encode("latin-1").decode("utf-8")
        except UnicodeError:
            pass
        name = re.split(r"[/\\]", name)[-1]
    else:
        name = unquote(urlsplit(url).path.rstrip("/").rpartition("/")[2], errors="replace")
    name = safe_name(name, "").lstrip(".- ")
    media_type = (headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
    if not PurePosixPath(name).suffix and media_type != "application/octet-stream":
        name = f"{name or t('Download')}{_TYPES.guess_extension(media_type) or ''}"
    if (headers.get("Content-Encoding") or "").strip().lower() == "gzip" and not name.lower().endswith(
        (".gz", ".tgz")
    ):
        name += ".gz"  # It was asked for as it is, so what arrives is a packed file.
    return name or t("Download")


def refusal(status: int) -> str:
    """What the answer of a server means for people."""
    if status in {401, 402, 403, 407}:
        return t("The server does not give out this file. You may have to log in on its website first.")
    if status in {404, 410}:
        return t("This file no longer exists.")
    if status == 429:
        return t("The server wants a break. Try again later.")
    if status >= 500:
        return t("The server has a problem. Try again later.")
    return t("The server does not send this file.")


def look_at(
    outbound: OutboundClient, url: str, more: Callable[[str], Mapping[str, str]] = lambda url: {}
) -> dict[str, Any]:
    """Ask for the first byte of a file. The answer tells its name and size, and whether it can be loaded in parts.

    ``login`` says that the site wants to know who asks, and ``named`` that the server itself gave the file its name.
    """
    found: dict[str, Any] = {
        "url": url,
        "name": "",
        "size": -1,
        "page": False,
        "error": "",
        "login": False,
        "named": False,
    }
    try:
        with outbound.open(checked_link(url), headers=lambda target: {**HEADERS, "Range": "bytes=0-0", **more(target)}, allow=lambda target: True,
                           max_bytes=1024**2, plain=True) as answer:  # fmt: skip
            found["name"] = name_of(answer.url, answer.headers)
            found["named"] = bool(answer.headers.get("Content-Disposition"))
            place = content_range(answer.headers)
            if answer.status == 206 and place:
                found["size"] = place[2]
            elif answer.status == 200:
                found["size"] = whole_size(answer.headers)
            elif answer.status != 416:
                found["error"] = refusal(answer.status)
                found["login"] = answer.status in LOGIN
            found["page"] = answer.media_type in {"text/html", "application/xhtml+xml"}
    except (OutboundError, Problem) as exc:
        found["error"] = str(exc)
    if not found["name"]:
        found["name"] = name_of(url, Message()) if not found["error"] else urlsplit(url).netloc[:100]
    return found
