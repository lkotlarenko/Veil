# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The launcher with real processes. The versions are tiny programs that behave well or badly."""

from __future__ import annotations

import json
import os
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import wait_for
from veil.core import snapshot
from veil.core.versions import PROGRAM, State, Versions
from veil.desktop.instance import Instance

SOURCE = Path(__file__).resolve().parents[1] / "src"
# A version of Veil in a few lines: it takes the lock, changes the database and answers.
VERSION = """
import http.server, json, os, sqlite3, sys, time, socketserver
from pathlib import Path
sys.path.insert(0, {source!r})
from veil.desktop.instance import Instance
data, version, kind = Path({data!r}), Path(__file__).parent.name, {kind!r}
with (data / "starts.txt").open("a") as file:
    file.write(version + " " + " ".join(sys.argv[1:]) + "\\n")
if kind == "crash":
    sys.exit(3)
instance = Instance(data)
assert instance.acquire()
database = sqlite3.connect(data / "veil.db")
if kind != "old":
    database.execute("UPDATE facts SET text = ?", (version,))
    database.commit()
if kind == "crash later":
    sys.exit(4)
if kind == "hang":
    time.sleep(60)
class Site(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({{"ok": kind != "sick"}}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self, *_): pass
class Server(http.server.ThreadingHTTPServer):
    def server_bind(self):  # Without looking up the name of this computer, which takes very long on some Macs.
        socketserver.TCPServer.server_bind(self)
        self.server_port = self.server_address[1]
server = Server(("127.0.0.1", 0), Site)
def hear(word):
    server.shutdown()
instance.listen(hear)
if ready := os.environ.get("VEIL_READY"):
    Path(ready).write_text(json.dumps({{"version": "9.9.9" if kind == "liar" else version, "port": server.server_port}}))
(data / "running.txt").write_text(version)
server.serve_forever()
"""
DRIVER = """
import sys
from pathlib import Path
from veil.core.versions import Versions
from veil.desktop.launcher import Launcher
launcher = Launcher(Versions(Path({home!r}), Path({bundled!r})), Path({data!r}), ["/launcher"],
                    program=lambda folder: [sys.executable, str(folder / "program.py")], patience={patience})
raise SystemExit(launcher.run(sys.argv[1:]))
"""


class Installation:
    def __init__(self, base: Path) -> None:
        self.data = base / "data"
        self.data.mkdir()
        self.versions = Versions(self.data / "app", base / "installed")
        self._running: list[subprocess.Popen[bytes]] = []
        with sqlite3.connect(self.data / "veil.db") as database:
            database.execute("CREATE TABLE facts (text TEXT)")
            database.execute("INSERT INTO facts VALUES ('from before')")
        database.close()
        self.add("0.16.0", "old", self.versions.bundled)

    def add(self, version: str, kind: str, place: Path | None = None) -> None:
        folder = (place or self.versions.updates) / version
        folder.mkdir(parents=True)
        (folder / PROGRAM).touch()
        (folder / "program.py").write_text(
            VERSION.format(source=str(SOURCE), data=str(self.data), kind=kind), encoding="utf-8"
        )

    def update(self, version: str, kind: str) -> None:
        """Install an update like Veil does."""
        self.add(version, kind, self.data / "staging")
        self.versions.install(self.data / "staging" / version, version, 5)

    def start(self, *options: str, patience: float = 10) -> subprocess.Popen[bytes]:
        (self.data / "running.txt").unlink(missing_ok=True)
        code = DRIVER.format(
            home=str(self.versions.home), bundled=str(self.versions.bundled), data=str(self.data), patience=patience
        )  # fmt: skip
        environment = {**os.environ, "PYTHONPATH": str(SOURCE), "PYTHONDONTWRITEBYTECODE": "1"}
        process = subprocess.Popen([sys.executable, "-c", code, *options], env=environment)
        self._running.append(process)
        return process

    def running(self) -> str:
        """Wait for a version that answers and return its name."""
        file = self.data / "running.txt"
        wait_for(lambda: file.is_file() and file.read_text(), 30)
        wait_for(lambda: not self.versions.load().trying, 30)
        wait_for(file.is_file, 30)
        return file.read_text()

    def starts(self) -> list[str]:
        return (self.data / "starts.txt").read_text().splitlines()

    def fact(self) -> str:
        database = sqlite3.connect(self.data / "veil.db")
        try:
            return str(database.execute("SELECT text FROM facts").fetchone()[0])
        finally:
            database.close()

    def stop(self) -> None:
        instance = Instance(self.data)
        instance.ring("quit")
        assert instance.wait_until_free(10)
        for process in self._running:
            process.wait(10)


@pytest.fixture
def installation(tmp_path: Path) -> Iterator[Installation]:
    value = Installation(tmp_path)
    yield value
    value.stop()


def test_the_installed_version_starts_with_all_options(installation: Installation) -> None:
    installation.start("--open", "--port", "9000")
    assert installation.running() == "0.16.0"
    assert installation.starts() == ["0.16.0 --open --port 9000"]
    state = installation.versions.load()
    assert (state.current, state.previous, state.pending) == ("0.16.0", "", "")


def test_a_good_update_takes_over_and_keeps_the_old_version(installation: Installation) -> None:
    installation.update("0.17.0", "good")
    installation.start()
    assert installation.running() == "0.17.0"
    state = installation.versions.load()
    assert (state.current, state.previous, state.pending, state.failed_versions) == (
        "0.17.0",
        "0.16.0",
        "",
        {},
    )
    assert state.notice == {"kind": "updated", "version": "0.17.0"}
    assert installation.fact() == "0.17.0"
    installation.stop()
    installation.start()
    assert installation.running() == "0.17.0"
    assert installation.starts() == ["0.17.0 ", "0.17.0 "], "it is only tried once"


@pytest.mark.parametrize(
    ("kind", "reason"),
    [("crash", "ended"), ("crash later", "ended"), ("hang", "late"), ("sick", "late"), ("liar", "version")],
)
def test_a_broken_update_is_undone_and_never_tried_again(
    installation: Installation, kind: str, reason: str
) -> None:
    installation.update("0.17.0", kind)
    installation.start(patience=2 if reason == "late" else 10)
    wait_for(lambda: installation.versions.load().failed_versions, 30)
    wait_for(lambda: installation.running() == "0.16.0", 30)
    assert installation.fact() == "from before", "the data of the old version is back"
    state = installation.versions.load()
    assert (state.current, state.pending, list(state.failed_versions)) == ("0.16.0", "", ["0.17.0"])
    assert state.notice == {"kind": "failed", "version": "0.17.0", "reason": reason}
    assert not (installation.versions.updates / "0.17.0").exists()
    installation.stop()
    for _ in range(2):
        installation.start()
        assert installation.running() == "0.16.0"
        installation.stop()
    assert [line.strip() for line in installation.starts()] == ["0.17.0", *["0.16.0"] * 3]


def test_a_try_that_was_cut_off_is_undone_at_the_next_start(installation: Installation) -> None:
    """The computer may lose its power while a new version changes the database."""
    installation.update("0.17.0", "hang")
    process = installation.start(patience=60)
    wait_for(lambda: installation.fact() == "0.17.0", 30)
    process.kill()
    pid = Instance(installation.data).pid()
    if os.name == "posix":
        subprocess.run(["pkill", "-9", "-f", str(installation.versions.updates)], check=False)
    else:
        subprocess.run(["taskkill", "/F", "/PID", str(process.pid)], check=False, capture_output=True)
        script = f"Get-CimInstance Win32_Process | ? {{ $_.CommandLine -like '*{installation.versions.updates}*' }} | % {{ Stop-Process -Id $_.ProcessId -Force }}"
        subprocess.run(["powershell", "-NoProfile", "-Command", script], check=False, capture_output=True)
    assert pid == 0
    assert Instance(installation.data).wait_until_free(10)
    assert installation.versions.load().trying
    installation.start()
    assert installation.running() == "0.16.0"
    assert installation.fact() == "from before"
    assert installation.versions.load().notice["reason"] == "interrupted"


def test_a_version_from_a_new_installer_is_tried_in_the_same_way(installation: Installation) -> None:
    installation.start()
    assert installation.running() == "0.16.0"
    installation.stop()
    installation.add("0.18.0", "crash", installation.versions.bundled)
    installation.start()
    wait_for(lambda: installation.versions.load().failed_versions, 30)
    assert installation.running() == "0.16.0"
    installation.stop()
    installation.versions.forget_failures()
    (installation.versions.bundled / "0.18.0" / "program.py").write_text(
        VERSION.format(source=str(SOURCE), data=str(installation.data), kind="good"), encoding="utf-8"
    )
    installation.start()
    wait_for(lambda: installation.versions.load().current == "0.18.0", 30)


def test_without_room_for_a_copy_the_old_version_just_continues(
    installation: Installation, monkeypatch: pytest.MonkeyPatch
) -> None:
    installation.update("0.17.0", "good")
    (installation.versions.home / "snapshot.new").write_text("a file where the folder should be")
    monkeypatch.setattr(snapshot, "RESERVE", 0)
    installation.start()
    assert installation.running() == "0.16.0"
    state = installation.versions.load()
    assert state.pending == "0.17.0" and state.failed_versions == {}, "the next start may try it"
    assert state.notice["kind"] == "no_copy"


@pytest.mark.skipif(os.name == "nt", reason="Windows starts a separate process")
def test_the_system_can_still_end_a_new_version(installation: Installation) -> None:
    installation.update("0.17.0", "good")
    process = installation.start()
    assert installation.running() == "0.17.0"
    process.send_signal(signal.SIGTERM)
    process.wait(10)
    assert Instance(installation.data).wait_until_free(5)


@pytest.mark.skipif(sys.platform == "win32", reason="Windows does not ask programs without a window to end")
def test_a_try_that_the_system_ends_leaves_nothing_behind(installation: Installation) -> None:
    """Shutting the computer down is no fault of the new version, so it gets another try."""
    installation.update("0.17.0", "hang")
    process = installation.start(patience=30)
    instance = Instance(installation.data)
    wait_for(lambda: instance.is_running() and installation.fact() == "0.17.0", 20)
    process.send_signal(signal.SIGTERM)
    assert process.wait(20) == 0
    assert not instance.is_running()
    assert installation.fact() == "from before"
    state = installation.versions.load()
    assert (state.pending, state.trying, state.failed_versions) == ("0.17.0", False, {})
    assert installation.starts() == ["0.17.0 "]


# --- State ---


@pytest.mark.parametrize(
    "content", [b"", b"[]", b"{", b'{"current": "../../evil"}', b'{"pending": 5}', b'{"failed_versions": []}']
)
def test_a_damaged_state_is_like_a_first_start(tmp_path: Path, content: bytes) -> None:
    versions = Versions(tmp_path / "home", tmp_path / "installed")
    for name in ("0.16.0", "0.17.0"):
        (versions.bundled / name).mkdir(parents=True)
        (versions.bundled / name / PROGRAM).touch()
    versions.home.mkdir()
    (versions.home / "state.json").write_bytes(content)
    state = versions.choose()
    assert (state.current, state.pending) == ("0.16.0", "0.17.0"), "the newest one has to prove itself"


def test_an_update_never_replaces_a_version_that_is_in_use(tmp_path: Path) -> None:
    versions = Versions(tmp_path / "home", tmp_path / "installed")
    (versions.bundled / "0.16.0").mkdir(parents=True)
    versions.save(State(current="0.17.0", previous="0.16.5"))
    for name in ("0.16.0", "0.16.5", "0.17.0", "../0.18.0", "0.18"):
        new = tmp_path / "new"
        new.mkdir(exist_ok=True)
        (new / PROGRAM).touch()
        with pytest.raises(ValueError):
            versions.install(new, name, 1)


def test_only_the_last_good_version_is_kept(tmp_path: Path) -> None:
    versions = Versions(tmp_path / "home", tmp_path / "installed")
    for name in ("0.16.1", "0.16.2", "0.16.3", "notes"):
        (versions.updates / name).mkdir(parents=True)
        (versions.updates / name / PROGRAM).touch()
    versions.promote(State(current="0.16.2", pending="0.16.3"))
    assert sorted(path.name for path in versions.updates.iterdir()) == ["0.16.2", "0.16.3", "notes"]


# --- The copy of the data ---


def test_the_copy_leaves_out_what_does_not_belong_to_a_version(tmp_path: Path) -> None:
    data, copy = tmp_path / "data", tmp_path / "copy"
    for name in (
        "veil.db",
        "veil.db-wal",
        "password.json",
        "keys/one",
        "cache/x",
        "programs/ffmpeg/ffmpeg",
        "app/y",
    ):
        (data / name).parent.mkdir(parents=True, exist_ok=True)
        (data / name).write_text("before")
    snapshot.take(data, copy)
    found = sorted(path.relative_to(copy).as_posix() for path in copy.rglob("*") if path.is_file())
    assert found == ["keys/one", "password.json", "veil.db", "veil.db-wal"]
    if os.name == "posix":
        assert all(path.stat().st_mode & 0o077 == 0 for path in [copy, *copy.rglob("*")])
    (data / "veil.db").write_text("after")
    (data / "veil.db-shm").write_text("after")
    (data / "programs" / "ffmpeg" / "ffmpeg").write_text("after")
    snapshot.put_back(copy, data)
    assert (data / "veil.db").read_text() == "before" and not (data / "veil.db-shm").exists()
    assert (data / "programs" / "ffmpeg" / "ffmpeg").read_text() == "after"


def test_the_copy_needs_enough_room(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "data").mkdir()
    monkeypatch.setattr(snapshot, "RESERVE", 2**62)
    with pytest.raises(snapshot.NoRoom):
        snapshot.take(tmp_path / "data", tmp_path / "copy")
    assert not (tmp_path / "copy").exists() and not (tmp_path / "copy.new").exists()


# --- One Veil at a time ---


def test_a_second_start_talks_to_the_first(tmp_path: Path) -> None:
    first, second = Instance(tmp_path), Instance(tmp_path)
    heard: list[str] = []
    assert first.acquire()
    first.listen(heard.append)
    assert second.is_running() and not second.acquire()
    assert second.ring("open") and second.pid() == os.getpid()
    wait_for(lambda: heard == ["open"])
    assert not second.ring("format the disk")
    card: dict[str, Any] = json.loads((tmp_path / "instance.json").read_bytes())
    (tmp_path / "instance.json").write_text(json.dumps({**card, "secret": "0" * 64}))
    assert not second.ring("quit"), "only who can read the file may ring"
    first.release()
    assert not second.is_running() and not second.ring("open")
    assert heard == ["open"]


def test_the_doorbell_survives_silence_and_noise(tmp_path: Path) -> None:
    import socket

    instance = Instance(tmp_path)
    heard: list[str] = []
    assert instance.acquire()
    instance.listen(heard.append)
    port = json.loads((tmp_path / "instance.json").read_bytes())["port"]
    with socket.create_connection(("127.0.0.1", port)) as silent:
        for noise in (b"\xff" * 5000, b"\n", b"GET / HTTP/1.1\r\n\r\n"):
            with socket.create_connection(("127.0.0.1", port)) as line:
                line.sendall(noise)
        assert Instance(tmp_path).ring("open")
        silent.close()
    wait_for(lambda: heard == ["open"])
    instance.release()


def test_the_lock_ends_with_its_process(tmp_path: Path) -> None:
    code = f"import time; from pathlib import Path; from veil.desktop.instance import Instance; assert Instance(Path({str(tmp_path)!r})).acquire(); print('x', flush=True); time.sleep(60)"
    process = subprocess.Popen(
        [sys.executable, "-c", code], env={**os.environ, "PYTHONPATH": str(SOURCE)}, stdout=subprocess.PIPE
    )
    assert process.stdout is not None
    process.stdout.readline()
    instance = Instance(tmp_path)
    assert instance.is_running() and not instance.wait_until_free(0.2)
    threading.Timer(0.3, process.kill).start()
    started = time.monotonic()
    assert instance.wait_until_free(10) and time.monotonic() - started < 9
    process.wait()
    process.stdout.close()
