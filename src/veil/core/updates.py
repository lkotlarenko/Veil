# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""New versions of Veil: look for them, fetch them, and hand them to the launcher.

Nothing here can start a new version. After all checks, it lies complete in its own folder, and the
launcher tries it at the next start. See security/updates.py for what makes an update genuine.
"""

from __future__ import annotations

import json
import secrets
import shutil
import sys
import threading
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from veil import __version__
from veil.core.errors import Problem
from veil.core.i18n import language, t
from veil.core.job import DISK_RESERVE, UNFINISHED, Job, JobHandler
from veil.core.jobs import JobEngine
from veil.core.process import ProcessError, run
from veil.core.this_computer import this_computer
from veil.core.versions import PROGRAM, PROTOCOL, WARM_UP, Versions
from veil.security.files import private_folder
from veil.security.outbound import OutboundClient
from veil.security.trusted_keys import RELEASES, TRUSTED_KEYS, TrustedKey
from veil.security.unpack import unpack_zip
from veil.security.updates import (
    MAX_MANIFEST,
    MAX_SIGNATURE,
    Manifest,
    newest_release,
    notes_in,
    only,
    read_manifest,
    read_notes,
    require_newer,
    version_numbers,
)

OWNER, KIND = "veil", "update"
NEWEST = "https://github.com/lkotlarenko/Veil/releases/latest/download/veil-release.json"
UNPACKED_FACTOR = 5
FIRST_USE = 300.0  # Seconds in which the system may check the files of a new version.
WHATS_NEW = Path(__file__).parents[1] / "whats_new.json"
WINDOWS = sys.platform == "win32"
PAUSE = 10.0  # Between two requests, however often somebody clicks.
FIRST_LOOK, DAY = 60.0, 24 * 3600.0


class Updates:
    """``versions`` is None if Veil was not installed by an installer. Then it can only look."""

    def __init__(
        self,
        versions: Versions | None,
        outbound: OutboundClient,
        jobs: JobEngine,
        changed: Callable[[], None] = lambda: None,
        *,
        version: str = __version__,
        keys: Mapping[str, TrustedKey] = TRUSTED_KEYS,
        computer: str = "",
        protocol: int = PROTOCOL,
    ) -> None:
        self._versions = versions
        self._outbound = outbound
        self._jobs = jobs
        self._changed = changed
        self._version = version
        self._keys = keys
        self._computer = computer or this_computer()
        self._protocol = protocol
        self._lock = threading.Lock()
        self._found: Manifest | None = None
        self._looked = 0.0
        self._last_try = -PAUSE
        self._timer: threading.Timer | None = None
        self._closed = False
        jobs.register(OWNER, {KIND: JobHandler(run=self._install, keep=3600.0, max_bytes=4 * 1024**3)})

    # --- For the page and the tray ---

    def public(self) -> dict[str, Any]:
        state = self._versions.load() if self._versions else None
        found = self._found
        file = found.files.get(self._computer) if found else None
        if state and state.pending:
            kind, newest = "ready", state.pending
        elif found is None:
            kind, newest = "current" if self._looked else "unknown", ""
        elif state is None or file is None or found.launcher > self._protocol:
            kind, newest = "installer", found.version
        else:
            kind, newest = "available", found.version
        running = [
            job.id
            for job in self._jobs.all()
            if (job.addon, job.kind) == (OWNER, KIND) and job.state in UNFINISHED
        ]
        return {
            "version": self._version, "state": kind, "newest": newest, "size": file.size if file else 0,
            "looked_at": self._looked, "job": running[0] if running else "", "installed": state is not None,
            "failed_before": bool(state and newest in state.failed_versions), "notice": state.notice if state else {},
            "news": notes_in(found.notes, language()) if found and found.version == newest else [],
        }  # fmt: skip

    def waiting(self) -> str:
        """Return the newer version that this computer could have, or an empty text."""
        now = self.public()
        return str(now["newest"]) if now["state"] in {"available", "installer", "ready"} else ""

    def own_news(self) -> list[str]:
        """What is new in the version that is running."""
        try:
            written = json.loads(WHATS_NEW.read_text(encoding="utf-8"))
            return notes_in(read_notes(written["notes"]), language())
        except (OSError, ValueError, KeyError):
            return []

    def dismiss_notice(self) -> None:
        if self._versions:
            state = self._versions.load()
            state.notice = {}
            self._versions.save(state)
            self._changed()

    # --- Looking ---

    def look(self) -> None:
        """Ask GitHub for the newest version. Raises Problem if the answer cannot be trusted."""
        from veil.core.fetch import fetch_small

        with self._lock:
            wait = self._last_try + PAUSE - time.monotonic()
            if wait > 0 and self._looked:
                return
            self._last_try = time.monotonic()

            proof = f"{NEWEST}.sig"
            data = fetch_small(self._outbound, NEWEST, limit=MAX_MANIFEST, allow=newest_release(NEWEST))
            signature = fetch_small(self._outbound, proof, limit=MAX_SIGNATURE, allow=newest_release(proof))
            if data is None or signature is None:
                raise Problem(
                    "There is no information about new versions at the moment. Try again later.", status=502
                )
            manifest = read_manifest(data, signature, RELEASES, self._keys, now=datetime.now(UTC))
            known = self._versions.load().sequence if self._versions else 0
            newer = version_numbers(manifest.version) > version_numbers(self._version)
            if newer:
                require_newer(manifest, self._version, known)
            self._found = manifest if newer else None
            self._looked = time.time()
        self._changed()

    def look_regularly(self, enabled: bool) -> None:
        """Look once a day, if the owner wants that."""
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
        if enabled:
            self._plan(FIRST_LOOK)

    def _plan(self, seconds: float) -> None:
        with self._lock:
            if self._closed:
                return
            self._timer = threading.Timer(seconds, self._look_quietly)
            self._timer.daemon = True
            self._timer.start()

    def _look_quietly(self) -> None:
        try:
            self.look()
        except Problem:
            pass  # Nobody asked, so nobody is bothered. The next day may be better.
        self._plan(DAY)

    # --- Installing ---

    def install(self) -> Job:
        """Fetch the new version in the background. Only the owner starts this, with a click."""
        if self._versions is None:
            raise Problem(
                "This copy of Veil was not installed with an installer, so it cannot update itself."
            )
        found = self._found
        if self.public()["state"] != "available" or found is None:
            raise Problem("Look for a new version first.")
        with self._lock:
            for job in self._jobs.all():
                if (job.addon, job.kind) == (OWNER, KIND) and job.state in UNFINISHED:
                    return job  # A second click changes nothing.
            return self._jobs.submit(
                OWNER, KIND, {}, title=t("Getting Veil {version}", version=found.version)
            )

    def _install(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        from veil.core.fetch import fetch_exactly

        manifest, versions = self._found, self._versions
        if manifest is None or versions is None:
            raise Problem("Look for a new version first.")
        file = manifest.files[self._computer]
        self.clean_up()
        home = private_folder(versions.home)
        if shutil.disk_usage(home).free < DISK_RESERVE + file.size * (UNPACKED_FACTOR + 1):
            raise Problem("There is not enough free disk space for the new version.")
        archive, received = job.folder / file.name, 0
        for count in fetch_exactly(
            job, self._outbound, file.url, archive, name=t("Veil {version}", version=manifest.version), size=file.size,
            sha256=file.sha256, allow=only(file.url),
        ):  # fmt: skip
            received += count
            job.progress(part=received / file.size * 0.8)
        new = home / f".new-{secrets.token_hex(8)}"
        try:
            unpack_zip(archive, new, job.check)
            archive.unlink()
            job.progress(part=0.85)
            self._warm_up(job, new / PROGRAM)
            job.progress(part=0.95)
            job.check()
            versions.install(new, manifest.version, manifest.sequence)
        except ValueError as exc:
            if isinstance(exc, Problem):
                raise
            raise Problem("The new version is not complete, so Veil did not install it.") from exc
        finally:
            shutil.rmtree(new, ignore_errors=True)
        self._changed()
        return {"version": manifest.version}

    @staticmethod
    def _warm_up(job: Job, program: Path) -> None:
        """Let the system check the new files while the old version still runs.

        macOS does this on the first use, for up to a minute. Whether the new version works is
        only decided by the launcher, so the result does not matter here. Windows is quick, and a
        damaged program would show a message there and wait for a click.
        """
        if WINDOWS:
            return
        withdraw: list[Callable[[], None]] = []
        try:
            run(
                program, [WARM_UP], timeout=FIRST_USE, folder=job.folder,
                on_start=lambda process: withdraw.append(job.on_stop(process.stop)),
            )  # fmt: skip
        except (OSError, ProcessError):
            pass
        finally:
            for action in withdraw:
                action()

    def clean_up(self) -> None:
        """Remove what an interrupted update left behind."""
        if self._versions and self._versions.home.is_dir():
            for path in self._versions.home.glob(".new-*"):
                shutil.rmtree(path, ignore_errors=True)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            if self._timer is not None:
                self._timer.cancel()
