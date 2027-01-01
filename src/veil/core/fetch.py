# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Downloads that only count if they are exactly the expected file."""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import Callable, Iterator
from pathlib import Path

from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.job import Job
from veil.security.outbound import OutboundClient, OutboundError

CHUNK = 1024 * 1024
HEADERS = {"User-Agent": "Veil"}

PAUSES = (2.0, 10.0, 30.0, 60.0)  # Seconds before a broken download goes on.
LATER = {408, 425, 429, 500, 502, 503, 504}


def fetch_small(
    outbound: OutboundClient, url: str, *, limit: int, allow: Callable[[str], bool]
) -> bytes | None:
    """Return a small file, or None if it does not exist."""
    try:
        with outbound.open(url, headers=HEADERS, allow=allow, max_bytes=limit) as response:
            if response.status == 404:
                return None
            if response.status != 200:
                raise Problem("The server is not available at the moment. Try again later.", status=502)
            parts = []
            while chunk := response.read(CHUNK):
                parts.append(chunk)
            return b"".join(parts)
    except OutboundError as exc:
        raise Problem(t("{exc} Check the internet connection and try again.", exc=exc), status=502) from exc


def fetch_exactly(job: Job, outbound: OutboundClient, url: str, target: Path, *, name: str, size: int, sha256: str | None,
                  allow: Callable[[str], bool], further: bool = False) -> Iterator[int]:  # fmt: skip
    """Write the file and compare it with what is expected. Yield the size of each part.

    If the connection breaks, it goes on where it stopped, a few times. Nothing may use ``target`` before this has ended
    without an error. With ``further``, it also goes on with what is there from an earlier try, and yields that first.
    ``sha256`` is only None if nobody could know it before. Then the size has to be enough.
    """
    digest, received = hashlib.sha256(), 0
    pauses = iter(PAUSES)
    with target.open("a+b" if further else "x+b") as file:
        file.seek(0)
        while chunk := file.read(CHUNK):
            job.check()
            digest.update(chunk)
            received += len(chunk)
            yield len(chunk)
        while received < size or not received:
            before = received
            try:
                for chunk in _rest(job, outbound, url, received, size, name, allow):
                    job.check(len(chunk))
                    digest.update(chunk)
                    received += len(chunk)
                    file.write(chunk)
                    yield len(chunk)
                job.check()
                break
            except OutboundError as exc:
                job.check()
                if received >= 1024**2 and received > before:
                    pauses = iter(PAUSES)  # It moves. Only a download that stands still is given up.
                pause = next(pauses, None) if received else None
                if pause is None:
                    raise Problem(_why(name, exc, received)) from exc
                job.pause(pause)
    if received != size or (sha256 is not None and not secrets.compare_digest(digest.hexdigest(), sha256)):
        target.unlink()
        raise Problem(
            t(
                "The download of {name} is not the expected file, so Veil deleted it. Please try again later.",
                name=name,
            )
        )


def _why(name: str, exc: OutboundError, received: int) -> str:
    if received:
        return t("The download of {name} was interrupted. Please try again.", name=name)
    return t(
        "{name} could not be downloaded. {exc} Check the internet connection and try again.",
        name=name,
        exc=exc,
    )


def _rest(job: Job, outbound: OutboundClient, url: str, start: int, size: int, name: str,
          allow: Callable[[str], bool]) -> Iterator[bytes]:  # fmt: skip
    """Yield the file from ``start`` on. A server that cannot do that sends everything again, and the beginning is left out."""
    headers = {**HEADERS, "Range": f"bytes={start}-"} if start else HEADERS
    response = outbound.open(
        url, headers=headers, allow=allow, max_bytes=size,
        idle_timeout=30.0, connect_deadline=30.0, total_timeout=job.handler.timeout,
    )  # fmt: skip
    withdraw = job.on_stop(response.abort)
    try:
        with response:
            if start and response.status == 206:
                if response.headers.get("Content-Range") != f"bytes {start}-{size - 1}/{size}":
                    raise OutboundError("The server sent another part than it was asked for.")
                start = 0
            elif start and response.status in LATER:
                raise OutboundError("The server is busy.")
            elif response.status != 200:
                raise Problem(t("{name} is not available at the moment. Try again later.", name=name))
            while chunk := response.read(CHUNK):
                skipped = min(start, len(chunk))
                start -= skipped
                if chunk := chunk[skipped:]:
                    yield chunk
                else:
                    job.check()
    finally:
        withdraw()
