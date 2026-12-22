# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Requests against a real server on loopback."""

from __future__ import annotations

import http.client
import json
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

import app
import release_pack
from veil_media import __version__

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def port(configured: Path) -> Iterator[int]:
    server = app.VeilServer(("127.0.0.1", 0), app.Handler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()
    thread.join(5)


def request(
    port: int, method: str, path: str, body: Any = None, **headers: str
) -> tuple[int, dict[str, str], bytes]:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    connection.request(method, path, None if body is None else json.dumps(body), headers)
    response = connection.getresponse()
    result = response.status, dict(response.getheaders()), response.read()
    connection.close()
    return result


def test_page_and_assets_are_served_with_one_version(port: int) -> None:
    status, _headers, body = request(port, "GET", "/")
    assert status == 200
    assert f"app.js?v={__version__}".encode() in body
    assert b"__VEIL_VERSION__" not in body
    status, headers, _body = request(port, "GET", f"/app.js?v={__version__}")
    assert status == 200
    assert "immutable" in headers["Cache-Control"]


@pytest.mark.parametrize(
    "path", ["/sources.json", "/static/../sources.json", "/static/%2e%2e/app.py", "/../app.py"]
)
def test_private_files_are_not_served(port: int, path: str) -> None:
    assert request(port, "GET", path)[0] == 404


def test_public_source_list_has_no_credentials(port: int) -> None:
    _status, _headers, body = request(port, "GET", "/api/bootstrap")
    assert {source["id"] for source in json.loads(body)["sources"]} == {"gallery", "openapi", "keyed"}
    assert b"test-key" not in body


def test_changes_need_the_token(port: int) -> None:
    assert request(port, "POST", "/api/sources/remove", {"id": "gallery"})[0] == 403
    token = json.loads(request(port, "GET", "/api/bootstrap")[2])["token"]
    status, _headers, body = request(
        port, "POST", "/api/sources/remove", {"id": "gallery"}, **{"X-Veil-Media-Token": token}
    )
    assert status == 200, body
    assert "gallery" not in app.SOURCE_CLIENTS


def test_download_names_are_safe_in_headers() -> None:
    header = app.Handler._content_disposition("video \N{CRAB}.mp4", True)
    assert header.isascii()
    assert 'filename="video _.mp4"' in header
    assert "filename*=UTF-8''video%20%F0%9F%A6%80.mp4" in header


def test_command_line() -> None:
    shown = subprocess.run(
        [sys.executable, str(ROOT / "app.py"), "--help"], capture_output=True, text=True, check=True
    )
    assert "--debug" in shown.stdout
    refused = subprocess.run(
        [sys.executable, str(ROOT / "app.py"), "--host", "0.0.0.0"],  # noqa: S104
        capture_output=True,
        text=True,
        check=False,
    )
    assert refused.returncode != 0
    assert "Refusing" in refused.stderr


def test_a_fresh_release_starts_without_any_source(tmp_path: Path) -> None:
    for relative in release_pack.release_files(ROOT):
        (tmp_path / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / relative, tmp_path / relative)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    process = subprocess.Popen([sys.executable, "app.py", "--port", str(port)], cwd=tmp_path)
    try:
        for _ in range(100):
            try:
                assert request(port, "GET", "/")[0] == 200
                break
            except OSError:
                assert process.poll() is None
                time.sleep(0.1)
        else:
            pytest.fail("The server did not start")
        assert (tmp_path / "sources.json").is_file()
    finally:
        process.terminate()
        process.wait(10)
