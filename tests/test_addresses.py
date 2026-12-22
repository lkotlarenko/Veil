# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import ipaddress

import pytest

from tests.helpers import Browser
from veil import app as veil_app
from veil.app import Application
from veil.core.addresses import MAX_ADDRESSES, Connection, best_first, network_addresses

WIFI = Connection("192.168.1.20")
VPN = Connection("10.99.0.7", tunnel=True, virtual=True)
CONTAINERS = Connection("172.17.0.1", virtual=True)


@pytest.mark.parametrize("route", [VPN.address, WIFI.address, ""])
def test_a_vpn_or_containers_never_hide_the_wifi(route: str) -> None:
    assert best_first([CONTAINERS, VPN, WIFI], route) == [WIFI.address, CONTAINERS.address, VPN.address]


def test_with_several_networks_the_one_with_internet_comes_first() -> None:
    cable = Connection("192.168.5.3")
    assert best_first([WIFI, cable], cable.address) == [cable.address, WIFI.address]


def test_addresses_nobody_else_can_use_are_left_out() -> None:
    useless = [Connection("127.0.0.1"), Connection("169.254.3.4"), Connection("0.0.0.0")]  # noqa: S104
    assert best_first(useless, "") == []
    assert len(best_first([Connection(f"10.0.0.{n}") for n in range(1, 60)], "")) == MAX_ADDRESSES


def test_the_real_system_can_be_asked() -> None:
    for address in network_addresses():
        assert not ipaddress.ip_address(address).is_loopback


def test_another_address_can_be_tried(
    veil: Application, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(veil_app, "network_addresses", lambda: ["192.168.1.20", "10.0.0.5"])
    monkeypatch.setattr(type(veil.network), "host", "0.0.0.0")  # noqa: S104 - nothing listens there
    monkeypatch.setattr(type(veil.network), "allowed", True)
    shown = [browser.post("/api/pairing", {"turn": turn}).json for turn in range(3)]
    assert [reply["address"].split("/")[2].split(":")[0] for reply in shown] == [
        "192.168.1.20", "10.0.0.5", "192.168.1.20",
    ]  # fmt: skip
    assert shown[0]["more"] is True
    assert browser.post("/api/pairing", {"turn": -1}).status == 400
    assert browser.post("/api/pairing", {"turn": "https://example.org"}).status == 400
