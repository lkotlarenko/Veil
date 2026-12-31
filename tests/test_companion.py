# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tray program with the real Veil, and the icons as far as each system allows.

Everything runs with an empty home folder, so the settings of the person who runs the tests are
never read or changed. No icon appears on their desktop, and nothing is opened to the network.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tests.helpers import PASSWORD, Browser, wait_for
from veil.core.diagnostics.crash import GIVE_UP_AFTER, CrashBook
from veil.core.errors import Problem
from veil.core.folders import Folders
from veil.core.start_options import StartOptions
from veil.core.startup import own_command
from veil.desktop import logo
from veil.desktop.companion import RESTART, Companion
from veil.desktop.control import Control
from veil.desktop.instance import Instance
from veil.desktop.menu import Item, View, view
from veil.security.auth import OwnerPassword

SOURCE = Path(__file__).resolve().parents[1] / "src"
RUNNING: dict[str, Any] = {
    "address": "http://127.0.0.1:8765/", "network": False, "can_change_network": True, "startup": "off",
    "version": "0.16.0", "update": "current", "newest": "", "installed": True, "other_port": 0,
}  # fmt: skip
# The real Veil on any free port. Pages it would open are written to a file instead.
BOOT = """
import socket, sys
sys.path.insert(0, sys.argv.pop(1))
import veil.__main__ as main
def note(url):
    with open(sys.argv[-1] + "/opened.txt", "a") as file:
        file.write(url + "\\n")
main.open_page = note
with socket.create_server(("127.0.0.1", 0)) as free:
    main.DEFAULT_PORT = free.getsockname()[1]
main.main()
"""


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty home folder for this process and every program it starts."""
    folder = tmp_path / "home"
    folder.mkdir()
    for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"):
        monkeypatch.setenv(name, str(folder))
    for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME", "XDG_RUNTIME_DIR"):
        monkeypatch.setenv(name, str(folder / name.lower()))
    for name in ("DBUS_SESSION_BUS_ADDRESS", "DISPLAY", "WAYLAND_DISPLAY", "VEIL_LAUNCHER", "VEIL_READY"):
        monkeypatch.delenv(name, raising=False)
    return folder


class FakeTray:
    """An icon that a test can look at and click."""

    def __init__(self, click: Callable[[str], None]) -> None:
        self.click = click
        self.now = View("", ())
        self._stopped = threading.Event()

    def run(self) -> None:
        self._stopped.wait()

    def show(self, view: View) -> None:
        self.now = view

    def stop(self) -> None:
        self._stopped.set()

    def labels(self) -> list[str]:
        return [item.label for item in self.now.items]

    def can(self, name: str) -> bool:
        return any(item.id == name and item.enabled for item in self.now.items)


class Desktop:
    """The tray program in a thread, with a fake icon."""

    def __init__(self, data: Path, source: Path) -> None:
        self.data = data
        self._source = source
        self.told: list[tuple[str, str]] = []
        self.code: int | None = None
        self.tray: FakeTray | None = None
        self._thread: threading.Thread | None = None

    def start(self, command: list[str] | None = None) -> FakeTray:
        made: list[FakeTray] = []

        def make(click: Callable[[str], None]) -> FakeTray:
            made.append(FakeTray(click))
            return made[0]

        real = [sys.executable, "-c", BOOT, str(self._source), "--supervised", "--data-dir", str(self.data)]
        data = Folders.for_user(str(self.data)).create().data
        companion = Companion(
            command or real,
            data,
            make,
            tell=lambda *text: self.told.append(text),
            book=CrashBook(Folders.for_user(str(self.data)).logs),
        )

        def run() -> None:
            self.code = companion.run()

        self.tray = made[0]
        self._thread = threading.Thread(target=run)
        self._thread.start()
        return made[0]

    def set_password(self) -> None:
        OwnerPassword(Folders.for_user(str(self.data)).create().data, load=False).set(PASSWORD)

    def opened(self) -> str:
        file = self.data / "opened.txt"
        return file.read_text() if file.is_file() else ""

    def ended(self) -> int | None:
        assert self._thread is not None
        self._thread.join(20)
        assert not self._thread.is_alive()
        return self.code

    def close(self) -> None:
        if self._thread and self._thread.is_alive() and self.tray:
            self.tray.click("quit")
            self.ended()


@pytest.fixture(scope="module")
def source(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A copy, because Veil takes over the old settings that lie next to its source."""
    copy = tmp_path_factory.mktemp("source") / "src"
    shutil.copytree(SOURCE, copy, ignore=shutil.ignore_patterns("__pycache__"))
    return copy


@pytest.fixture
def desktop(tmp_path: Path, source: Path) -> Iterator[Desktop]:
    value = Desktop(tmp_path / "data", source)
    yield value
    value.close()


def test_the_icon_starts_stops_and_quits_the_real_veil(desktop: Desktop) -> None:
    tray = desktop.start()
    wait_for(lambda: tray.can("open"), 30)
    assert any("Running on this computer" in label for label in tray.labels())
    tray.click("open")
    wait_for(lambda: "#setup=" in desktop.opened())
    tray.click("stop")
    wait_for(lambda: tray.can("start"), 30)
    assert any("stopped" in label for label in tray.labels())
    tray.click("start")
    wait_for(lambda: tray.can("open"), 30)
    tray.click("restart")
    wait_for(lambda: not tray.can("open"), 30)
    wait_for(lambda: tray.can("open"), 30)
    assert Instance(desktop.data).ring("open"), "a second start reaches the icon"
    tray.click("quit")
    assert desktop.ended() == 0
    assert not Instance(desktop.data).ring("open")
    assert desktop.told == []


def test_ending_veil_in_the_browser_also_removes_the_icon(desktop: Desktop) -> None:
    desktop.set_password()
    tray = desktop.start()
    wait_for(lambda: tray.can("open"), 30)
    tray.click("connect")
    wait_for(lambda: "#/settings/connect" in desktop.opened())
    browser = Browser(int(desktop.opened().split("http://127.0.0.1:")[1].split("/")[0]))
    browser.login()
    assert browser.post("/api/quit").status == 200
    assert desktop.ended() == 0


def fake_veil(*lines: dict[str, Any], code: int) -> list[str]:
    text = "\n".join(json.dumps(line) for line in lines)
    return [sys.executable, "-c", f"import sys; print({text!r}, flush=True); sys.exit({code})"]


def test_a_veil_that_cannot_start_is_explained(desktop: Desktop) -> None:
    desktop.start(fake_veil({"problem": "Another program is in the way."}, code=1))
    assert desktop.ended() == 1
    assert desktop.told == [("Veil could not start", "Another program is in the way.")]


def test_during_a_try_only_the_launcher_is_told(desktop: Desktop, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VEIL_READY", str(desktop.data / "ready.json"))
    desktop.start(fake_veil({"problem": "Broken."}, code=1))
    assert desktop.ended() == 1
    assert desktop.told == []


def test_a_restart_for_an_update_goes_to_the_launcher(desktop: Desktop) -> None:
    desktop.start(fake_veil(RUNNING, code=RESTART))
    assert desktop.ended() == RESTART


def test_a_crash_leaves_the_icon_with_a_way_to_start_again(desktop: Desktop) -> None:
    tray = desktop.start(fake_veil(RUNNING, code=5))
    wait_for(lambda: tray.can("start"))
    assert desktop.told == []


# --- The line between the icon and Veil ---


class FakeApp:
    """What the line needs of Veil. Switching the network on here opens nothing."""

    def __init__(self, *, has_password: bool = True) -> None:
        self.done: list[str] = []
        self.listeners: list[Callable[[], None]] = []
        self.local_url = "http://127.0.0.1:8766/"
        self.on = False
        self.owner = SimpleNamespace(is_set=has_password)
        self.server = SimpleNamespace(port=8766, stop=lambda: self.done.append("stop"))
        self.network = SimpleNamespace(
            public=lambda: {"enabled": self.on, "can_change": True}, switch=self._switch, usual_port=8765
        )
        self.options, self.has_icon = StartOptions(), False
        self.own = SimpleNamespace(chosen_language=lambda: "")
        self.updates = SimpleNamespace(
            public=lambda: {"version": "0.16.0", "state": "current", "newest": "", "installed": True}
        )
        self.background = SimpleNamespace(
            state=lambda: "off", switch=lambda on: self.done.append(f"startup {on}")
        )

    def _switch(self, on: bool) -> None:
        if not self.owner.is_set:
            raise Problem("Set a password first.")
        self.on = on

    def restart(self) -> None:
        self.done.append("restart")

    def open_setup(self) -> None:
        self.done.append("setup")


def talk(app: FakeApp, *messages: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """Send messages to Veil. Return its answers and the pages it opened."""
    told, opened = io.BytesIO(), list[str]()
    asked = io.BytesIO(b"".join(json.dumps(message).encode() + b"\n" for message in messages))
    Control(asked, told).serve(app, opened.append)  # type: ignore[arg-type]
    wait_for(lambda: "stop" in app.done)
    return [json.loads(line) for line in told.getvalue().splitlines()], opened


def test_the_icon_can_switch_and_open_things() -> None:
    app = FakeApp()
    answers, opened = talk(
        app, {"do": "network", "on": True}, {"do": "startup", "on": True}, {"do": "restart"},
        {"do": "open", "place": "settings/connect"}, {"do": "something else"},
    )  # fmt: skip
    assert [answer["network"] for answer in answers][:2] == [False, True]
    assert answers[0]["other_port"] == 8766
    assert opened == ["http://127.0.0.1:8766/#/settings/connect"]
    assert app.done == ["startup True", "restart", "stop"], "Veil ends together with the icon"


def test_without_a_password_the_icon_cannot_open_the_network() -> None:
    app = FakeApp(has_password=False)
    answers, opened = talk(app, {"do": "network", "on": True}, {"do": "open"})
    assert not any(answer["network"] for answer in answers)
    assert opened == [] and app.done == ["setup", "stop"]


def test_a_switch_that_fails_leads_to_the_settings() -> None:
    app = FakeApp()

    def refuse(on: bool) -> None:
        raise Problem("Not possible.")

    app.network.switch = refuse
    assert talk(app, {"do": "network", "on": True})[1] == ["http://127.0.0.1:8766/#/settings"]


# --- What the menu says ---


def test_the_menu_shows_the_state_in_plain_words() -> None:
    items = {item.id: item for item in view(RUNNING, "0.16.0").items if item.id}
    assert set(items) == {
        "open", "connect", "network", "startup", "restart", "stop", "updates", "quit"
    }  # fmt: skip
    # It is only in the settings, where nobody presses it by accident.
    assert not any("ninstall" in item.label for item in items.values())
    assert items["network"].checked is False
    assert items["updates"].label == "Check for updates…"
    ready = view({**RUNNING, "network": True, "update": "available", "newest": "0.17.0"}, "0.16.0")
    assert ready.badge and "Wi-Fi" in ready.tip
    assert any("0.17.0 is ready" in item.label for item in ready.items)
    moved = view({**RUNNING, "other_port": 8766}, "0.16.0")
    assert any("8766" in item.label for item in moved.items)
    assert Item("start", "Start Veil", enabled=False) in view(None, "0.16.0", busy=True).items


@pytest.mark.parametrize("options", [{}, {"badge": True}, {"template": True}])
def test_the_logo_has_smooth_edges_and_clear_corners(options: dict[str, bool]) -> None:
    pixels = logo.draw(32, **options)
    assert len(pixels) == 32 * 32 * 4
    assert pixels[3] == 0, "the corner is clear"
    alphas = set(pixels[3::4])
    assert 255 in alphas and len(alphas) > 5
    assert logo.png(32, pixels).startswith(b"\x89PNG")


def test_the_start_at_login_uses_the_launcher(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VEIL_LAUNCHER", json.dumps({"command": ["/opt/veil/veil"], "protocol": 1}))
    assert own_command([]) == ["/opt/veil/veil", "--background"]


# --- Linux ---


@pytest.fixture
def bus(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """A message bus of its own. The real desktop never sees these icons."""
    daemon = shutil.which("dbus-daemon")
    if sys.platform != "linux" or daemon is None:
        pytest.skip("needs a message bus")
    # The name of a socket has at most 108 letters, and the folder of a test may have more.
    with (
        tempfile.TemporaryDirectory(prefix="bus", dir="/tmp") as folder,
        subprocess.Popen([daemon, "--session", "--nofork", "--print-address", f"--address=unix:dir={folder}"], stdout=subprocess.PIPE) as process,
    ):  # fmt: skip
        assert process.stdout is not None
        address = process.stdout.readline().decode().strip()
        monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", address)
        yield address
        process.terminate()


@pytest.mark.skipif(sys.platform != "linux", reason="needs a message bus")
def test_the_linux_icon_speaks_to_the_desktop(bus: str) -> None:
    from jeepney import (
        DBusAddress,
        HeaderFields,
        MessageType,
        message_bus,
        new_method_call,
        new_method_return,
    )  # fmt: skip
    from jeepney.io.blocking import open_dbus_connection

    from veil.desktop import tray_linux as linux

    clicked: list[str] = []
    tray = linux.LinuxTray(clicked.append)
    tray.show(view(RUNNING, "0.16.0"))
    thread = threading.Thread(target=tray.run)
    thread.start()
    time.sleep(0.2)
    try:
        # The desktop comes later than Veil.
        with open_dbus_connection(bus) as desktop:
            desktop.send_and_get_reply(message_bus.RequestName(linux.WATCHER), timeout=5)
            message = desktop.receive(timeout=5)
            while message.header.fields.get(HeaderFields.member) != "RegisterStatusNotifierItem":
                message = desktop.receive(timeout=5)
            name = message.body[0]
            desktop.send(new_method_return(message))

            def ask(path: str, interface: str, method: str, signature: str = "", *body: Any) -> Any:
                address = DBusAddress(path, name, interface)
                call = new_method_call(address, method, signature or None, body)
                reply = desktop.send_and_get_reply(call, timeout=5)
                assert reply.header.message_type is MessageType.method_return, reply.body
                return reply.body

            facts = ask(linux.ITEM, linux.PROPERTIES, "GetAll", "s", linux.ITEM_INTERFACE)[0]
            assert facts["Title"] == ("s", "Veil") and facts["Menu"] == ("o", linux.MENU)
            width, height, pixels = facts["IconPixmap"][1][0]
            assert len(pixels) == width * height * 4
            status = ask(linux.ITEM, linux.PROPERTIES, "Get", "ss", linux.ITEM_INTERFACE, "Status")
            assert status[0] == ("s", "Active")
            _, (_, _, lines) = ask(linux.MENU, linux.MENU_INTERFACE, "GetLayout", "iias", 0, -1, [])
            shown = {line[1][1]["label"][1]: line[1][0] for line in lines if "label" in line[1][1]}
            assert "Connect a phone…" in shown

            def click(number: int) -> None:
                ask(linux.MENU, linux.MENU_INTERFACE, "Event", "isvu", number, "clicked", ("i", 0), 0)

            click(shown["Stop Veil"])
            wait_for(lambda: clicked == ["stop"])
            ask(linux.ITEM, linux.ITEM_INTERFACE, "Activate", "ii", 0, 0)
            wait_for(lambda: clicked == ["stop", "open"])
            click(next(number for label, number in shown.items() if "Running" in label))
            time.sleep(0.1)
            assert clicked == ["stop", "open"], "a line with only information does nothing"

            # A hidden icon leaves the desktop completely, and comes back.
            def is_there() -> bool:
                call = message_bus.NameHasOwner(name)
                return bool(desktop.send_and_get_reply(call, timeout=5).body[0])

            assert is_there()
            tray.show(replace(view(RUNNING, "0.16.0"), shown=False))
            wait_for(lambda: not is_there())
            tray.show(view(RUNNING, "0.16.0"))
            message = desktop.receive(timeout=5)
            while message.header.fields.get(HeaderFields.member) != "RegisterStatusNotifierItem":
                message = desktop.receive(timeout=5)
            assert message.body[0] != name
    finally:
        tray.stop()
        thread.join(5)
    assert not thread.is_alive()


# --- Windows and macOS ---


@pytest.mark.skipif(sys.platform not in {"win32", "darwin"}, reason="needs Windows or macOS")
def test_the_icon_of_this_system_appears_changes_and_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    """In its own process, because an icon needs the main thread."""
    code = """
import threading, time
from dataclasses import replace
from tests.test_companion import RUNNING
from veil.desktop.menu import view
from veil.desktop.tray import tray_for_this_system
tray = tray_for_this_system()(lambda item: None)
def play():
    time.sleep(1)
    for update in ("current", "available", "current"):
        tray.show(view({**RUNNING, "update": update, "newest": "0.17.0"}, "0.16.0"))
        time.sleep(0.2)
    for shown in (False, False, True, False):
        tray.show(replace(view(RUNNING, "0.16.0"), shown=shown))
        time.sleep(0.2)
    tray.stop()
threading.Thread(target=play).start()
tray.run()
print("ended")
"""
    monkeypatch.setenv("PYTHONPATH", f"{SOURCE}{os.pathsep}{SOURCE.parent}")
    monkeypatch.delenv("SSH_CONNECTION", raising=False)
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, timeout=50, check=False)
    assert result.stdout.strip() == b"ended", result.stderr.decode()


# --- After a crash ---


def crash_book(desktop: Desktop) -> CrashBook:
    return CrashBook(Folders.for_user(str(desktop.data)).logs)


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no such signal")
def test_a_crash_is_written_down_and_veil_comes_back(desktop: Desktop) -> None:
    tray = desktop.start()
    wait_for(lambda: tray.can("open"), 30)
    book = crash_book(desktop)
    first = json.loads(book._running.read_bytes())["pid"]
    os.kill(first, signal.SIGSEGV)
    wait_for(lambda: book.all(), 30)

    def another() -> bool:  # The report is written a moment before the note about the old run goes away.
        with contextlib.suppress(FileNotFoundError):
            return bool(json.loads(book._running.read_bytes())["pid"] != first)
        return False

    wait_for(another, 30)
    wait_for(lambda: tray.can("open"), 30)
    crash = book.all()[0]
    assert (crash.kind, crash.code) == ("fault", -signal.SIGSEGV) and crash.trace[
        0
    ] == "Fatal: Segmentation fault"
    tray.click("quit")
    assert desktop.ended() == 0
    assert len(book.all()) == 1 and not book._running.exists(), "an end on purpose is no crash"


@pytest.mark.parametrize(("times", "waits"), [(1, []), (2, [4.0]), (4, [16.0]), (GIVE_UP_AFTER - 1, [30.0])])
def test_after_several_crashes_veil_waits_and_can_still_be_ended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, times: int, waits: list[float]
) -> None:
    book = SimpleNamespace(conclude=lambda code: "a crash", in_a_row=lambda: times)
    companion = Companion([], tmp_path, FakeTray, book=book)  # type: ignore[arg-type]
    starts, waited, ended = [0], [], [False]
    monkeypatch.setattr(companion, "_start", lambda: starts.append(1))

    def wait(seconds: float) -> bool:
        waited.append(seconds)
        return ended[0]

    companion._called = SimpleNamespace(wait=wait, set=lambda: None)  # type: ignore[assignment]
    assert companion._recover(1) and sum(starts) == 1 and waited == waits
    ended[0] = True  # Somebody chose something in the menu while Veil was waiting.
    assert companion._recover(1) and sum(starts) == (2 if times == 1 else 1)


def test_a_veil_that_only_crashes_is_not_started_for_ever(
    desktop: Desktop, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("veil.desktop.companion.LONGEST_WAIT", 0.05)
    logs = Folders.for_user(str(desktop.data)).create().logs
    code = (
        "import sys, json, time, pathlib; logs = pathlib.Path(sys.argv[1]);"
        "(logs / 'running.json').write_text(json.dumps({'at': time.time(), 'ticks': time.monotonic(), 'boot': '', 'version': 'x', 'safe': False}));"
        f"print({json.dumps(RUNNING)!r}, flush=True); sys.exit(7)"
    )
    desktop.start([sys.executable, "-c", code, str(logs)])
    wait_for(lambda: desktop.told, 30)
    assert len(crash_book(desktop).all()) == GIVE_UP_AFTER
    assert desktop.told[0][0] == "Veil has stopped" and "Your data stays" in desktop.told[0][1]
    assert desktop.tray is not None and desktop.tray.can("start")
