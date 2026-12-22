# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fetches the real FFmpeg, yt-dlp and Deno before the tests, in the same way as Veil does.

``python -m tests.fetch_tools FOLDER`` with ``PYTHONPATH=src``. Tests that need them read the folder from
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
from veil.core.jobs import MIGRATIONS, SUCCEEDED, UNFINISHED, JobEngine
from veil.security.outbound import OutboundClient


def main(folder: Path) -> int:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
        database = Database(Path(temporary) / "tools.db")
        database.migrate({"jobs": MIGRATIONS})
        jobs = JobEngine(database, EventBus(), Path(temporary) / "jobs")
        binaries = Binaries(folder.resolve(), OutboundClient(), jobs)
        failed = False
        for package in PACKAGES:
            started = time.monotonic()
            job = binaries.install([package.id])
            while (now := jobs.get(job.id)) and now.state in UNFINISHED:
                time.sleep(0.1)
            state = f"{now.state} {now.error}" if now else "lost"
            print(f"{package.name} {package.version}: {state} ({time.monotonic() - started:.0f} s)")
            failed |= not now or now.state != SUCCEEDED
        jobs.close()
        database.close()
        return int(failed)


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
