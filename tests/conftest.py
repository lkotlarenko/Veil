# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared fixtures. Tests may only talk to servers they start on loopback."""

from __future__ import annotations

import ipaddress
import json
import socket
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import EXAMPLE, PASSWORD, SOURCES, Browser, FakeWeb
from veil_media.application import Application
from veil_media.config import ConfigStore
from veil_media.security.auth import OwnerPassword
from veil_media.web import VeilServer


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
        if isinstance(address, tuple) and not _is_loopback(address[0]):
            raise AssertionError(f"Test tried to connect to {address[0]}")
        real_connect(self, address)

    def getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
        if not _is_loopback(host):
            raise AssertionError(f"Test tried to look up {host}")
        return real_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)


@pytest.fixture
def config_file(tmp_path: Path) -> Path:
    path = tmp_path / "sources.json"
    path.write_text(json.dumps(SOURCES), encoding="utf-8")
    return path


@pytest.fixture
def web() -> Iterator[FakeWeb]:
    fake = FakeWeb()
    yield fake
    fake.close()


@pytest.fixture
def veil(config_file: Path, tmp_path: Path, web: FakeWeb) -> Iterator[Application]:
    """The app with the example sources. Its internet is the fake web."""
    app = Application(
        ConfigStore(config_file, EXAMPLE),
        OwnerPassword(tmp_path / "data"),
        tmp_path / "scratch",
        outbound=web.client(),
        announce=lambda code: None,
        min_interval=0,
    )
    for client in app.registry.clients.values():
        client.min_interval = 0
    yield app
    app.close()


@pytest.fixture
def server(veil: Application) -> Iterator[Browser]:
    running = VeilServer(("127.0.0.1", 0), veil)
    thread = threading.Thread(target=running.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    yield Browser(running.policy.port)
    running.shutdown()
    running.server_close()
    thread.join(5)


@pytest.fixture
def browser(veil: Application, server: Browser) -> Browser:
    """A logged-in browser."""
    veil.owner.set(PASSWORD)
    server.login()
    return server
