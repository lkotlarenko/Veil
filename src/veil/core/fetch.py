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
from veil.core.jobs import Job
from veil.security.outbound import OutboundClient, OutboundError

CHUNK = 1024 * 1024
HEADERS = {"User-Agent": "Veil"}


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


def fetch_exactly(job: Job, outbound: OutboundClient, url: str, target: Path, *, name: str, size: int, sha256: str,
                  allow: Callable[[str], bool]) -> Iterator[int]:  # fmt: skip
    """Write the file and compare it with what is expected. Yield the size of each part.

    Nothing may use ``target`` before this has ended without an error.
    """
    digest, received = hashlib.sha256(), 0
    try:
        response = outbound.open(
            url, headers=HEADERS, allow=allow, max_bytes=size,
            idle_timeout=30.0, connect_deadline=30.0, total_timeout=job.handler.timeout,
        )  # fmt: skip
    except OutboundError as exc:
        raise Problem(
            t(
                "{name} could not be downloaded. {exc} Check the internet connection and try again.",
                name=name,
                exc=exc,
            )
        ) from exc
    withdraw = job.on_stop(response.abort)
    try:
        with response, target.open("xb") as file:
            if response.status != 200:
                raise Problem(t("{name} is not available at the moment. Try again later.", name=name))
            while chunk := response.read(CHUNK):
                job.check(len(chunk))
                digest.update(chunk)
                received += len(chunk)
                file.write(chunk)
                yield len(chunk)
            job.check()
    except OutboundError as exc:
        job.check()
        raise Problem(t("The download of {name} was interrupted. Please try again.", name=name)) from exc
    finally:
        withdraw()
    if received != size or not secrets.compare_digest(digest.hexdigest(), sha256):
        target.unlink()
        raise Problem(
            t(
                "The download of {name} is not the expected file, so Veil deleted it. Please try again later.",
                name=name,
            )
        )
