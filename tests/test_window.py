# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A window of a real browser, in which somebody passes the check of a site. The site is a small one of the tests."""

from __future__ import annotations

import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tests.helpers import Answer, FakeWeb, Seen
from veil.core import process
from veil.security import window
from veil.security.window import Found, InstalledBrowser, Passed, installed_browser, pass_check, sign_in

HEADLESS = {"chromium": ("--headless", "--no-sandbox"), "firefox": ("-headless",)}
YEAR = "Max-Age=31536000; Path=/"


def _firefox() -> InstalledBrowser | None:
    found = process.find_binary("firefox")
    return (
        None if found is None or window._locked_in(found) else InstalledBrowser("Firefox", "firefox", found)
    )


@pytest.fixture(params=["chromium", "firefox"])
def program(request: pytest.FixtureRequest) -> InstalledBrowser:
    if request.param == "firefox":
        if (firefox := _firefox()) is None:
            pytest.skip("Firefox is not installed.")
        return firefox
    # Only the small variant without a screen is installed for the tests. Another test may be using Playwright here already.
    ask = "from playwright.sync_api import sync_playwright as p\nwith p() as engine: print(engine.chromium.executable_path)"
    asked = subprocess.run([sys.executable, "-c", ask], capture_output=True, text=True, timeout=60)
    if asked.returncode:
        pytest.skip("Playwright is not installed.")
    path = Path(asked.stdout.strip())
    names = {"chrome-headless-shell", "chrome-headless-shell.exe", "headless_shell"}
    small = [file for file in path.parents[2].glob("chromium_headless_shell-*/*/*") if file.name in names]
    return InstalledBrowser("Chromium", "chromium", small[-1] if small else path)


def _open(program: InstalledBrowser, web: FakeWeb, folder: Path, **more: Any) -> Passed | None:
    wishes: dict[str, Any] = {"timeout": 40.0, "pause": time.sleep, "options": HEADLESS[program.kind], **more}
    return pass_check(
        program, "http://comics.example/", "cf_clearance", lambda host: host == "comics.example", outbound=web.client(),
        folder=folder, **wishes,
    )  # fmt: skip


@pytest.mark.alone
def test_the_cookie_and_the_name_of_the_browser_are_taken_over(
    program: InstalledBrowser, web: FakeWeb, tmp_path: Path
) -> None:
    """The page asks for something that the person does, and then sets the cookie."""
    html = {"Content-Type": "text/html"}
    script = b"<script>setTimeout(() => { location = '/passed'; }, 1500)</script>"
    # A page that looks around finds nothing of this computer.
    other = "<img src='http://127.0.0.1:9/x'><img src='http://other.example/x'>"
    web.pages["comics.example/"] = Answer(200, {**html, "Set-Cookie": f"other=1; {YEAR}"}, script)
    web.pages["comics.example/passed"] = Answer(200, {**html, "Set-Cookie": f"cf_clearance=good; {YEAR}"}, other.encode())  # fmt: skip
    web.pages["other.example/x"] = Answer(200, {"Set-Cookie": f"cf_clearance=strange; {YEAR}"})
    # Both tries together have to fit into the minute that a test may take.
    passed = _open(program, web, tmp_path, timeout=22.0)
    if passed is None:
        # The browser itself was stuck, or got to the check too late to write down its cookie.
        passed = _open(program, web, tmp_path, timeout=22.0)
    assert passed is not None and passed.value == "good", [item.path for item in web.requests]
    seen = next(item for item in web.requests if item.path == "/passed")
    assert passed.agent == seen.headers["User-Agent"] and "Mozilla/5.0" in passed.agent
    assert list(tmp_path.iterdir()) == [], "the profile is gone"
    assert all(item.host != "127.0.0.1:9" for item in web.requests)


def test_other_sites_cannot_give_the_cookie(program: InstalledBrowser, web: FakeWeb, tmp_path: Path) -> None:
    def other(seen: Seen) -> Answer:
        return Answer(200, {"Set-Cookie": f"cf_clearance=strange; {YEAR}"})

    web.pages["other.example"] = other
    web.pages["comics.example/"] = Answer(200, {"Content-Type": "text/html"}, b"<iframe src='http://other.example/'></iframe>")  # fmt: skip
    assert _open(program, web, tmp_path, timeout=8.0) is None
    assert list(tmp_path.iterdir()) == []


def test_giving_up_closes_everything(program: InstalledBrowser, web: FakeWeb, tmp_path: Path) -> None:
    stops: list[Callable[[], None]] = []
    looked = 0

    def pause(seconds: float) -> None:
        nonlocal looked
        looked += 1
        if looked == 3:
            stops[0]()  # Like somebody who closes the window.
        time.sleep(seconds)

    begun = time.monotonic()
    assert _open(program, web, tmp_path, pause=pause, on_open=stops.append) is None
    assert time.monotonic() - begun < 20 and list(tmp_path.iterdir()) == []

    class Cancelled(Exception):
        pass

    def cancel(seconds: float) -> None:
        raise Cancelled

    with pytest.raises(Cancelled):
        _open(program, web, tmp_path, pause=cancel)
    assert list(tmp_path.iterdir()) == []


def test_a_snap_is_not_used(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """It cannot open the folder that it is given."""
    program = tmp_path / "firefox"
    program.write_text("#!/bin/sh\nexec /snap/bin/firefox\n")
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(window, "find_binary", lambda name: program if name == "firefox" else None)
    assert installed_browser() is None
    program.write_text("#!/bin/sh\nexec /usr/lib/firefox/firefox\n")
    found = installed_browser()
    assert found is not None and (found.name, found.path) == ("Firefox", program)


def test_the_browser_has_no_other_way_out(tmp_path: Path) -> None:
    options = window._chromium(tmp_path, 4321)
    assert {
        "--proxy-server=http://127.0.0.1:4321",
        "--proxy-bypass-list=<-loopback>",
        "--disable-quic",
        "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
    } <= set(options)
    assert not any("sandbox" in option or "automation" in option for option in options)
    window._firefox(tmp_path, 4321)
    wishes = (tmp_path / "user.js").read_text()
    for name, value in {
        "network.proxy.http_port": "4321", "network.proxy.ssl_port": "4321", "network.proxy.failover_direct": "false",
        "network.proxy.allow_hijacking_localhost": "true", "network.http.http3.enable": "false",
        "media.peerconnection.enabled": "false",
    }.items():  # fmt: skip
        assert f'user_pref("{name}", {value});' in wishes


@pytest.mark.parametrize("answer", [b"", b"HTTP/1.1 403 No\r\n\r\n", b"HTTP/1.1 101 Yes\r\n\r\n\x81\x7f\xff\xff\xff\xff\xff\xff\xff\xff", b"HTTP/1.1 101 Yes\r\n\r\n\x81\x02[]\x88\x00"])  # fmt: skip
def test_strange_answers_are_no_cookies(answer: bytes, tmp_path: Path) -> None:
    with socket.create_server(("127.0.0.1", 0)) as server:
        (tmp_path / "DevToolsActivePort").write_text(f"{server.getsockname()[1]}\n/devtools/browser/x")
        import threading

        def talk() -> None:
            connection, _address = server.accept()
            with connection:
                connection.sendall(answer)
                connection.shutdown(socket.SHUT_WR)
                while connection.recv(4096):
                    pass

        thread = threading.Thread(target=talk)
        thread.start()
        assert window._chromium_cookies(tmp_path) == []
        thread.join(5)


def test_a_person_signs_in(program: InstalledBrowser, web: FakeWeb, tmp_path: Path) -> None:
    """The cookies of the site are taken over when the person says that they are done."""
    html = {"Content-Type": "text/html"}
    script = (
        b"<script>setTimeout(() => { location = '/home'; }, 500)</script><img src='http://other.example/x'>"
    )
    web.pages["club.example/"] = Answer(200, html, script)
    web.pages["club.example/home"] = Answer(
        200, {**html, "Set-Cookie": f"member=yes; {YEAR}"}, b"Hello <img src='/after'>"
    )
    web.pages["club.example/after"] = Answer(200, {"Content-Type": "image/png"}, b"")
    web.pages["other.example/x"] = Answer(200, {"Set-Cookie": f"strange=1; {YEAR}"})
    begun = time.monotonic()

    def done() -> bool:
        # Only a browser that has read the page, and with it the cookie, asks for its picture.
        seen = any(item.path == "/after" for item in web.requests)
        return seen and time.monotonic() - begun > 6

    signed = sign_in(
        program, "http://club.example/", lambda found: found.fits("club.example"), outbound=web.client(), folder=tmp_path,
        timeout=40.0, pause=time.sleep, done=done, options=HEADLESS[program.kind],
    )  # fmt: skip
    assert signed is not None and [(one.name, one.value) for one in signed.cookies] == [("member", "yes")]
    assert "Mozilla/5.0" in signed.agent and list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("late", [0, 1, 2])
def test_a_cookie_that_arrives_after_the_last_click_counts(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, late: int) -> None:  # fmt: skip
    """Browsers write cookies down a little later. Whoever says at once that they are done must not have to sign in again."""
    looks = 0

    def look(profile: Path) -> list[Found]:
        nonlocal looks
        looks += 1
        return [Found("club.example", "member", "yes")] if looks > late + 1 else []

    @contextmanager
    def opened(*_: object) -> Iterator[window._Visit]:
        proxy: Any = SimpleNamespace(agent="Mozilla/5.0")
        yield window._Visit(look, tmp_path, proxy, SimpleNamespace(wait=lambda seconds: None))

    monkeypatch.setattr(window, "_open", opened)
    signed = sign_in(
        InstalledBrowser("Any", "firefox", tmp_path), "http://club.example/", lambda found: True, outbound=None, folder=tmp_path,  # type: ignore[arg-type]
        timeout=40.0, pause=lambda seconds: None, done=lambda: True,
    )  # fmt: skip
    assert signed is not None and [one.name for one in signed.cookies] == ["member"]


def test_which_hosts_get_a_cookie() -> None:
    wide, narrow = Found(".club.example", "a", "1"), Found("club.example", "a", "1")
    assert wide.fits("club.example") and wide.fits("www.club.example") and narrow.fits("club.example")
    assert not narrow.fits("www.club.example") and not wide.fits("notclub.example")
