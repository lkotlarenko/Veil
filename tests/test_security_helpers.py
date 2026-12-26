# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import logging
import os
from pathlib import Path

import pytest

from veil.core.media_types import safe_media_type
from veil.security.paths import is_safe_relative, new_file_flags, open_regular, resolve_inside, usable_name
from veil.security.redact import RedactingFormatter, redact
from veil.security.requests import RequestPolicy


@pytest.mark.parametrize(
    "path",
    ["/etc/passwd", "\\\\server\\share\\x.jpg", "//server/share/x.jpg", "C:\\x.jpg", "c:x.jpg", "~/x.jpg", "a/../../x.jpg",
     "a\\..\\x.jpg", "..", "", "a\0.jpg", "x" * 5000, None, 7],
)  # fmt: skip
def test_unsafe_paths_never_reach_the_filesystem(
    path: object, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def touched(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("the filesystem was used")

    monkeypatch.setattr(Path, "resolve", touched)
    monkeypatch.setattr(os, "stat", touched)
    assert not is_safe_relative(path)
    assert resolve_inside(tmp_path, path) is None


def test_only_regular_files_are_opened(tmp_path: Path) -> None:
    (tmp_path / "a.jpg").write_bytes(b"abc")
    file, info = open_regular(tmp_path / "a.jpg")
    with file:
        assert (file.read(), info.st_size) == (b"abc", 3)
    if hasattr(os, "mkfifo"):
        os.mkfifo(tmp_path / "pipe.jpg")
        with pytest.raises(OSError):
            open_regular(tmp_path / "pipe.jpg")
        (tmp_path / "link.jpg").symlink_to(tmp_path / "a.jpg")
        with pytest.raises(OSError):
            open_regular(tmp_path / "link.jpg")


@pytest.mark.parametrize(
    "text",
    ["GET /index.php?user_id=SECRET&api_key=SECRET&tags=cat", '{"password": "SECRET"}', "api_key%3DSECRET%26tags%3Dcat",
     "token: SECRET", "{'api_key': 'SECRET'}", "Cookie: veil_session=SECRET", "Authorization: Basic SECRET", "bearer SECRET"],
)  # fmt: skip
def test_credentials_are_removed_from_text(text: str) -> None:
    assert "SECRET" not in redact(text)


def test_credentials_are_removed_from_log_lines_and_tracebacks() -> None:
    formatter = RedactingFormatter("%(message)s")
    try:
        raise ValueError("bad url https://x.example/?api_key=SECRET")
    except ValueError as exc:
        record = logging.LogRecord(
            "veil", 40, "f", 1, "GET %s", ("/?api_key=SECRET",), (ValueError, exc, exc.__traceback__)
        )
    line = formatter.format(record)
    assert "ValueError" in line
    assert "SECRET" not in line
    assert "tags=cat" in redact("?api_key=x&tags=cat")


@pytest.mark.parametrize(
    ("header", "local", "allowed"),
    [("127.0.0.1:8765", "127.0.0.1", True), ("localhost:8765", "127.0.0.1", True), ("[::1]:8765", "::1", True),
     ("192.168.1.20:8765", "192.168.1.20", True), ("192.168.1.20:8765", "::ffff:192.168.1.20", True),
     ("my-pc.local:8765", "192.168.1.20", True), ("localhost:8765", "192.168.1.20", False),
     ("192.168.1.99:8765", "192.168.1.20", False), ("evil.example:8765", "127.0.0.1", False),
     ("127.0.0.1", "127.0.0.1", False), ("127.0.0.1:99999", "127.0.0.1", False),
     ("127.0.0.1:8765@evil.example", "127.0.0.1", False), (None, "127.0.0.1", False)],
)  # fmt: skip
def test_host_header(header: str | None, local: str, allowed: bool) -> None:
    assert RequestPolicy.build(8765, ["My-PC.local"]).allows_host(header, local) is allowed


def test_svg_and_pages_are_never_shown_as_media() -> None:
    url = "https://img.example/a.jpg"
    assert safe_media_type("image/jpeg; charset=x", url) == "image/jpeg"
    assert safe_media_type("application/octet-stream", url) == "image/jpeg"
    for refused in ("image/svg+xml", "text/html", "application/xhtml+xml", "text/plain"):
        assert safe_media_type(refused, url) is None
    assert safe_media_type("application/octet-stream", "https://img.example/a.svg") is None


@pytest.mark.parametrize(
    "name", ["a/b.jpg", "a\\b.jpg", "../a.jpg", "/a.jpg", ".hidden", "", "C:a.jpg", None]
)
def test_a_new_name_is_a_single_visible_part(name: object) -> None:
    assert usable_name("a b.jpg") and not usable_name(name)


def test_a_new_file_never_opens_one_that_exists(tmp_path: Path) -> None:
    (tmp_path / "a").write_text("theirs")
    with pytest.raises(FileExistsError):
        os.open(tmp_path / "a", new_file_flags(), 0o600)
    assert (tmp_path / "a").read_text() == "theirs"
