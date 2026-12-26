# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pictures and videos from the web: saved into a folder, or kept as a link that Veil opens itself.

The browser never contacts these sites. Only public HTTPS addresses are used, every redirect is checked
again, and only known pictures and videos pass. A page or an SVG is refused, whatever it calls itself.
"""

from __future__ import annotations

import re
import secrets
import time
import urllib.parse
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import IO, Any

from veil.addons.gallery.changes import MAX_NUMBER, numbered
from veil.addons.gallery.disk import INSERT
from veil.addons.gallery.index import MediaIndex
from veil.addons.gallery.tables import WEB
from veil.core.batch import MAX_FILE_BYTES, Batch
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.filing import has_room, save_new
from veil.core.i18n import N, number_text, t
from veil.core.job import Job
from veil.core.media_types import ending_for, looks_like_media, safe_media_type
from veil.core.naming import natural
from veil.core.routes import StreamReply
from veil.core.zipping import safe_name
from veil.security.outbound import OutboundError, OutboundResponse

MAX_ADDRESSES = 50
MAX_LINKS = 5000
MAX_ADDRESS = 4000
MAX_PICTURE = 32 * 1024 * 1024  # For the small picture of a link.
WORKERS = 3
SAVE_TIME = 3600.0
_CONTENT_RANGE = re.compile(r"bytes (\d+-\d+|\*)/(\d+|\*)")
_RANGE = re.compile(r"bytes=\d*-\d*")
NO_MEDIA = N(
    "This address does not lead to a picture or video. Open the picture itself, and copy its address."
)


def check_addresses(value: object) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise Problem("Paste the address of a picture or video.")
    addresses = list(dict.fromkeys(item.strip() for item in value if item.strip()))
    if not 1 <= len(addresses) <= MAX_ADDRESSES:
        raise Problem(t("Paste between 1 and {most} addresses.", most=MAX_ADDRESSES))
    for address in addresses:
        try:
            parts = urllib.parse.urlsplit(address)
            good = (
                parts.scheme == "https"
                and bool(parts.hostname)
                and address.isprintable()
                and " " not in address
            )
        except ValueError:
            good = False
        if not good or len(address) > MAX_ADDRESS:
            raise Problem("Veil only opens addresses that begin with https://. One of these is different.")
    return addresses


def name_for(url: str, media_type: str) -> str:
    """Make a file name from an address. The type decides about the ending."""
    path = PurePosixPath(urllib.parse.unquote(urllib.parse.urlsplit(url).path))
    ending = ending_for(url, media_type)
    stem = path.stem if path.suffix.lower() == ending else path.name
    return f"{safe_name(stem, 'picture').lstrip('.- ')[:120] or 'picture'}{ending}"


class Links:
    def __init__(self, context: AddonContext, index: MediaIndex) -> None:
        self._context = context
        self._database = context.database
        self._index = index

    def _open(
        self, url: str, *, limit: int, timeout: float, byte_range: str = ""
    ) -> tuple[OutboundResponse, str]:
        """Open an address and return the answer with its checked type."""
        headers = {"User-Agent": "Veil", "Accept": "image/*,video/*", "Accept-Encoding": "identity"}
        if byte_range and _RANGE.fullmatch(byte_range):
            headers["Range"] = byte_range
        try:
            response = self._context.outbound.open(
                url, headers=headers, allow=lambda address: True, max_bytes=limit, total_timeout=timeout
            )
        except OutboundError as exc:
            raise Problem(str(exc), status=502) from exc
        kind = safe_media_type(response.media_type, response.url)
        packed = (response.headers.get("Content-Encoding") or "identity").strip().lower() != "identity"
        if response.status not in {200, 206} or kind is None or packed:
            gone = response.status not in {200, 206}
            response.close()
            raise Problem(
                "The site does not give out this file." if gone else NO_MEDIA, status=502 if gone else 400
            )
        return response, kind

    # --- Links ---

    def add(self, url: str) -> int:
        """Keep an address after looking at the beginning of its file."""
        if self._database.read("SELECT COUNT(*) AS n FROM gallery_links")[0]["n"] >= MAX_LINKS:
            raise Problem(t("The Gallery can keep up to {most} links.", most=number_text(MAX_LINKS)))
        known = self._database.read(
            "SELECT m.id FROM gallery_links l JOIN gallery_media m ON m.folder = ? AND m.relative = l.relative"
            " WHERE l.url = ?", WEB, url,
        )  # fmt: skip
        if known:
            return int(known[0]["id"])
        response, kind = self._open(url, limit=MAX_FILE_BYTES, timeout=20.0)
        with response:
            try:
                head = response.read(64)
            except OutboundError as exc:
                raise Problem(str(exc), status=502) from exc
            length = response.headers.get("Content-Length") or ""
        if not looks_like_media(head):
            raise Problem(NO_MEDIA)
        host = urllib.parse.urlsplit(url).hostname or "web"
        name, token = name_for(url, kind), secrets.token_hex(8)
        relative, directory = f"{host}/{token}/{name}", host
        size = int(length) if length.isdigit() and len(length) < 15 else 0
        with self._database.transaction():
            self._database.write("INSERT INTO gallery_links VALUES (?, ?)", relative, url)
            self._database.write(
                INSERT,
                WEB,
                relative,
                directory,
                natural(name),
                f"{host}/{name}".casefold(),
                kind,
                size,
                time.time(),
            )
            return int(
                self._database.read(
                    "SELECT id FROM gallery_media WHERE folder = ? AND relative = ?", WEB, relative
                )[0]["id"]
            )

    def address(self, media_id: object) -> str:
        rows = self._database.read(
            "SELECT l.url FROM gallery_media m JOIN gallery_links l ON l.relative = m.relative"
            " WHERE m.folder = ? AND m.id = ?", WEB, media_id,
        )  # fmt: skip
        if not rows:
            raise Problem("This link no longer exists.", status=404)
        return str(rows[0]["url"])

    def show(self, media_id: str, byte_range: str) -> StreamReply:
        """Pass a picture or video on while it arrives."""
        response, kind = self._open(
            self.address(media_id), limit=MAX_FILE_BYTES, timeout=SAVE_TIME, byte_range=byte_range
        )
        length = response.headers.get("Content-Length") or ""
        content_range = response.headers.get("Content-Range") or ""
        return StreamReply(
            status=response.status, media_type=kind, read=response.read, close=response.close, abort=response.abort,
            length=int(length) if length.isdigit() and len(length) < 16 else None,
            content_range=content_range if _CONTENT_RANGE.fullmatch(content_range) else "",
            ranges=bool(byte_range) and response.status == 206,
        )  # fmt: skip

    def fetch_picture(self, media_id: str, target: Path) -> None:
        """Write a picture into the cache, so that a small one can be made of it."""
        response, _kind = self._open(self.address(media_id), limit=MAX_PICTURE, timeout=30.0)
        try:
            with response, target.open("xb") as output:
                while chunk := response.read(1024 * 1024):
                    output.write(chunk)
        except OutboundError as exc:
            raise Problem(str(exc), status=502) from exc

    # --- Saving ---

    def run(
        self, job: Job, params: dict[str, Any], target: Path, saved: Callable[[list[Path]], None]
    ) -> dict[str, Any]:
        """Download files into a checked folder of the user."""
        batch = Batch(job)
        files: list[Path] = []

        def one(url: str) -> None:
            if not has_room(target):
                job.stop("There is not enough free space for this folder.")
            job.check()
            response, kind = self._open(url, limit=MAX_FILE_BYTES, timeout=SAVE_TIME)
            withdraw = job.on_stop(response.abort)
            taken: list[Path] = []

            def fill(output: IO[bytes]) -> None:
                size = 0

                def read(count: int) -> bytes:
                    nonlocal size
                    data = response.read(count)
                    size += len(data)
                    if size // (64 * 1024 * 1024) != (size - len(data)) // (
                        64 * 1024 * 1024
                    ) and not has_room(target):
                        raise Problem("There is not enough free space for this folder.")
                    return data

                batch.copy(read, output)

            try:
                with response:
                    name = name_for(url, kind)
                    for number in range(1, MAX_NUMBER + 1):
                        candidate = numbered(name, number)
                        if (target / candidate).exists():
                            continue
                        if not save_new(target, candidate, fill, looks_like_media, NO_MEDIA):
                            raise Problem("There is a file with this name already. Try again.")
                        taken.append(target / candidate)
                        break
                    else:
                        raise Problem("There are too many files with this name in the folder.")
            except OutboundError as exc:
                job.check()
                raise Problem(str(exc)) from exc
            finally:
                withdraw()
            files.extend(taken)

        try:
            batch.run_all(
                [
                    (urllib.parse.urlsplit(url).hostname or url, lambda url=url: one(url))
                    for url in params["urls"]
                ],
                WORKERS,
            )
        finally:
            saved(files)
        if batch.failed == len(params["urls"]):
            raise Problem(
                batch.failures[0]["error"] if batch.failed == 1 else "None of the files could be saved."
            )
        return {"saved": len(files), **batch.result()}
