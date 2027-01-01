# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Veil must know trusted authorities on every system, also where its own OpenSSL looks in the wrong place."""

from __future__ import annotations

import http.server
import json
import os
import ssl
import subprocess
import sys
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.local_server import LocalServer
from veil.security import trust
from veil.security.tls import CertificateManager

ROOT = Path(__file__).parents[1]


class Memory(dict[str, str]):
    def set(self, name: str, value: str) -> None:
        self[name] = value


@pytest.fixture
def lost(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An OpenSSL that was built for another system: its own places do not exist here."""
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "nowhere.pem"))
    monkeypatch.setenv("SSL_CERT_DIR", str(tmp_path / "nowhere"))
    return tmp_path


@pytest.mark.skipif(sys.platform == "win32", reason="Windows does not use files")
def test_without_help_nobody_would_be_trusted(lost: Path) -> None:
    assert ssl.create_default_context().get_ca_certs() == []


def test_the_list_of_the_system_is_found_elsewhere(lost: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(trust, "SYSTEM_FILES", (str(lost / "missing"), str(trust._bundled())))
    context = trust.client_context()
    assert len(context.get_ca_certs()) > 50
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
    assert context.minimum_version == ssl.TLSVersion.TLSv1_2


def test_the_bundled_list_is_the_last_help(lost: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (lost / "empty.pem").write_text("nothing")
    monkeypatch.setattr(trust, "SYSTEM_FILES", (str(lost / "empty.pem"), str(lost)))
    assert trust.authority_file() == trust._bundled()
    assert len(trust.client_context().get_ca_certs()) > 50


@pytest.mark.skipif(sys.platform != "linux", reason="Windows and macOS always get the bundled list too")
def test_what_the_system_says_wins(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Somebody who only trusts one authority gets no others from Veil."""
    manager = CertificateManager(Memory(), tmp_path, lambda: [])  # type: ignore[arg-type]
    only = tmp_path / "only.pem"
    only.write_bytes(manager.authority_pem())
    monkeypatch.setenv("SSL_CERT_FILE", str(only))
    monkeypatch.setenv("SSL_CERT_DIR", str(tmp_path / "nowhere"))
    assert len(trust.client_context().get_ca_certs()) == 1
    assert trust.authority_file() == only


@pytest.fixture
def website(tmp_path: Path) -> Iterator[tuple[int, Path]]:
    """A server on this computer that proves to be ``site.internal``. Returns its port and its authority."""
    manager = CertificateManager(Memory(), tmp_path, lambda: ["site.internal"])  # type: ignore[arg-type]

    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(204)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = LocalServer(("127.0.0.1", 0), Page)
    server.socket = manager.context("127.0.0.1").wrap_socket(server.socket, server_side=True)
    authority = tmp_path / "authority.pem"
    authority.write_bytes(manager.authority_pem())
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    yield server.server_address[1], authority
    server.shutdown()
    thread.join()
    server.server_close()


def test_the_name_is_checked_although_the_address_is_fixed(website: tuple[int, Path]) -> None:
    """The same questions go to an installed Veil, see tests/installed.py."""
    port, authority = website

    def ask(name: str, file: Path | None) -> dict[str, object]:
        environment = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "SSL_CERT_FILE": str(file or "")}
        command = [sys.executable, "-m", "veil.security.trust_check", name, "127.0.0.1", str(port)]
        done = subprocess.run(command, env=environment, capture_output=True, timeout=60, check=True)
        return dict(json.loads(done.stdout))

    assert ask("site.internal", authority)["status"] == 204
    assert ask("other.internal", authority)["problem"] == "The certificate of other.internal is not valid."
    unknown = ask("site.internal", None)
    assert unknown["problem"] == "The certificate of site.internal is not valid."
