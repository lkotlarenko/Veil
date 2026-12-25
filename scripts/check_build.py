#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Looks at finished installers and programs: do they say who made them, which version they are, and have they sharp icons?

``check_build.py [--version VERSION] FILE...`` takes ``.exe``, ``.deb`` and ``.app``. It only reads them, on every system.
"""

from __future__ import annotations

import io
import lzma
import plistlib
import re
import struct
import sys
import tarfile
import xml.etree.ElementTree as ElementTree
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]

import make_icons  # noqa: E402 - needs the path above
from build_installer import IDENTIFIER  # noqa: E402

from veil import __version__  # noqa: E402

MAKER, COPYRIGHT = "Elly (lkotlarenko)", "© 2026 Elly (lkotlarenko) and Veil contributors"
ICON, ICON_GROUP, VERSION_INFO = 3, 14, 16  # The numbers that Windows gives to these resources.
LANGUAGES = ("es", "pt_BR")
XML_LANGUAGE = "{http://www.w3.org/XML/1998/namespace}lang"


def png_size(data: bytes) -> tuple[int, int]:
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return 0, 0
    width, height = struct.unpack(">II", data[16:24])
    return width, height


class WindowsProgram:
    """The resources of a program for Windows, as described in "PE Format" by Microsoft."""

    def __init__(self, data: bytes) -> None:
        self._data = data
        (start,) = struct.unpack_from("<I", data, 0x3C)
        if data[:2] != b"MZ" or data[start : start + 4] != b"PE\0\0":
            raise ValueError("Not a program for Windows.")
        (sections, header) = struct.unpack_from("<H12xH", data, start + 6)
        optional = start + 24
        (kind,) = struct.unpack_from("<H", data, optional)
        (self._address,) = struct.unpack_from("<I", data, optional + (112 if kind == 0x20B else 96) + 2 * 8)
        self._sections = [
            struct.unpack_from("<IIII", data, optional + header + 40 * index + 8) for index in range(sections)
        ]

    def _place(self, address: int) -> int:
        for size, begin, length, place in self._sections:
            if begin <= address < begin + max(size, length):
                return int(address - begin + place)
        raise ValueError("Nothing is at this address.")

    def _entries(self, offset: int) -> Iterator[tuple[int, int]]:
        named, numbered = struct.unpack_from("<HH", self._data, offset + 12)
        for index in range(named + numbered):
            yield struct.unpack_from("<II", self._data, offset + 16 + 8 * index)

    def resources(self, kind: int) -> dict[int, bytes]:
        """Return all resources of this kind by their number."""
        base, found = self._place(self._address), {}
        for wanted, kinds in self._entries(base):
            if wanted != kind:
                continue
            for number, names in self._entries(base + (kinds & 0x7FFFFFFF)):
                for _, leaf in self._entries(base + (names & 0x7FFFFFFF)):
                    address, size = struct.unpack_from("<II", self._data, base + leaf)
                    place = self._place(address)
                    found[number] = self._data[place : place + size]
        return found

    def texts(self) -> dict[str, str]:
        """Return what Windows shows under Properties, Details."""
        found: dict[str, str] = {}
        for data in self.resources(VERSION_INFO).values():
            _read_version(data, 0, len(data), found)
        return {
            name.lower(): text for name, text in found.items()
        }  # Inno Setup writes them a little differently.

    def icons(self) -> dict[int, bytes]:
        """Return the pictures of the first icon, which is the one that people see, by their size."""
        groups, pictures = self.resources(ICON_GROUP), self.resources(ICON)
        if not groups:
            return {}
        group = groups[min(groups)]
        (count,) = struct.unpack_from("<H", group, 4)
        entries = [struct.unpack_from("<BBBBHHIH", group, 6 + 14 * index) for index in range(count)]
        return {entry[0] or 256: pictures[entry[-1]] for entry in entries}


def _read_version(data: bytes, start: int, end: int, found: dict[str, str]) -> None:
    """Walk through the blocks of a version: each has a name, perhaps a value, and more blocks."""
    while start + 6 < end:
        length, size, is_text = struct.unpack_from("<HHH", data, start)
        if not length:
            return
        name_end = start + 6
        while data[name_end : name_end + 2] != b"\0\0":
            name_end += 2
        name = data[start + 6 : name_end].decode("utf-16-le")
        value = (name_end + 2 + 3) & ~3
        if is_text and size and name not in {"StringFileInfo", "VarFileInfo"}:
            raw = data[value : min(value + size * 2, start + length)]
            found[name] = raw.decode("utf-16-le").split("\0")[0].strip()
        elif name != "Translation":
            inner = value + (size if not is_text else 0)
            _read_version(data, (inner + 3) & ~3, start + length, found)
        start = (start + length + 3) & ~3


def check_exe(file: Path, version: str) -> Iterator[str]:
    program = WindowsProgram(file.read_bytes())
    texts = program.texts()
    wanted = {"ProductName": "Veil", "CompanyName": MAKER, "OriginalFilename": file.name}
    for name, text in wanted.items():
        if texts.get(name.lower()) != text:
            yield f"{name} is {texts.get(name.lower())!r} and not {text!r}"
    for name in ("FileVersion", "ProductVersion"):
        if re.sub(r"(\.0)$", "", texts.get(name.lower(), "")) not in {
            version,
            re.sub(r"(\.0)$", "", version),
        }:
            yield f"{name} is {texts.get(name.lower())!r} and not {version!r}"
    if not texts.get("legalcopyright", "").startswith(COPYRIGHT):
        yield f"LegalCopyright is {texts.get('legalcopyright')!r}"
    if not texts.get("filedescription"):
        yield "it has no description"
    icons = program.icons()
    if missing := set(make_icons.ICO) - set(icons):
        yield f"its icon has no picture of the sizes {sorted(missing)}"
    for size, picture in icons.items():
        if png_size(picture) not in {(0, 0), (size, size)}:
            yield f"the picture for {size} has the size {png_size(picture)}"


def deb_files(file: Path) -> tuple[dict[str, bytes], dict[str, bytes]]:
    """Return the small files of a package: first those about it, then those that it installs."""
    data, place, parts = file.read_bytes(), 8, {}
    while place < len(data):
        name, size = data[place : place + 16].decode().strip(), int(data[place + 48 : place + 58])
        parts[name] = data[place + 60 : place + 60 + size]
        place += 60 + size + size % 2

    def read(part: str, folder: str = "./") -> dict[str, bytes]:
        found = {}
        with tarfile.open(fileobj=io.BytesIO(lzma.decompress(parts[part]))) as archive:
            for entry in archive:
                if entry.isfile() and entry.name.startswith(folder):
                    content = archive.extractfile(entry)
                    found[entry.name.removeprefix("./")] = content.read() if content else b""
        return found

    return read("control.tar.xz"), read("data.tar.xz", "./usr/share/")


def check_deb(file: Path, version: str) -> Iterator[str]:
    about, files = deb_files(file)
    control = about["control"].decode()
    for line in (f"Version: {version}", "Homepage: https://", f"Maintainer: {MAKER} <", "Description: "):
        if f"\n{line}" not in control:
            yield f"the package has no line {line!r}"
    share = "usr/share"
    for size in make_icons.PNG:
        picture = files.get(f"{share}/icons/hicolor/{size}x{size}/apps/{IDENTIFIER}.png", b"")
        if png_size(picture) != (size, size):
            yield f"there is no sharp icon of the size {size}"
    if f"{share}/icons/hicolor/scalable/apps/{IDENTIFIER}.svg" not in files:
        yield "there is no icon that fits every size"
    if not files.get(f"{share}/doc/veil/copyright") or f"{share}/doc/veil/changelog.gz" not in files:
        yield "the copyright or the list of changes is missing"
    yield from check_entry(files.get(f"{share}/applications/{IDENTIFIER}.desktop", b"").decode())
    yield from check_metainfo(files.get(f"{share}/metainfo/{IDENTIFIER}.metainfo.xml", b""), version)


def check_entry(text: str) -> Iterator[str]:
    """The entry in the menu of Linux."""
    lines = dict(
        line.split("=", 1) for line in text.partition("[Desktop Action")[0].splitlines() if "=" in line
    )
    for name in ("Name", "GenericName", "Comment", "Exec", "Icon", "Categories", "Keywords"):
        if not lines.get(name):
            yield f"the entry in the menu has no {name}"
    for name in ("GenericName", "Comment", "Keywords"):
        for language in LANGUAGES:
            if not lines.get(f"{name}[{language}]"):
                yield f"the entry in the menu has no {name} in {language}"


def check_metainfo(data: bytes, version: str) -> Iterator[str]:
    """What software managers show."""
    if not data:
        yield "software managers find nothing about Veil"
        return
    root = ElementTree.fromstring(data)  # noqa: S314 - from our own package
    for name in ("id", "name", "summary", "description", "developer", "launchable", "branding", "screenshots", "keywords", "content_rating"):  # fmt: skip
        if root.find(name) is None:
            yield f"software managers find no {name}"
    newest = root.find("releases/release")
    if newest is None or newest.get("version") != version or not newest.findall("description//li"):
        yield f"software managers do not hear what is new in {version}"
    for language in LANGUAGES:
        if not any(item.get(XML_LANGUAGE) == language for item in root.findall("summary")):
            yield f"software managers find no summary in {language}"


def check_app(folder: Path, version: str) -> Iterator[str]:
    facts = plistlib.loads((folder / "Contents/Info.plist").read_bytes())
    wanted = {
        "CFBundleIdentifier": IDENTIFIER, "CFBundleName": "Veil", "CFBundleDisplayName": "Veil", "CFBundleShortVersionString": version,
        "CFBundleVersion": version, "CFBundleDevelopmentRegion": "en", "NSHighResolutionCapable": True, "CFBundlePackageType": "APPL",
    }  # fmt: skip
    for name, value in wanted.items():
        if facts.get(name) != value:
            yield f"{name} is {facts.get(name)!r} and not {value!r}"
    if not str(facts.get("NSHumanReadableCopyright", "")).startswith(COPYRIGHT):
        yield f"NSHumanReadableCopyright is {facts.get('NSHumanReadableCopyright')!r}"
    for name in ("LSApplicationCategoryType", "LSMinimumSystemVersion", "NSLocalNetworkUsageDescription"):
        if not facts.get(name):
            yield f"{name} is missing"
    for language in facts.get("CFBundleLocalizations", ["none"]):
        if not (folder / f"Contents/Resources/{language}.lproj/InfoPlist.strings").is_file():
            yield f"there are no texts for {language}"
    icon = (folder / "Contents/Resources" / str(facts.get("CFBundleIconFile", ""))).with_suffix(".icns")
    yield from check_icns(icon.read_bytes() if icon.is_file() else b"")


def check_icns(data: bytes) -> Iterator[str]:
    found, place = {}, 8
    while place + 8 <= len(data):
        name, size = struct.unpack_from(">4sI", data, place)
        found[name] = png_size(data[place + 8 : place + size])
        place += max(size, 8)
    for name, size in make_icons.ICNS:
        if found.get(name) != (size, size):
            yield f"the icon has no sharp picture {name.decode()} of the size {size}"


CHECKS = {".exe": check_exe, ".deb": check_deb, ".app": check_app}


def main(arguments: list[str]) -> None:
    version = __version__
    if arguments[:1] == ["--version"]:
        version, arguments = arguments[1], arguments[2:]
    if not arguments:
        raise SystemExit(__doc__)
    problems = 0
    for file in map(Path, arguments):
        faults = list(CHECKS[file.suffix](file, version))
        problems += len(faults)
        print(
            f"{file.name}: {'complete' if not faults else ''}",
            *(f"  - {fault}" for fault in faults),
            sep="\n",
        )
    if problems:
        raise SystemExit(1)


if __name__ == "__main__":
    main(sys.argv[1:])
