# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads catalogs, pictures and files from the internet, always through security/outbound.py."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.filing import has_room
from veil.core.i18n import N, t
from veil.core.jobs import Job
from veil.core.media_types import picture_type
from veil.security.outbound import Headers, OutboundError, OutboundResponse
from veil.security.paths import new_file_flags

MAX_PICTURE = 32 * 1024**2
QUICK = 30.0
HEAD = 32
NO_SPACE = N("The computer with Veil does not have enough free disk space.")
BROWSER_CHECK = N(
    "This site wants to check your browser first. Veil does not get around such checks."
    " Open its web page in your browser, or try again later."
)


@dataclass(frozen=True)
class Answer:
    url: str  # After all redirects.
    media_type: str
    body: bytes


def is_browser_check(status: int, headers: Mapping[str, str]) -> bool:
    """Tell whether a site answered with a test for browsers instead of what was asked for."""
    if headers.get("cf-mitigated", "").lower() == "challenge":
        return True
    server = headers.get("server", "").lower()
    return status in {403, 503} and server in {"cloudflare", "ddos-guard"} and "text/html" in (
        headers.get("content-type", "").lower()
    )  # fmt: skip


def explain_status(status: int, headers: Mapping[str, str]) -> str:
    if is_browser_check(status, headers):
        return BROWSER_CHECK
    if status in {401, 407}:
        return t("The site asks for a name and a password, or the ones you gave are wrong.")
    if status == 403:
        return t("The site refused the request.")
    if status in {404, 410}:
        return t("The site does not have this any more.")
    if status == 429:
        return t("The site asks for a break. Please try again in a few minutes.")
    return t("The site could not answer (status {status}). Please try again later.", status=status)


class Fetcher:
    def __init__(self, context: AddonContext) -> None:
        self._context = context

    @contextmanager
    def open(self, url: str, headers: Headers, limit: int, job: Job | None,
             timeout: float = QUICK) -> Iterator[OutboundResponse]:  # fmt: skip
        """Open an address. Stopping the job ends the request at once."""
        try:
            with self._context.outbound.open(
                url, headers=headers, allow=lambda _url: True, max_bytes=limit, total_timeout=timeout
            ) as response:
                withdraw = job.on_stop(response.abort) if job else lambda: None
                try:
                    if not 200 <= response.status < 300:
                        known = {name.lower(): value for name, value in response.headers.items()}
                        raise Problem(explain_status(response.status, known), status=502)
                    yield response
                finally:
                    withdraw()
        except OutboundError as exc:
            if job:
                job.check()
            raise Problem(str(exc), status=502) from exc

    def read(self, url: str, headers: Headers, limit: int, job: Job | None = None) -> Answer:
        with self.open(url, headers, limit, job) as response:
            return Answer(response.url, response.media_type, response.read_decoded(limit))

    def save(self, url: str, headers: Headers, path: Path, limit: int, *, job: Job | None = None,
             timeout: float = QUICK, check: Callable[[bytes], bool] = lambda head: True) -> int:  # fmt: skip
        """Write a file as it is. ``check`` sees its first bytes. Return its size."""
        with self.open(url, headers, limit, job, timeout) as response:
            size, head = 0, b""
            with _new(path) as file:
                while chunk := response.read():
                    if len(head) < HEAD:
                        head += chunk[:HEAD]
                        if len(head) >= HEAD and not check(head):
                            break
                    size += len(chunk)
                    if job:
                        job.check(len(chunk))
                    file.write(chunk)
            if not size or not check(head):
                raise Problem("The site sent something else than expected.", status=502)
            return size

    def picture(self, url: str, headers: Headers, path: Path, job: Job | None = None) -> None:
        """Get a picture. Its first bytes decide, so a drawing with scripts (SVG) or a page is refused."""
        if not has_room(path.parent):
            raise Problem(NO_SPACE, status=507)
        self.save(url, headers, path, MAX_PICTURE, job=job, check=lambda head: bool(picture_type(head)))


def _new(path: Path) -> IO[bytes]:
    import os

    path.unlink(missing_ok=True)
    return os.fdopen(os.open(path, new_file_flags(), 0o600), "wb")
