# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Starting with the user account. No test touches the real folders of this computer."""

from __future__ import annotations

import plistlib
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.helpers import Browser
from veil.app import Application
from veil.core.errors import Problem
from veil.core.startup import (
    BackgroundService,
    LinuxStartup,
    MacStartup,
    Startup,
    WindowsStartup,
    own_command,
)

COMMAND = ["/opt/My Veil/python", '/opt/100% "mine"/$app.py', "--background"]


def fake_shortcut(file: Path, target: str, arguments: str, folder: str) -> None:
    file.write_bytes("|".join((target, arguments, folder)).encode("utf-16-le"))


def fake_systemctl(calls: list[tuple[str, ...]], folder: Path) -> Callable[..., None]:
    def systemctl(*options: str) -> None:
        calls.append(options)
        link = folder / "default.target.wants" / "veil.service"
        if options[0] == "enable":
            link.parent.mkdir(exist_ok=True)
            link.touch()

    return systemctl


@pytest.fixture(params=["linux", "mac", "windows"])
def startup(request: pytest.FixtureRequest, tmp_path: Path) -> Startup:
    folder = tmp_path / "startup"
    if request.param == "linux":
        return LinuxStartup(folder, fake_systemctl([], folder))
    return MacStartup(folder) if request.param == "mac" else WindowsStartup(folder, fake_shortcut)


def test_the_switch_leaves_no_trace_when_turned_off(startup: Startup, tmp_path: Path) -> None:
    service = BackgroundService(startup, COMMAND)
    assert service.state() == "off"
    service.switch(True)
    assert service.state() == "on"
    assert BackgroundService(startup, ["/elsewhere/python", "/elsewhere/app.py"]).state() == "other"
    service.switch(True)
    service.switch(False)
    assert service.state() == "off"
    assert [path for path in tmp_path.rglob("*") if path.is_file()] == []
    service.switch(False)


def test_the_linux_unit_is_quoted_and_enabled(tmp_path: Path) -> None:
    calls: list[tuple[str, ...]] = []
    startup = LinuxStartup(tmp_path, fake_systemctl(calls, tmp_path))
    startup.register(COMMAND)
    assert calls == [("daemon-reload",), ("enable", "veil.service")]
    text = startup.file.read_text()
    assert 'ExecStart="/opt/My Veil/python" "/opt/100%% \\"mine\\"/$$app.py" "--background"\n' in text
    startup.unregister()
    assert calls[2:] == [("disable", "veil.service"), ("daemon-reload",)], "it must not end itself"
    with pytest.raises(Problem):
        startup.register(["/opt/line\nExecStartPre=/bin/evil"])


def test_a_refused_linux_unit_is_removed_again(tmp_path: Path) -> None:
    def refuse(*options: str) -> None:
        raise Problem("no")

    service = BackgroundService(LinuxStartup(tmp_path, refuse), COMMAND)
    with pytest.raises(Problem):
        service.switch(True)
    assert service.state() == "off"


@pytest.mark.skipif(sys.platform != "linux", reason="needs systemd")
def test_systemd_accepts_the_unit(tmp_path: Path) -> None:
    startup = LinuxStartup(tmp_path, lambda *options: None)
    startup.register([sys.executable, "/tmp/with space $x 100%.py", "--background"])  # noqa: S108
    try:
        result = subprocess.run(
            ["systemd-analyze", "--user", "verify", str(startup.file)], capture_output=True, check=False
        )
    except FileNotFoundError:
        pytest.skip("systemd-analyze is not installed")
    assert b"veil.service" not in result.stderr, result.stderr.decode()


def test_the_mac_file_is_a_normal_launch_agent(tmp_path: Path) -> None:
    startup = MacStartup(tmp_path)
    startup.register(COMMAND)
    assert startup.file.name == "io.github.lkotlarenko.veil.plist"
    content = plistlib.loads(startup.file.read_bytes())
    assert content["ProgramArguments"] == COMMAND
    assert content["RunAtLoad"] is True and content["KeepAlive"] == {"SuccessfulExit": False}


@pytest.mark.skipif(sys.platform != "win32", reason="needs Windows")
def test_windows_creates_a_real_shortcut(tmp_path: Path) -> None:
    service = BackgroundService(
        WindowsStartup(tmp_path / "Startup"), [sys.executable, "C:\\a b\\app.py", "--x"]
    )
    service.switch(True)
    assert service.state() == "on"
    script = (
        "(New-Object -ComObject WScript.Shell).CreateShortcut($args[0]) | % { $_.TargetPath; $_.Arguments }"
    )
    file = str(tmp_path / "Startup" / "Veil.lnk")
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", f"& {{ {script} }} '{file}'"],
        capture_output=True,
        check=True,
    )
    target, arguments = result.stdout.decode().split("\r\n")[:2]
    assert target.casefold() == sys.executable.casefold()
    assert arguments == '"C:\\a b\\app.py" --x'
    service.switch(False)
    assert service.state() == "off"


def test_the_command_starts_this_copy_without_a_window() -> None:
    command = own_command(["--port", "9000"])
    assert command[1:] == ["-m", "veil", "--background", "--port", "9000"]
    assert Path(command[0]).is_absolute()


def test_the_command_of_an_older_version_is_replaced(startup: Startup) -> None:
    old, new = ["/python", "/veil/app.py", "--background"], ["/python", "-m", "veil", "--background"]
    service = BackgroundService(startup, new)
    service.update(old)
    assert service.state() == "off", "it stays off"
    BackgroundService(startup, ["/python", "/another/app.py", "--background"]).switch(True)
    service.update(old)
    assert service.state() == "other", "another copy keeps its place"
    BackgroundService(startup, old).switch(True)
    service.update(old)
    assert service.state() == "on"


def test_the_settings_show_and_change_it(veil: Application, browser: Browser, tmp_path: Path) -> None:
    assert browser.get("/api/startup").json["state"] == "unavailable"
    assert browser.post("/api/startup", {"enabled": True}).status == 400
    veil.background = BackgroundService(MacStartup(tmp_path / "agents"), COMMAND)
    assert browser.post("/api/startup", {"enabled": True}).json["state"] == "on"
    assert browser.post("/api/startup", {"enabled": "yes"}).status == 400
    assert browser.post("/api/startup", {"enabled": False}).json["state"] == "off"
    assert Browser(browser.port).get("/api/startup").status == 401


def test_veil_can_be_ended_from_the_page(veil: Application, browser: Browser) -> None:
    assert Browser(browser.port).post("/api/quit").status == 401
    assert browser.post("/api/quit").status == 200
    with pytest.raises(OSError):
        for _ in range(200):
            browser.get("/api/health")
