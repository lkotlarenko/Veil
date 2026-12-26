#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Makes the installers from what build_app.py built: ``build_installer.py FOLDER KIND...``.

KIND is ``deb``, ``appimage``, ``dmg``, ``setup`` or ``update``. ``dmg`` signs the app without an identity, unless
VEIL_MAC_IDENTITY names a Developer ID in the keychain. The installer appears in FOLDER.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import lzma
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]

import make_icons  # noqa: E402 - needs the path above

from veil import __version__  # noqa: E402
from veil.core.this_computer import this_computer  # noqa: E402
from veil.desktop import logo  # noqa: E402

IDENTIFIER = "io.github.lkotlarenko.veil"
PACKAGING = ROOT / "packaging"
FIXED_TIME = 1_767_225_600  # The same files always give the same package.
# The small program at the start of every AppImage, from https://github.com/AppImage/type2-runtime.
RUNTIME = "https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64"
RUNTIME_SHA256 = "2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d"
DESCRIPTION = """Your own gallery and media tools, in the browser
 Veil is a small toolbox that runs on your own computer. You use it in the
 browser, also from your phone or tablet at home. Your files stay with you."""


# What macOS says when Veil wants to be seen by other devices.
ASKS = {
    "en": "Veil shows itself to your phone and other devices at home, if you allow it.",
    "es": "Veil se muestra a tu teléfono y a otros dispositivos de casa, si lo permites.",
    "pt-BR": "O Veil aparece para o seu celular e outros aparelhos da casa, se você permitir.",
}


def tool(name: str, *places: str) -> str:
    found = shutil.which(name) or next((place for place in places if Path(place).is_file()), None)
    if not found:
        raise SystemExit(f"{name} is needed for this installer.")
    return found


def call(command: Sequence[str | Path]) -> None:
    subprocess.run([str(part) for part in command], check=True)  # noqa: S603 - fixed arguments


def file_name(ending: str) -> str:
    return f"Veil-{__version__}-{this_computer()}{ending}"


# --- Linux ---


def release() -> str:
    """Describe this version for software managers. Its date is the one of the last change."""
    moment = datetime.fromtimestamp(int(os.environ.get("SOURCE_DATE_EPOCH") or time.time()), UTC)
    address = f"https://github.com/lkotlarenko/Veil/releases/tag/v{__version__}"
    news = json.loads((ROOT / "src/veil/whats_new.json").read_text(encoding="utf-8"))["notes"]
    items = "".join(
        f"<li{'' if language == 'en' else f' xml:lang={quoteattr(language.replace(chr(45), chr(95)))}'}>{escape(text)}</li>"
        for texts in zip(*news.values(), strict=True)
        for language, text in zip(news, texts, strict=True)
    )
    return (
        f'<release version="{__version__}" date="{moment:%Y-%m-%d}"><description><ul>{items}</ul></description>'
        f"<url>{address}</url></release>"
    )


def linux_tree(app: Path, root: Path) -> None:
    """Put everything where Linux expects it."""
    shutil.copytree(app, root / "usr/lib/veil")
    share = root / "usr/share"
    for folder in ("applications", "metainfo", "icons/hicolor/scalable/apps", "doc/veil"):
        (share / folder).mkdir(parents=True)
    shutil.copy(PACKAGING / f"linux/{IDENTIFIER}.desktop", share / "applications")
    text = (PACKAGING / f"linux/{IDENTIFIER}.metainfo.xml").read_text(encoding="utf-8")
    (share / f"metainfo/{IDENTIFIER}.metainfo.xml").write_text(
        text.replace("@RELEASES@", release()).replace("@VERSION@", __version__), "utf-8"
    )
    shutil.copy(
        ROOT / "src/veil/web/static/favicon.svg", share / f"icons/hicolor/scalable/apps/{IDENTIFIER}.svg"
    )
    for size in make_icons.PNG:
        icons = share / f"icons/hicolor/{size}x{size}/apps"
        icons.mkdir(parents=True)
        (icons / f"{IDENTIFIER}.png").write_bytes(logo.png(size, logo.draw(size)))
    changes = (ROOT / "CHANGELOG.md").read_bytes()
    (share / "doc/veil/changelog.gz").write_bytes(gzip.compress(changes, mtime=FIXED_TIME))
    (share / "doc/veil/copyright").write_text(
        "Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/\n"
        "Upstream-Name: Veil\nSource: https://github.com/lkotlarenko/Veil\n\n"
        "Files: *\nCopyright: 2026 Elly (lkotlarenko) and Veil contributors\nLicense: AGPL-3.0-or-later\n"
        " The full text, and the licences of everything that is included, are in\n"
        f" /usr/lib/veil/versions/{__version__}/licences.\n",
        "utf-8",
    )


def packed(entries: Iterator[tuple[str, Path | bytes, int]]) -> bytes:
    """Return a compressed archive in which everything belongs to the system."""
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.GNU_FORMAT) as archive:
        for name, content, mode in entries:
            entry = tarfile.TarInfo(f"./{name}" if name else "./")
            entry.mode, entry.mtime, entry.uname, entry.gname = mode, FIXED_TIME, "root", "root"
            if isinstance(content, bytes):
                entry.size = len(content)
                archive.addfile(entry, io.BytesIO(content))
            elif content.is_symlink():
                entry.type, entry.linkname = tarfile.SYMTYPE, str(content.readlink())
                archive.addfile(entry)
            elif content.is_dir():
                entry.type = tarfile.DIRTYPE
                archive.addfile(entry)
            else:
                entry.size = content.stat().st_size
                with content.open("rb") as file:
                    archive.addfile(entry, file)
    return lzma.compress(raw.getvalue(), preset=6)


def deb(target: Path) -> Path:
    """Build a package for Debian and Ubuntu. The format is described in ``man 5 deb``."""
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        linux_tree(target / "Veil", root)
        (root / "usr/bin").mkdir()
        (root / "usr/bin/veil").symlink_to("../lib/veil/veil")
        paths = sorted(root.rglob("*"))
        size = sum(path.stat().st_size for path in paths if path.is_file() and not path.is_symlink())
        sums = b"".join(
            f"{hashlib.md5(path.read_bytes(), usedforsecurity=False).hexdigest()}  {path.relative_to(root).as_posix()}\n".encode()
            for path in paths
            if path.is_file() and not path.is_symlink()
        )
        control = (
            f"Package: veil\nVersion: {__version__}\nArchitecture: amd64\nSection: utils\nPriority: optional\n"
            f"Maintainer: Elly (lkotlarenko) <lkotlarenko@users.noreply.github.com>\nInstalled-Size: {size // 1024}\n"
            "Depends: libc6 (>= 2.35)\nHomepage: https://github.com/lkotlarenko/Veil\n"
            f"Description: {DESCRIPTION}\n"
        ).encode()
        scripts = [(name, (PACKAGING / "linux" / name).read_bytes(), 0o755) for name in ("prerm", "postrm")]
        first = packed(iter([("control", control, 0o644), ("md5sums", sums, 0o644), *scripts]))

        def files() -> Iterator[tuple[str, Path | bytes, int]]:
            yield "", root, 0o755
            for path in paths:
                runs = path.is_symlink() or path.is_dir() or os.access(path, os.X_OK)
                yield path.relative_to(root).as_posix(), path, 0o755 if runs else 0o644

        second = packed(files())
    package = target / file_name(".deb")
    with package.open("wb") as file:
        file.write(b"!<arch>\n")
        for name, content in (
            ("debian-binary", b"2.0\n"),
            ("control.tar.xz", first),
            ("data.tar.xz", second),
        ):
            file.write(f"{name:<16}{FIXED_TIME:<12}{0:<6}{0:<6}{100644:<8}{len(content):<10}`\n".encode())
            file.write(content + b"\n" * (len(content) % 2))
    return package


def runtime() -> bytes:
    """Return the start program of AppImages. VEIL_APPIMAGE_RUNTIME may name a copy that is already here."""
    if place := os.environ.get("VEIL_APPIMAGE_RUNTIME"):
        content = Path(place).read_bytes()
    else:
        with urllib.request.urlopen(RUNTIME, timeout=60) as answer:
            content = answer.read(10 * 1024**2)
    if hashlib.sha256(content).hexdigest() != RUNTIME_SHA256:
        raise SystemExit("The start program for AppImages is not the expected file.")
    return content


def appimage(target: Path) -> Path:
    with tempfile.TemporaryDirectory() as temporary:
        root, image = Path(temporary) / "root", Path(temporary) / "image"
        root.mkdir()
        linux_tree(target / "Veil", root)
        (root / "AppRun").symlink_to("usr/lib/veil/veil")
        shutil.copy(PACKAGING / f"linux/{IDENTIFIER}.desktop", root)
        shutil.copy(root / f"usr/share/icons/hicolor/256x256/apps/{IDENTIFIER}.png", root)
        (root / ".DirIcon").symlink_to(f"{IDENTIFIER}.png")
        call([
            tool("mksquashfs"), root, image, "-root-owned", "-noappend", "-no-progress", "-quiet", "-comp", "zstd",
            "-mkfs-time", str(FIXED_TIME), "-all-time", str(FIXED_TIME),
        ])  # fmt: skip
        file = target / file_name(".AppImage")
        with file.open("wb") as whole:
            whole.write(runtime())
            with image.open("rb") as content:
                shutil.copyfileobj(content, whole)
    file.chmod(0o755)
    return file


# --- macOS ---


def programs(folder: Path) -> list[Path]:
    """Return all files with machine code, the deepest ones first."""
    kinds = {b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xce\xfa\xed\xfe"}
    found = []
    for path in folder.rglob("*"):
        if path.is_file() and not path.is_symlink():
            with path.open("rb") as file:
                if file.read(4) in kinds:
                    found.append(path)
    return sorted(found, key=lambda path: len(path.parts), reverse=True)


def oldest_macos(app: Path) -> str:
    """Return the oldest macOS on which every part runs, as written into the parts themselves."""
    newest = (11, 0)
    for path in programs(app):
        text = subprocess.run(["otool", "-l", str(path)], capture_output=True, text=True, check=True).stdout  # noqa: S603, S607 - fixed arguments
        for major, minor in re.findall(r"(?:minos|version) (\d+)\.(\d+)", "\n".join(re.findall(r"LC_(?:BUILD_VERSION|VERSION_MIN_MACOSX)(?:.*\n){1,5}", text))):  # fmt: skip
            newest = max(newest, (int(major), int(minor)))
    return f"{newest[0]}.{newest[1]}"


def sign(path: Path, identity: str) -> None:
    command: list[str | Path] = [tool("codesign"), "--force", "--sign", identity]
    if identity != "-":
        command += [
            "--timestamp",
            "--options",
            "runtime",
            "--entitlements",
            PACKAGING / "macos/entitlements.plist",
        ]
    call([*command, path])


def facts(oldest: str) -> dict[str, object]:
    """What macOS shows about the app, and how it treats it."""
    return {
        "CFBundleIdentifier": IDENTIFIER, "CFBundleName": "Veil", "CFBundleDisplayName": "Veil",
        "CFBundleShortVersionString": __version__, "CFBundleVersion": __version__,
        "CFBundlePackageType": "APPL", "CFBundleDevelopmentRegion": "en", "CFBundleLocalizations": [*ASKS],
        "LSUIElement": True, "NSHighResolutionCapable": True, "LSMinimumSystemVersion": oldest,
        "LSApplicationCategoryType": "public.app-category.photography",
        "NSHumanReadableCopyright": "© 2026 Elly (lkotlarenko) and Veil contributors. AGPL-3.0-or-later",
        "NSLocalNetworkUsageDescription": ASKS["en"],
    }  # fmt: skip


def dmg(target: Path) -> Path:
    app, identity = target / "Veil.app", os.environ.get("VEIL_MAC_IDENTITY") or "-"
    facts_file = app / "Contents/Info.plist"
    known = plistlib.loads(facts_file.read_bytes())
    facts_file.write_bytes(plistlib.dumps({**known, **facts(oldest_macos(app))}))
    for language, text in ASKS.items():
        folder = app / f"Contents/Resources/{language}.lproj"
        folder.mkdir(exist_ok=True)
        (folder / "InfoPlist.strings").write_bytes(plistlib.dumps({"NSLocalNetworkUsageDescription": text}))
    for path in programs(app):
        sign(path, identity)
    sign(app, identity)
    call([tool("codesign"), "--verify", "--strict", app])
    file = target / file_name(".dmg")
    with tempfile.TemporaryDirectory() as temporary:
        shutil.copytree(app, Path(temporary) / "Veil.app", symlinks=True)
        (Path(temporary) / "Applications").symlink_to("/Applications")
        call([tool("hdiutil"), "create", "-volname", "Veil", "-srcfolder", temporary, "-fs", "HFS+", "-format", "ULFO", "-ov", file])  # fmt: skip
    if identity != "-":
        call([tool("codesign"), "--force", "--timestamp", "--sign", identity, file])
    return file


# --- Windows ---


def setup(target: Path) -> Path:
    compiler = tool(
        "iscc", r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe", r"C:\Program Files\Inno Setup 6\ISCC.exe"
    )
    with tempfile.TemporaryDirectory() as temporary:
        make_icons.write(Path(temporary), ["ico"])
        call([
            compiler, "/Qp", f"/DVersion={__version__}", f"/DSource={target / 'Veil'}", f"/DOutput={target}",
            f"/DIcon={Path(temporary) / 'veil.ico'}", PACKAGING / "windows" / "veil.iss",
        ])  # fmt: skip
    return target / file_name("-setup.exe")


# --- Updates ---


def update(target: Path) -> Path:
    """Pack the version for updates. Its programs must be signed already."""
    folder = next(target.glob("Veil*/**/versions")) / __version__
    package = target / file_name("-update.zip")
    with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(path for path in folder.rglob("*") if path.is_file()):
            entry = zipfile.ZipInfo(path.relative_to(folder).as_posix(), time.gmtime(FIXED_TIME)[:6])
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.create_system = 3
            runs = os.access(path, os.X_OK) if sys.platform != "win32" else path.suffix == ".exe"
            entry.external_attr = (0o100755 if runs else 0o100644) << 16
            with path.open("rb") as source, archive.open(entry, "w") as goal:
                shutil.copyfileobj(source, goal)
    return package


KINDS = {"update": update, "deb": deb, "appimage": appimage, "dmg": dmg, "setup": setup}

if __name__ == "__main__":
    if len(sys.argv) < 3 or not set(sys.argv[2:]) <= set(KINDS):
        raise SystemExit(__doc__)
    for kind in sys.argv[2:]:
        print(KINDS[kind](Path(sys.argv[1]).resolve()))
