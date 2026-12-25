# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the systems show about Veil. GitHub checks the finished installers with the same script."""

from __future__ import annotations

import plistlib
import re
import struct
from pathlib import Path

import build_installer
import check_build
import make_icons
import pytest

from veil import __version__

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def package(tmp_path: Path) -> Path:
    """A package around an empty program."""
    (tmp_path / "Veil").mkdir()
    (tmp_path / "Veil" / "veil").write_bytes(b"program")
    return build_installer.deb(tmp_path)


def test_a_linux_package_says_everything_about_itself(package: Path) -> None:
    assert list(check_build.check_deb(package, __version__)) == []
    _, files = check_build.deb_files(package)
    about = files[f"usr/share/metainfo/{build_installer.IDENTIFIER}.metainfo.xml"].decode()
    assert "@" not in re.sub(r"https://\S+", "", about), "every place is filled in"
    for picture in re.findall(r"/docs/images/([^<]+)<", about):
        assert (ROOT / "docs" / "images" / picture).is_file(), picture


def test_the_check_notices_what_is_missing(package: Path) -> None:
    assert any("9.9.9" in fault for fault in check_build.check_deb(package, "9.9.9"))
    assert len(list(check_build.check_entry("[Desktop Entry]\nName=Veil\n"))) == 12
    assert len(list(check_build.check_icns(make_icons.icns()[:-10]))) == 0, "only the last picture is cut"
    assert len(list(check_build.check_icns(b""))) == len(make_icons.ICNS)


def _app(folder: Path, **changes: object) -> Path:
    app = folder / "Veil.app"
    for language in build_installer.ASKS:
        texts = app / f"Contents/Resources/{language}.lproj"
        texts.mkdir(parents=True)
        (texts / "InfoPlist.strings").write_bytes(b"")
    (app / "Contents/Resources/veil.icns").write_bytes(make_icons.icns())
    facts = build_installer.facts("11.0") | {"CFBundleIconFile": "veil.icns", **changes}
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps(facts))
    return app


def test_the_app_for_macs_says_everything_about_itself(tmp_path: Path) -> None:
    assert list(check_build.check_app(_app(tmp_path / "good"), __version__)) == []
    wrong = _app(tmp_path / "bad", CFBundleVersion="1", CFBundleIconFile="none")
    assert len(list(check_build.check_app(wrong, __version__))) == 1 + len(make_icons.ICNS)


def _resource(kind: int, number: int, content: bytes) -> bytes:
    """The smallest program with one resource that a reader can understand."""
    head = bytearray(0x400)
    head[:2], head[0x3C:0x40] = b"MZ", struct.pack("<I", 0x80)
    head[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<HH12xH", head, 0x84, 0x8664, 1, 0xF0)
    struct.pack_into("<H", head, 0x98, 0x20B)
    struct.pack_into("<II", head, 0x98 + 112 + 16, 0x1000, 0x1000)
    struct.pack_into("<8sIIII", head, 0x98 + 0xF0, b".rsrc", 0x1000, 0x1000, 0x1000, 0x400)
    table = b"".join(
        struct.pack("<12xHHII", 0, 1, name, after)
        for name, after in ((kind, 0x80000000 | 24), (number, 0x80000000 | 48), (1033, 72))
    )
    return bytes(head) + table + struct.pack("<IIII", 0x1000 + 88, len(content), 0, 0) + content


def test_a_windows_program_is_read_without_windows() -> None:
    def block(name: str, value: bytes, words: int, text: int, inside: bytes = b"") -> bytes:
        head = name.encode("utf-16-le") + b"\0\0"
        head += b"\0" * (-(6 + len(head)) % 4)
        body = head + value + b"\0" * (-len(value) % 4) + inside
        whole = struct.pack("<HHH", 6 + len(body), words, text) + body
        return whole + b"\0" * (-len(whole) % 4)

    word = "Veil\0".encode("utf-16-le")
    table = block("040904B0", b"", 0, 1, block("ProductName", word, 5, 1) + block("CompanyName", word, 5, 1))
    version = block("VS_VERSION_INFO", b"\1" * 52, 52, 0, block("StringFileInfo", b"", 0, 1, table))
    program = check_build.WindowsProgram(_resource(check_build.VERSION_INFO, 1, version))
    assert program.texts() == {"productname": "Veil", "companyname": "Veil"}
    assert program.icons() == {}
    with pytest.raises(ValueError):
        check_build.WindowsProgram(b"MZ" + bytes(200))


def test_the_installer_for_windows_has_every_text_in_every_language() -> None:
    text = (ROOT / "packaging" / "windows" / "veil.iss").read_bytes()
    assert text.startswith(b"\xef\xbb\xbf"), "Inno Setup only then reads the letters of all languages"
    names = {tuple(line.split("=")[0].split(".")) for line in text.decode("utf-8-sig").splitlines() if re.match(r"(en|es|ptBR)\.\w+=", line)}  # fmt: skip
    messages = {name for _, name in names}
    assert len(messages) == 4 and len(names) == 3 * len(messages)
