# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared fixtures. Tests may only talk to servers they start on loopback."""

from __future__ import annotations

import importlib.util
import ipaddress
import logging
import os
import socket
import sys
import threading
import time
from collections.abc import Callable, Iterator
from datetime import date, datetime
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import PASSWORD, SOURCES, Browser, FakeWeb, definition
from veil.addons.booru.addon import BooruAddon
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application
from veil.core import packaged
from veil.core.errors import Problem
from veil.core.folders import Folders
from veil.core.governor import Governor, SystemSenses
from veil.core.language import graphics
from veil.security import auth

# One browser for all files with tests of the page.
pytest_plugins = ["tests.browser"]
collect_ignore_glob = [] if importlib.util.find_spec("playwright") else ["test_ui*.py"]


class _SecondTries(logging.Handler):
    """A program that needed a second start hides a fault, so the end of every run lists them."""

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.seen: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        test = os.environ.get("PYTEST_CURRENT_TEST", "")
        if "started once more" in record.getMessage() and "second_try" not in test:
            self.seen.append(f"{test}: {record.getMessage()}")


_second_tries = _SecondTries()


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--part", default="1/1", help="2/4 runs the second of four equal parts")
    parser.addoption(
        "--kind", default="", choices=("", "page", "rest"), help="only tests with a browser, or without"
    )


def needs_browser(item: pytest.Item) -> bool:
    """What a test uses decides, and not the name of its file. Nobody sees a test that no computer of GitHub runs."""
    return "chromium" in getattr(item, "fixturenames", ()) or item.path.name.startswith("test_ui")


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Every part takes one test after another in turns, so a file with many slow tests is spread over all of them."""
    if kind := config.getoption("--kind"):
        other = [item for item in items if needs_browser(item) != (kind == "page")]
        items[:] = [item for item in items if needs_browser(item) == (kind == "page")]
        config.hook.pytest_deselected(items=other)
    part, parts = (int(word) for word in config.getoption("--part").split("/"))
    assert 1 <= part <= parts, "--part starts with 1"
    left = [item for at, item in enumerate(items) if at % parts != part - 1]
    if left:
        items[:] = items[part - 1 :: parts]
        config.hook.pytest_deselected(items=left)


def pytest_configure() -> None:
    logging.getLogger("veil").addHandler(_second_tries)


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    for line in _second_tries.seen:
        terminalreporter.write_line(f"SECOND START {line}")


_ZONE = os.environ.get("TZ")


@pytest.hookimpl(wrapper=True)
def pytest_runtest_teardown() -> Iterator[None]:
    """A time zone that a test leaves behind breaks others, much later and only in some orders."""
    yield
    if (left := os.environ.get("TZ")) != _ZONE:
        if _ZONE is None:
            del os.environ["TZ"]
        else:
            os.environ["TZ"] = _ZONE
        raise AssertionError(f"This test left the time zone {left} behind.")


@pytest.fixture(scope="session", autouse=True)
def _nobody_loses_their_old_settings() -> Iterator[None]:
    """A Veil that is started from this folder takes over an old sources.json in it, and removes the keys from it.

    Whoever works on Veil may have such a file. So tests start Veil from a copy.
    """
    file = Path(__file__).resolve().parents[1] / "sources.json"
    before = file.stat().st_mtime_ns if file.is_file() else 0
    yield
    assert before == (file.stat().st_mtime_ns if file.is_file() else 0), "A test changed sources.json."


def _is_loopback(host: object) -> bool:
    if host in {None, "", "localhost"}:
        return True
    try:
        return ipaddress.ip_address(str(host)).is_loopback
    except ValueError:
        return False


@pytest.fixture(autouse=True)
def _block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail any test that tries to look up or contact another machine."""
    real_connect = socket.socket.connect
    real_getaddrinfo = socket.getaddrinfo

    def connect(self: socket.socket, address: Any) -> None:
        # Connecting a UDP socket sends nothing. Veil uses it to find its own address.
        if self.type == socket.SOCK_STREAM and isinstance(address, tuple) and not _is_loopback(address[0]):
            raise AssertionError(f"Test tried to connect to {address[0]}")
        real_connect(self, address)

    def getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
        if not _is_loopback(host):
            raise AssertionError(f"Test tried to look up {host}")
        return real_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)


@pytest.fixture(autouse=True)
def _no_limit_for_the_tests() -> Iterator[None]:
    """The helpers of Veil limit their own process. In the process of the tests, that would starve all tests that come later."""
    if sys.platform == "win32":
        yield
        return
    import resource

    kinds = (resource.RLIMIT_AS, resource.RLIMIT_FSIZE, resource.RLIMIT_NOFILE, resource.RLIMIT_CPU)
    before = [resource.getrlimit(kind) for kind in kinds]
    yield
    assert [resource.getrlimit(kind) for kind in kinds] == before, "run a helper in a process of its own"


@pytest.fixture(autouse=True)
def _today_is_today(request: pytest.FixtureRequest) -> None:
    """All tests together take longer than an hour, so a day can end between the start and a test, or during one."""
    if not hasattr(request.module, "TODAY"):
        return
    now = datetime.now()
    left = 86400 - (now - now.replace(hour=0, minute=0, second=0, microsecond=0)).total_seconds()
    if left < 30:
        time.sleep(left + 0.1)
    request.module.TODAY = date.today()


@pytest.fixture(autouse=True)
def _quick_passwords(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """A real hash takes a tenth of a second on purpose, and thousands of tests log in. Tests about passwords keep the real one."""
    if request.node.get_closest_marker("real_passwords") is None:
        for record in (auth.SCRYPT, auth._NOBODY):
            monkeypatch.setitem(record, "n", 2**4)


@pytest.fixture(autouse=True)
def _no_loss_of_power(monkeypatch: pytest.MonkeyPatch) -> None:
    """Forcing thousands of small files to the disk takes most of the time, and only matters if the computer goes off."""
    monkeypatch.setattr(os, "fsync", lambda number: None)
    monkeypatch.setattr("veil.core.database.SAFETY", "OFF")


@pytest.fixture(autouse=True)
def _private_key_store(monkeypatch: pytest.MonkeyPatch) -> None:
    """Never touch the real key store of the person who runs the tests."""
    monkeypatch.setenv("VEIL_KEY_STORE", "file")


class Screen:
    """Stands for the screen of this computer. No test shows a message to the person who runs it."""

    def __init__(self) -> None:
        self.shown: list[tuple[str, str]] = []
        self.problem = ""

    def works(self) -> bool:
        return True

    def show(self, title: str, text: str) -> None:
        if self.problem:
            raise Problem(self.problem)
        self.shown.append((title, text))


@pytest.fixture(autouse=True)
def screen(monkeypatch: pytest.MonkeyPatch) -> Screen:
    found = Screen()
    monkeypatch.setattr("veil.core.notifications.host.for_this_system", lambda: found)
    return found


class CalmSenses(SystemSenses):
    """The computer has time, however busy the tests keep it."""

    def processor(self) -> None:
        return None

    def load(self) -> None:
        return None

    def graphics(self) -> None:
        return None

    def memory(self) -> None:
        return None

    def full_screen(self) -> bool:
        return False


@pytest.fixture(autouse=True)
def _calm_computer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("veil.app.Governor", partial(Governor, senses=CalmSenses()))


@pytest.fixture(autouse=True)
def _packaged_parts(monkeypatch: pytest.MonkeyPatch) -> None:
    """With VEIL_TEST_PROGRAM, the parts of an installed Veil do the work instead of the source files."""
    if program := os.environ.get("VEIL_TEST_PROGRAM"):

        def command(script: Path, options: list[str]) -> list[str]:
            monkeypatch.setattr(packaged, "is_packaged", lambda: True)
            return [program, *packaged.part_command(script, options)[1:]]

        for module in ("contract", "workers"):
            monkeypatch.setattr(f"veil.core.{module}.part_command", command)


@pytest.fixture
def web() -> Iterator[FakeWeb]:
    fake = FakeWeb()
    yield fake
    fake.close()


@pytest.fixture
def folders(tmp_path: Path) -> Folders:
    base = tmp_path / "veil"
    return Folders(base / "data", base / "cache", base / "logs", base / "data")


@pytest.fixture
def veil(folders: Folders, web: FakeWeb, monkeypatch: pytest.MonkeyPatch) -> Iterator[Application]:
    """The app with the example sources. Its internet is the fake web."""
    monkeypatch.setattr(BooruAddon, "min_interval", 0.0)
    monkeypatch.setattr("veil.addons.booru.client.KEYED_API_MIN_INTERVAL", 0.0)
    app = Application(folders, outbound=web.client(), announce=lambda code: None)
    sources = booru_of(app).sources
    sources.add([definition(name) for name in SOURCES if name != "local"])
    sources.set_credentials("keyed", SOURCES["keyed"]["user_id"], SOURCES["keyed"]["api_key"])
    app.start()
    yield app
    app.close()


def booru_of(app: Application) -> BooruAddon:
    addon = app.addons.addons["booru"]
    assert isinstance(addon, BooruAddon)
    return addon


@pytest.fixture
def booru(veil: Application) -> BooruAddon:
    return booru_of(veil)


@pytest.fixture
def gallery(veil: Application, tmp_path: Path) -> GalleryAddon:
    """The gallery with an empty folder."""
    addon = veil.addons.addons["gallery"]
    assert isinstance(addon, GalleryAddon)
    (tmp_path / "media").mkdir()
    addon.context.settings.set("folders", [str(tmp_path / "media")])
    return addon


Serve = Callable[[Application], Browser]


@pytest.fixture
def serve() -> Iterator[Serve]:
    """Run apps as real servers on free ports."""
    running: list[tuple[Any, threading.Thread]] = []

    def start(app: Application) -> Browser:
        server = app.listen(0)
        thread = threading.Thread(target=server.run)
        thread.start()
        running.append((server, thread))
        return Browser(server.port)

    yield start
    for server, thread in running:
        server.stop()
        thread.join(10)
        assert not thread.is_alive(), "the server did not stop"


@pytest.fixture
def server(veil: Application, serve: Serve) -> Browser:
    return serve(veil)


@pytest.fixture
def browser(veil: Application, server: Browser) -> Browser:
    """A logged-in browser."""
    veil.owner.set(PASSWORD)
    server.login()
    return server


@pytest.fixture(autouse=True)
def no_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test opens a browser on the screen of whoever runs the tests."""
    from veil.security import window

    monkeypatch.setattr(window, "installed_browser", lambda: None)


@pytest.fixture(autouse=True)
def no_tailscale(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test asks or changes the Tailscale of whoever runs the tests."""
    monkeypatch.setattr("veil.core.tailnet.find_binary", lambda name: None)
    monkeypatch.setattr("veil.core.tailnet._usual_places", lambda: [])


@pytest.fixture(autouse=True)
def no_graphics_card(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests behave the same on every computer. Those about graphics cards bring their own."""
    monkeypatch.setattr(graphics, "may_have_card", lambda: False)


@pytest.fixture(autouse=True)
def patient_search(monkeypatch: pytest.MonkeyPatch) -> None:
    """A slow computer may take longer than people want to wait. One test in test_finding.py looks at that, with its own clock."""
    monkeypatch.setattr("veil.core.finding.PATIENCE", 600.0)
