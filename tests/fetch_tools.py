# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fetches the real FFmpeg, yt-dlp, Deno, Tesseract, whisper.cpp and llama.cpp before the tests, in the same way as Veil does.

``python -m tests.fetch_tools FOLDER [ID...]`` with ``PYTHONPATH=src``. Tests that need them read the folder from
VEIL_TEST_TOOLS and are skipped without it. The tests themselves never use the internet.
"""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

from veil.core.binaries import Binaries
from veil.core.binary_catalog import PACKAGES
from veil.core.database import Database
from veil.core.events import EventBus
from veil.core.job import SUCCEEDED, UNFINISHED
from veil.core.jobs import MIGRATIONS, JobEngine
from veil.security.outbound import OutboundClient

# Of all languages and other parts, the tests only need these.
PARTS = {"tesseract-eng", "tesseract-por", "tesseract-jpn", "whisper-tiny", "llama-small", "speech-claude"}
PAUSES = (5, 20, 60, 120, 0)  # Seconds after each try. A server may be busy for some minutes.


def main(folder: Path, only: list[str]) -> int:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
        database = Database(Path(temporary) / "tools.db")
        database.migrate({"jobs": MIGRATIONS})
        jobs = JobEngine(database, EventBus(), Path(temporary) / "jobs")
        binaries = Binaries(folder.resolve(), OutboundClient(), jobs)
        failed = False
        offered = {item["id"]: item["unavailable"] for item in binaries.public({})}
        # GitHub keeps the folder between two runs, under a name that changes together with the catalogue.
        here = {item["id"] for item in binaries.public({}) if item["state"] == "own" and not item["outdated"]}
        for package in PACKAGES:
            if (package.part_of and package.id not in PARTS) or (only and package.id not in only):
                continue
            if package.id in here:
                print(f"{package.name} {package.version}: already there")
                continue
            if offered[package.id]:
                print(f"{package.name} {package.version}: {offered[package.id]}")
                continue
            started = time.monotonic()
            for pause in PAUSES:
                job = binaries.install([package.id])
                while (now := jobs.get(job.id)) and now.state in UNFINISHED:
                    time.sleep(0.1)
                if now and now.state == SUCCEEDED:
                    break
                time.sleep(pause)
            state = f"{now.state} {now.error}" if now else "lost"
            print(f"{package.name} {package.version}: {state} ({time.monotonic() - started:.0f} s)")
            failed |= not now or now.state != SUCCEEDED
        jobs.close()
        database.close()
        return int(failed)


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), sys.argv[2:]))
