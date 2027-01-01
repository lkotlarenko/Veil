# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gets original files from a source, into a ZIP or into a folder of the user."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import IO, Any, TypeVar

from veil.addons.booru.client import SourceClient
from veil.addons.booru.definition import NoSuchFile, SourceError
from veil.core.batch import Batch
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.filing import clean_up, has_room, save_new
from veil.core.i18n import t
from veil.core.job import Job
from veil.core.media_types import EXTENSIONS, ending_for, looks_like_media
from veil.core.zipping import ZipExport, safe_name
from veil.security.outbound import OutboundError
from veil.security.paths import folder_inside

WORKERS = 5
ATTEMPTS = 3
T = TypeVar("T")
Fill = Callable[[IO[bytes]], None]


def fetch(batch: Batch, client: SourceClient, url: str, store: Callable[[str, Fill], T]) -> T:
    """Open a file and hand ``store`` its ending and a function that writes it. Repeat what breaks off."""
    job = batch.job
    for attempt in range(1, ATTEMPTS + 1):
        job.check()
        written = 0
        try:
            response, address = client.open_file(url)

            def fill(output: IO[bytes], read: Callable[[int], bytes] = response.read) -> None:
                nonlocal written
                try:
                    batch.copy(read, output)
                finally:
                    written = output.tell()

            with response:
                withdraw = job.on_stop(response.abort)
                try:
                    return store(ending_for(address, response.media_type), fill)
                finally:
                    withdraw()
        except (SourceError, OutboundError) as exc:
            job.check()
            job.forget_bytes(written)
            if attempt == ATTEMPTS or isinstance(exc, NoSuchFile):
                raise Problem(str(exc)) from exc
            job.pause(0.45 * attempt)
    raise AssertionError("every attempt returns or raises")


def to_zip(client: SourceClient, job: Job, name: str, items: Sequence[Sequence[str]]) -> dict[str, Any]:
    export = ZipExport(job, name)

    def download(url: str, target: Path) -> str:
        def store(ending: str, fill: Fill) -> str:
            with target.open("wb") as output:
                fill(output)
            return ending

        return fetch(export, client, url, store)

    return export.add_downloads(
        [(item, lambda target, url=url: download(url, target)) for item, url in items], WORKERS
    )


def to_folder(context: AddonContext, client: SourceClient, job: Job, path: str,
              items: Sequence[Sequence[str]], inside: Sequence[str] = (), known: Callable[[Path, str], bool] | None = None,
              after: Callable[[Path, str], None] | None = None) -> dict[str, Any]:  # fmt: skip
    """Save files into a folder of their source, or into the folders ``inside``. Files that are there already are not loaded again.

    ``known`` finds such a file in another way than by its name, and ``after`` is called for every file that is there now.
    """
    folder = next((shared for shared in context.shared.all() if str(shared.path) == path), None)
    if folder is None:
        raise Problem("This folder is not available any more. Please choose it again.")
    try:
        target: Path | None = folder.path
        for part in inside or [safe_name(client.definition.alias, client.source_id)]:
            target = folder_inside(target, part) if target else None
    except OSError:
        target = None
    if target is None:
        raise Problem(t("Veil cannot write into “{name}”. Choose another folder.", name=folder.name))
    clean_up(target)
    batch = Batch(job)
    saved: list[Path] = []
    present: list[str] = []

    def keep(name: str, url: str) -> None:
        if (
            known(target, name)
            if known
            else any((target / f"{name}{ending}").exists() for ending in EXTENSIONS)
        ):
            present.append(name)
            return
        if not has_room(target):
            job.stop("There is not enough free space for this folder.")
        job.check()

        def store(ending: str, fill: Fill) -> None:
            new = save_new(target, f"{name}{ending}", fill, looks_like_media)
            if new:
                saved.append(target / f"{name}{ending}")
            else:
                present.append(name)

        fetch(batch, client, url, store)
        if after:
            after(target, name)

    try:
        batch.run_all([(name, lambda name=name, url=url: keep(name, url)) for name, url in items], WORKERS)
    finally:
        context.shared.added(folder, saved)
    if batch.failed == len(items):
        raise Problem(
            batch.failures[0]["error"] if batch.failed == 1 else "None of the files could be saved."
        )
    return {"saved": len(saved), "present": len(present), "folder": folder.name, **batch.result()}
