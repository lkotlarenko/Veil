# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A window of the installed browser, in which a person passes the check of a website.

Veil passes no check itself: it opens the page, waits, and takes over one cookie when the site has set it. The
browser starts with an empty profile, so it knows nothing of the person, and everything it loads goes through
``proxy.py``. The profile is deleted as soon as the window closes.
"""

from __future__ import annotations

import base64
import json
import os
import secrets
import shutil
import socket
import sqlite3
import struct
import sys
import time
from collections.abc import Callable, Mapping
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Literal

from veil.core.browser import screen_environment
from veil.core.process import find_binary, window
from veil.security.outbound import OutboundClient
from veil.security.proxy import PublicProxy

LOOK_EVERY = 1.0  # Only while the window is open.
MAX_BYTES = 512 * 1024**2
MAX_MESSAGE = 4 * 1024**2
MAX_COOKIES_FILE = 64 * 1024**2
CONNECT = 3.0

# Name, program on Linux, places on Windows and on macOS. The first one that is installed is used.
_KNOWN: tuple[tuple[str, Literal["chromium", "firefox"], tuple[str, ...], str, str], ...] = (
    ("Google Chrome", "chromium", ("google-chrome-stable", "google-chrome"), "Google/Chrome/Application/chrome.exe", "Google Chrome.app/Contents/MacOS/Google Chrome"),
    ("Microsoft Edge", "chromium", ("microsoft-edge-stable", "microsoft-edge"), "Microsoft/Edge/Application/msedge.exe", "Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
    ("Chromium", "chromium", ("chromium", "chromium-browser"), "Chromium/Application/chrome.exe", "Chromium.app/Contents/MacOS/Chromium"),
    ("Brave", "chromium", ("brave-browser", "brave"), "BraveSoftware/Brave-Browser/Application/brave.exe", "Brave Browser.app/Contents/MacOS/Brave Browser"),
    ("Firefox", "firefox", ("firefox",), "Mozilla Firefox/firefox.exe", "Firefox.app/Contents/MacOS/firefox"),
)  # fmt: skip


@dataclass(frozen=True)
class InstalledBrowser:
    name: str
    kind: Literal["chromium", "firefox"]
    path: Path


@dataclass(frozen=True)
class Passed:
    """What the site gave to whoever passed its check."""

    agent: str
    value: str


def _locked_in(path: Path) -> bool:
    """Whether this is a Snap, which cannot open a profile that it is given."""
    try:
        if "/snap/" in str(path.resolve()):
            return True
        with path.open("rb") as file:
            start = file.read(4096)
        return start.startswith(b"#!") and b"/snap/" in start
    except OSError:
        return True


def installed_browser() -> InstalledBrowser | None:
    for name, kind, commands, windows, mac in _KNOWN:
        if sys.platform == "linux":
            found = next((path for command in commands if (path := find_binary(command))), None)
            if found is not None and _locked_in(found):
                continue
        else:
            places = (
                [Path(os.environ[key]) / windows for key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA") if os.environ.get(key)]
                if sys.platform == "win32" else [Path("/Applications") / mac, Path.home() / "Applications" / mac]
            )  # fmt: skip
            found = next((place for place in places if place.is_file()), None)
        if found is not None:
            return InstalledBrowser(name, kind, found)
    return None


def pass_check(
    browser: InstalledBrowser, url: str, cookie: str, belongs: Callable[[str], bool], *, outbound: OutboundClient, folder: Path,
    timeout: float, pause: Callable[[float], None], on_open: Callable[[Callable[[], None]], None] = lambda stop: None,
    options: tuple[str, ...] = (),
) -> Passed | None:  # fmt: skip
    """Open an address and wait for ``cookie`` from a host that ``belongs`` to the site.

    ``pause`` waits, and may raise to give up. The answer is nothing if the person closed the window or the time is over.
    """
    end = time.monotonic() + timeout
    with (
        TemporaryDirectory(prefix="window-", dir=folder, ignore_cleanup_errors=True) as place,
        # A browser would ask the person for a password of the proxy.
        PublicProxy(outbound, max_bytes=MAX_BYTES, login=False) as proxy,
    ):
        profile = Path(place)
        command = _chromium(profile, proxy.port) if browser.kind == "chromium" else _firefox(profile, proxy.port)  # fmt: skip
        look = _chromium_cookies if browser.kind == "chromium" else _firefox_cookies
        environment = {**screen_environment(), "MOZ_CRASHREPORTER_DISABLE": "1"}
        environment.pop("BROWSER", None)
        with window(browser.path, [*command, *options], [url], folder=profile, environment=environment) as opened:  # fmt: skip
            on_open(opened.stop)
            while time.monotonic() < end:
                ended = opened.wait(0) is not None
                for domain, name, value in look(profile):
                    if name == cookie and value and belongs(domain.lstrip(".").lower()) and proxy.agent:
                        return Passed(proxy.agent, value)
                if ended:
                    return None
                pause(LOOK_EVERY)
        return None


# --- Chrome and its relatives ---


def _chromium(profile: Path, port: int) -> list[str]:
    return [
        f"--user-data-dir={profile}", f"--proxy-server=http://127.0.0.1:{port}",
        "--proxy-bypass-list=<-loopback>",  # Also addresses of this computer go to the proxy, which refuses them.
        "--disable-quic", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp", "--remote-debugging-port=0",
        "--no-first-run", "--no-default-browser-check", "--disable-sync", "--disable-extensions", "--disable-background-networking",
        "--disable-component-update", "--password-store=basic", "--use-mock-keychain", "--window-size=960,760", "--new-window",
    ]  # fmt: skip


def _chromium_cookies(profile: Path) -> list[tuple[str, str, str]]:
    """Ask the browser for its cookies. It tells the address for this only in its own profile."""
    try:
        port, path = (profile / "DevToolsActivePort").read_text("ascii").splitlines()[:2]
        with socket.create_connection(("127.0.0.1", int(port)), CONNECT) as connection:
            answer = _ask(connection, int(port), path, {"id": 1, "method": "Storage.getCookies"})
        return [
            (str(item["domain"]), str(item["name"]), str(item["value"]))
            for item in answer["result"]["cookies"]
        ]
    except (OSError, ValueError, KeyError, TypeError):
        return []  # It is still starting, or closing.


def _ask(connection: socket.socket, port: int, path: str, question: Mapping[str, Any]) -> dict[str, Any]:
    """One question over a WebSocket. Chrome offers its answers in no other way."""
    key = base64.b64encode(secrets.token_bytes(16)).decode()
    connection.sendall(
        f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode("ascii")
    )
    with connection.makefile("rb") as stream:
        if b" 101 " not in stream.readline(1000):
            raise ValueError("This is no WebSocket.")
        while stream.readline(8192).strip():
            pass
        data, mask = json.dumps(question).encode(), secrets.token_bytes(4)
        if len(data) > 125:
            raise ValueError("This question is too long.")
        connection.sendall(bytes([0x81, 0x80 | len(data)]) + mask + bytes(byte ^ mask[at % 4] for at, byte in enumerate(data)))  # fmt: skip
        text = b""
        while True:
            head = stream.read(2)
            if len(head) < 2:
                raise ValueError("The answer is not complete.")
            size = head[1] & 0x7F
            if size > 125:
                kind, length = ("!H", 2) if size == 126 else ("!Q", 8)
                size = struct.unpack(kind, stream.read(length))[0]
            if len(text) + size > MAX_MESSAGE:
                raise ValueError("The answer is too long.")
            part = stream.read(size)
            if head[0] & 0x0F <= 2:  # Text, or the rest of it. Everything else is about the connection.
                text += part
                if head[0] & 0x80:
                    found = json.loads(text)
                    text = b""
                    if isinstance(found, dict) and found.get("id") == question["id"]:
                        return found


# --- Firefox ---

_CALM = {
    "network.http.http3.enable": False, "media.peerconnection.enabled": False, "network.trr.mode": 5,
    "network.proxy.type": 1, "network.proxy.share_proxy_settings": True, "network.proxy.no_proxies_on": "",
    "network.proxy.allow_hijacking_localhost": True, "network.proxy.failover_direct": False,
    "network.captive-portal-service.enabled": False, "network.connectivity-service.enabled": False,
    "browser.aboutwelcome.enabled": False, "browser.startup.homepage_override.mstone": "ignore", "browser.startup.page": 0,
    "browser.shell.checkDefaultBrowser": False, "browser.sessionstore.resume_from_crash": False,
    "datareporting.policy.dataSubmissionEnabled": False, "datareporting.healthreport.uploadEnabled": False,
    "toolkit.telemetry.enabled": False, "toolkit.telemetry.reportingpolicy.firstRun": False, "termsofuse.acceptedVersion": 999,
    "app.normandy.enabled": False, "extensions.getAddons.cache.enabled": False, "extensions.update.enabled": False,
}  # fmt: skip


def _firefox(profile: Path, port: int) -> list[str]:
    wishes = {
        **_CALM, "network.proxy.http": "127.0.0.1", "network.proxy.http_port": port, "network.proxy.ssl": "127.0.0.1",
        "network.proxy.ssl_port": port,
    }  # fmt: skip
    lines = [f"user_pref({json.dumps(name)}, {json.dumps(value)});\n" for name, value in wishes.items()]
    (profile / "user.js").write_text("".join(lines), "utf-8")
    waits = ["-wait-for-browser"] if sys.platform == "win32" else []
    return ["-no-remote", "-new-instance", *waits, "-profile", str(profile)]


def _firefox_cookies(profile: Path) -> list[tuple[str, str, str]]:
    """Read a copy of the file in which Firefox keeps its cookies."""
    try:
        with TemporaryDirectory(prefix="look-", dir=profile, ignore_cleanup_errors=True) as place:
            for name in ("cookies.sqlite", "cookies.sqlite-wal"):
                file = profile / name
                if file.is_file() and file.stat().st_size <= MAX_COOKIES_FILE:
                    shutil.copyfile(file, Path(place) / name)
            with closing(sqlite3.connect(Path(place) / "cookies.sqlite")) as database:
                return [
                    (str(host), str(name), str(value))
                    for host, name, value in database.execute("SELECT host, name, value FROM moz_cookies")
                ]
    except (OSError, sqlite3.Error):
        return []  # It is still starting, or writing.
