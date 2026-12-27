# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tries an installed Veil from its first start to its removal. The workflow for releases runs this.

``python -m tests.installed LAUNCHER UPDATE [--uninstall] [--network] [--voice=FILE]``. UPDATE is the update file of a later
version. The voice says something with the word “left”, and Veil fetches its helper programs to write it down.
``--network`` opens Veil to other devices for a moment.
scripts/build_later.py makes one.
The installed copy stays exactly as it will be published: this program plays GitHub, signs the
updates with a key that exists only while it runs, and leaves the exchange of the versions to the
installed launcher. All data is in a temporary folder.
"""

from __future__ import annotations

import http.client
import io
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any

from tests.comics import cbz, pdf
from tests.helpers import PASSWORD, Browser, FakeWeb, finish, wait_for
from tests.installed_parts import helpers, nowhere, pasted, phone, previews, subtitles, websites
from tests.signing import Signer
from tests.test_cards_packages import modern
from tests.test_updates import GitHub
from veil.core.database import Database
from veil.core.events import EventBus
from veil.core.folders import Folders
from veil.core.job import SUCCEEDED
from veil.core.jobs import MIGRATIONS, JobEngine
from veil.core.process import end_process
from veil.core.this_computer import this_computer
from veil.core.updates import Updates
from veil.core.versions import PROGRAM, WARM_UP, Versions, numbers
from veil.desktop.instance import Instance
from veil.desktop.launcher import places
from veil.security.auth import OwnerPassword

PORT = 18765
PATIENCE = 150.0  # Longer than the launcher waits for a new version.


def step(text: str) -> None:
    print(f"{time.strftime('%H:%M:%S')}  {text}", flush=True)


class Installed:
    def __init__(self, launcher: Path, base: Path) -> None:
        self.launcher = launcher.resolve()
        self.folders = Folders.for_user(str(base / "data")).create()
        self.browser = Browser(PORT)
        self.versions: Versions = places(self.launcher, self.folders.data)
        self._base = base
        self._process: subprocess.Popen[bytes] | None = None

    def start(self) -> None:
        environment = {**os.environ, "VEIL_KEY_STORE": "file", **nowhere(self._base)}
        for name in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"):
            environment.pop(name, None)
        if (
            sys.platform == "win32"
        ):  # Not the many programs of the computers of GitHub, which bring libraries of their own.
            system = os.environ["SYSTEMROOT"]
            environment["PATH"] = os.pathsep.join((rf"{system}\System32", system))
        # Some servers say in their settings that they have no desktop. This one has the usual folder.
        environment["XDG_CONFIG_HOME"] = str(self._base / "config")
        if sys.platform == "linux":
            (Path.home() / "Desktop").mkdir(exist_ok=True)  # Veil looks for it when it starts.
        options = ["--headless", "--port", str(PORT), "--data-dir", str(self.folders.data)]
        # Not the output of this program, or whoever reads that waits until Veil ends too.
        with (self._base / "output.txt").open("ab") as output:
            self._process = subprocess.Popen(
                [str(self.launcher), *options], env=environment, stdout=output, stderr=output
            )
        self.wait()

    def answers(self) -> bool:
        try:
            return self.browser.get("/api/health").json == {"ok": True}
        except (OSError, ValueError):
            return False

    def _logged_out(self) -> bool:
        """Every start ends all logins, so this is another start than the one with our login."""
        try:
            return self.browser.get("/api/update").status == 401
        except (OSError, ValueError, http.client.HTTPException):
            return False

    def wait(self) -> None:
        wait_for(self.answers, PATIENCE)

    def login(self) -> None:
        """Logins end with every restart. The password works on, so the data is still there."""
        self.browser = Browser(PORT)
        assert self.browser.login().status == 200

    def version(self) -> str:
        return str(self.browser.get("/api/update").json["version"])

    def restart(self) -> None:
        assert self.browser.post("/api/restart").status == 200
        # The moment without an answer is easy to miss: Windows tries a refused connection again.
        wait_for(self._logged_out, PATIENCE)
        self.login()

    def quit(self) -> None:
        assert self.browser.post("/api/quit").status == 200
        self.ended()

    def ended(self) -> None:
        wait_for(lambda: not self.answers(), PATIENCE)
        if self._process is not None:
            self._process.wait(PATIENCE)

    def stop(self) -> None:
        """End everything that this program started, also after a problem."""
        instance = Instance(self.folders.data)
        # A new version that ends too early is replaced by the one before, which has to end too.
        for _ in range(3):
            if instance.ring("quit"):
                instance.wait_until_free(15)
                time.sleep(1)
        if pid := instance.pid():
            end_process(pid)
        if self._process is not None and self._process.poll() is None:
            self._process.kill()

    def log(self) -> str:
        return "".join(path.read_text("utf-8", "replace") for path in self.folders.logs.glob("*.log"))


def offer(installed: Installed, version: str, content: bytes, work: Path) -> None:
    """Publish a version and let Veil's own code check, fetch and unpack it."""
    web, folder = FakeWeb(), work / version
    try:
        github = GitHub(web, Signer())
        major, minor, patch = numbers(version)
        github.release(version, content, sequence=(major * 10_000 + minor) * 10_000 + patch)
        folder.mkdir()
        database = Database(folder / "jobs.db")
        database.migrate({"jobs": MIGRATIONS})
        jobs = JobEngine(database, EventBus(), folder / "jobs")
        updates = Updates(  # The test web only knows the files of one kind of computer.
            installed.versions,
            web.client(),
            jobs,
            keys=github.signer.keys,
            version=installed.version(),
            computer="linux-x64",
        )
        jobs.start()
        try:
            updates.look()
            job = finish(jobs, updates.install().id, 300)  # Unpacking takes long on a slow computer.
            assert job.state == SUCCEEDED, job.error
        finally:
            updates.close()
            jobs.close()
            database.close()
    finally:
        web.close()


def broken(update: bytes) -> bytes:
    """Return an update whose program cannot start, because nearly everything is missing."""
    data = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(update)) as source, zipfile.ZipFile(data, "w") as target:
        target.writestr(source.getinfo(PROGRAM), source.read(PROGRAM))
    return data.getvalue()


def shown(browser: Browser) -> dict[str, Any]:
    return browser.get("/api/update").json


def learn(browser: Browser, base: Path) -> None:
    """Open a new package from Anki. Its reader is a process of its own and needs zstd from Python."""
    package = modern(base / "words.apkg").read_bytes()
    sent = browser.send(
        "POST",
        "/api/files/upload",
        package,
        {"X-Veil-Name": "words.apkg", "Content-Type": "application/octet-stream"},
    )
    assert sent.status == 200, sent.body
    started = browser.post(
        "/api/addons/cards/import", {"files": [sent.json["file"]["ref"]], "progress": True}
    )
    assert started.status == 200, started.body
    wait_for(lambda: browser.get("/api/addons/cards/find").json["total"] == 1, PATIENCE)


def read(installed: Installed, base: Path) -> None:
    """Open a comic and a PDF. A process of its own draws them, with libraries that only it loads."""
    browser, refs = installed.browser, []
    for file in (cbz(base / "Moon.cbz"), pdf(base / "Manual.pdf")):
        sent = browser.send(
            "POST",
            "/api/files/upload",
            file.read_bytes(),
            {"X-Veil-Name": file.name, "Content-Type": "application/octet-stream"},
        )
        assert sent.status == 200, sent.body
        refs.append(sent.json["file"]["ref"])
    folio = "/api/addons/folio"
    assert browser.post(f"{folio}/take", {"files": refs}).status == 200
    wait_for(lambda: browser.get(f"{folio}/works").json["total"] == 2, PATIENCE)
    for work in browser.get(f"{folio}/works").json["items"]:
        chapter = browser.get(f"{folio}/work/{work['id']}").json["list"][0]["id"]
        assert browser.get(f"{folio}/open/{chapter}").json["sizes"]
        page = browser.get(f"{folio}/page/{chapter}?at=0&edge=1200")
        assert page.status == 200 and page.headers["Content-Type"].startswith("image/"), page.body[:300]


def main(launcher: Path, update: Path, uninstall: bool, network: bool, voice: Path | None) -> None:
    match = re.fullmatch(r"Veil-([\d.]+)-(.+)-update\.zip", update.name)
    assert match and match[2] == this_computer(), "The update is for another computer."
    good = match[1]
    major, minor, patch = numbers(good)
    bad = f"{major}.{minor}.{patch + 1}"
    with tempfile.TemporaryDirectory(prefix="veil-try-", ignore_cleanup_errors=True) as temporary:
        base = Path(temporary).resolve()
        installed = Installed(launcher, base)
        OwnerPassword(installed.folders.data, load=False).set(PASSWORD)
        try:
            step("First start")
            started = time.monotonic()
            installed.start()
            step(f"It answers after {time.monotonic() - started:.1f} seconds")
            installed.login()
            first = installed.version()
            assert numbers(first) < numbers(good) and shown(installed.browser)["installed"]
            assert installed.browser.get("/").status == 200
            assert len(installed.browser.get("/api/addons").json["addons"]) >= 6

            step("An icon on the desktop")
            # The installer for Windows may have put one there.
            for wanted in (False, True):
                made = installed.browser.post("/api/desktop-icon", {"enabled": wanted})
                assert made.status == 200 and made.json["state"] == ("on" if wanted else "off"), made.body
                there = [path for path in (Path.home() / "Desktop").glob("*") if path.stem.lower() == "veil"]
                assert bool(there) == wanted, there

            step("A package of cards")
            learn(installed.browser, base)

            step("A comic and a PDF")
            read(installed, base)

            step("A folder in the Gallery, with previews")
            previews(installed.browser, base)

            step("Pictures in Notes and Scan")
            pasted(installed.browser)

            if voice is not None:
                step("Helper programs from the internet, and subtitles for a video")
                subtitles(installed.browser, base, installed.folders.data, voice, "left")

            if network:
                step("A phone")
                phone(installed.browser)

            step(f"A signed update from {first} to {good}")
            offer(installed, good, update.read_bytes(), base)
            step("It is in place, and Veil starts again")
            started = time.monotonic()
            installed.restart()
            step(f"The new version answers after {time.monotonic() - started:.1f} seconds")
            assert installed.version() == good
            assert installed.browser.get("/api/addons/cards/find").json["total"] == 1
            # The launcher notes this as soon as the new version answers, so a moment after us.
            wait_for(lambda: shown(installed.browser)["notice"], PATIENCE)
            assert shown(installed.browser)["notice"] == {"kind": "updated", "version": good}
            # Extensions of Folio run in scripts, which a build could forget.
            assert list((installed.versions.updates / good).rglob("folio/host/host.js"))
            program = installed.versions.updates / good / PROGRAM
            subprocess.run([program, WARM_UP], check=True, timeout=PATIENCE)
            step("Every helper, and the certificates of websites")
            helpers(program)
            websites(program, base)

            step(f"A signed update to {bad}, which cannot start")
            offer(installed, bad, broken(update.read_bytes()), base)
            installed.restart()
            now, state = shown(installed.browser), installed.versions.load()
            assert (now["version"], now["notice"]["kind"], now["notice"]["version"]) == (good, "failed", bad)
            assert bad in state.failed_versions and not state.pending
            assert (state.current, state.previous) == (good, first)

            step("Another start does not try the broken version again")
            installed.quit()
            installed.start()
            installed.login()
            assert installed.version() == good
            assert "could not be started" not in installed.log(), installed.log()
            if uninstall:
                step("Removal from the page, with all data")
                assert installed.browser.post("/api/uninstall", {"delete_data": True}).status == 200
                installed.ended()
                wait_for(lambda: not installed.launcher.exists(), PATIENCE)
                wait_for(lambda: not (installed.folders.data / "veil.db").exists(), PATIENCE)
                assert not (installed.folders.data / "auth.json").exists()
                left = [
                    path.name
                    for path in (Path.home() / "Desktop").glob("*")
                    if path.name.lower().startswith("veil")
                ]
                assert not left, left
            else:
                installed.quit()
        except BaseException:
            print(installed.log(), flush=True)
            raise
        finally:
            installed.stop()
    step("Everything works")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    main(
        Path(sys.argv[1]),
        Path(sys.argv[2]).resolve(),
        "--uninstall" in sys.argv[3:],
        "--network" in sys.argv[3:],
        next(
            (
                Path(given.removeprefix("--voice=")).resolve()
                for given in sys.argv[3:]
                if given.startswith("--voice=")
            ),
            None,
        ),
    )
