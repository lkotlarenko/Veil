# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Another port, the choices that count before the database is open, and the hidden icon."""

from __future__ import annotations

import json
import random
import socket
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from tests.conftest import Serve
from tests.helpers import PASSWORD, Browser, wait_for
from veil import network as network_module
from veil.app import Application
from veil.core.errors import Problem
from veil.core.start_options import DEFAULT_PORT, FILE, StartOptions, check_port


def free_port() -> int:
    """A free port below those that the system lends to programs."""
    for port in random.sample(range(20000, 30000), 50):
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)):
                return port
    raise AssertionError("no free port")


@pytest.fixture
def owner(veil: Application, serve: Serve) -> Browser:
    veil.owner.set(PASSWORD)
    browser = serve(veil)
    browser.login()
    return browser


def at(browser: Browser, port: int) -> Browser:
    """The same browser at another port. A cookie does not know ports."""
    moved = Browser(port)
    moved.cookie, moved.csrf = browser.cookie, browser.csrf
    return moved


def test_veil_moves_and_nobody_has_to_log_in_again(veil: Application, owner: Browser) -> None:
    old, new = owner.port, free_port()
    assert owner.post("/api/handover", {"items": {"veil.prefs": '{"theme":"dark"}'}}).status == 200
    reply = owner.post("/api/port", {"port": new})
    assert (reply.status, reply.json["port"], reply.json["usual_port"]) == (200, new, new)
    moved = at(owner, new)
    assert moved.get("/api/handover").json["items"] == {"veil.prefs": '{"theme":"dark"}'}
    assert moved.get("/api/handover").json["items"] == {}, "only once"
    assert moved.post("/api/logout-all").status == 200
    assert veil.local_url.endswith(f":{new}/")
    assert StartOptions.read(veil.folders.data).port == new, "the next start uses it too"
    # Whoever still opens the old address is led to the new one.
    reply = owner.get("/")
    assert (reply.status, reply.headers["Location"]) == (307, f"http://127.0.0.1:{new}/")
    assert owner.get("/", Host=f"evil.example:{old}").status == 403
    assert owner.get("/", Host=f"evil.example:{new}").status == 403


def test_the_old_port_is_given_up_after_a_while(
    veil: Application, owner: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(network_module, "KEEP_OLD_PORT", 0.2)
    old, new = owner.port, free_port()
    assert owner.post("/api/port", {"port": new}).status == 200
    wait_for(lambda: not veil.server.old_port)

    def is_free() -> bool:
        with socket.socket() as probe:
            return probe.connect_ex(("127.0.0.1", old)) != 0

    wait_for(is_free)
    moved = at(owner, new)
    assert moved.get("/api/addons").status == 200
    assert moved.get("/", Host=f"127.0.0.1:{old}").status == 403


def test_a_page_at_the_old_port_cannot_change_things_at_the_new_one(owner: Browser) -> None:
    old, new = owner.port, free_port()
    owner.post("/api/port", {"port": new})
    moved = at(owner, new)
    origin: dict[str, str | None] = {"Origin": f"http://127.0.0.1:{old}"}
    assert moved.send("POST", "/api/logout-all", {}, origin).status == 403
    assert moved.get("/api/addons", Sec_Fetch_Site="same-site").status == 403


def test_veil_can_move_back(veil: Application, owner: Browser) -> None:
    old, new = owner.port, free_port()
    owner.post("/api/port", {"port": new})
    moved = at(owner, new)
    veil.server.listen_on("127.0.0.1", old, 60)
    assert veil.server.port == old
    assert owner.get("/api/addons").status == 200
    assert moved.get("/").headers["Location"] == f"http://127.0.0.1:{old}/"


def test_a_taken_port_changes_nothing_and_a_free_one_is_named(veil: Application, owner: Browser) -> None:
    wanted = free_port()
    with socket.create_server(("127.0.0.1", wanted)):
        reply = owner.post("/api/port", {"port": wanted})
    assert reply.status == 409
    assert reply.json["error"].startswith(f"Another program is using {wanted}. ")
    assert "is free" in reply.json["error"]
    assert veil.server.port == owner.port
    assert StartOptions.read(veil.folders.data) == StartOptions()
    assert owner.get("/api/addons").status == 200


@pytest.mark.parametrize(
    "port", [0, 80, 443, 1023, 49152, 65536, -1, 6000, 6667, 10080, "9000", 9000.0, True, None]
)
def test_unsafe_ports_are_refused(veil: Application, owner: Browser, port: object) -> None:
    assert owner.post("/api/port", {"port": port}).status == 400
    assert not (veil.folders.data / FILE).exists()


def test_a_port_from_the_command_line_stays(veil: Application, owner: Browser) -> None:
    veil.network.fixed_port = True
    assert owner.get("/api/network").json["can_change_port"] is False
    assert owner.post("/api/port", {"port": free_port()}).status == 400


def test_the_network_switch_ends_the_old_port(veil: Application, owner: Browser) -> None:
    new = free_port()
    owner.post("/api/port", {"port": new})
    veil.network.switch(True)
    assert veil.server.old_port == 0
    assert (veil.server.host, veil.server.port) == ("0.0.0.0", new)


def test_links_for_phones_follow(veil: Application, owner: Browser, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(network_module, "EVERYWHERE", "127.0.0.1")
    monkeypatch.setattr(network_module, "network_addresses", lambda: ["192.0.2.7"])
    veil.network.switch(True)
    new = free_port()
    owner.post("/api/port", {"port": new})
    links = [urlsplit(link).port for link in veil.network.links()]
    assert links and set(links) == {new}


# --- The file ---


def test_the_choices_survive_and_the_usual_port_is_no_choice(tmp_path: Path) -> None:
    options = StartOptions.read(tmp_path).write(tmp_path, port=9000)
    options.write(tmp_path, icon=False)
    assert StartOptions.read(tmp_path) == StartOptions(9000, False)
    assert StartOptions().usual_port == DEFAULT_PORT


@pytest.mark.parametrize(
    "content",
    [
        "",
        "[]",
        "null",
        "{",
        '{"port": 80, "icon": 0}',
        '{"port": "9000"}',
        '{"port": true}',
        "[" * 5000,
        "\0",
    ],
)
def test_a_damaged_file_never_stops_the_start(tmp_path: Path, content: str) -> None:
    (tmp_path / FILE).write_text(content)
    assert StartOptions.read(tmp_path) == StartOptions()


def test_a_port_is_checked() -> None:
    assert check_port(DEFAULT_PORT) == DEFAULT_PORT
    with pytest.raises(Problem, match="Browsers refuse"):
        check_port(6666)


# --- The icon ---


def test_the_icon_can_be_hidden(veil: Application, owner: Browser) -> None:
    assert owner.get("/api/startup").json["icon"] is None, "without an icon there is nothing to hide"
    veil.has_icon = True
    changes: list[bool] = []
    veil.listeners.append(lambda: changes.append(veil.options.icon))
    assert owner.post("/api/icon", {"enabled": False}).json["icon"] is False
    assert owner.post("/api/icon", {"enabled": "no"}).status == 400
    assert changes == [False]
    assert json.loads((veil.folders.data / FILE).read_text())["icon"] is False
