#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Builds the programs that installers contain, for the system it runs on: ``build_app.py FOLDER``.

FOLDER then holds the launcher, ``versions/<version>`` with Veil and its own Python, and the
licences. build_installer.py makes installers and the file for updates from it. Everything stays a
normal folder of files. Nothing is compressed or unpacked at the start, because virus scanners
rightly dislike that.
"""

from __future__ import annotations

import importlib.metadata
import importlib.util
import os
import platform
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]

import make_icons  # noqa: E402 - needs the path above

from veil import __version__  # noqa: E402
from veil.core.packaged import PARTS  # noqa: E402
from veil.core.versions import PROGRAM  # noqa: E402

LAUNCHER = {"win32": "Veil", "darwin": "Veil"}.get(sys.platform, "veil")
IDENTIFIER = "io.github.lkotlarenko.veil"
# yt-dlp is fetched later and may need any part of Python, so nearly all of it is included.
WITHOUT = {
    "antigravity", "ensurepip", "idlelib", "lib2to3", "pydoc_data", "test", "this", "tkinter", "turtle",
    "turtledemo", "venv", "_tkinter",
}  # fmt: skip
NEVER = [*sorted(WITHOUT), "pytest", "mypy", "setuptools", "pip", "PyInstaller", "numpy", "IPython"]
RUNTIME = ("anyio", "certifi", "cffi", "click", "cryptography", "h11", "idna", "jeepney", "mutagen", "pillow", "pillow-heif", "pycparser", "pypdfium2", "segno", "starlette", "typing-extensions", "uvicorn")  # fmt: skip


def standard_library() -> list[str]:
    """Return all modules of Python itself, with the ones inside of packages."""
    folder, names = Path(sysconfig.get_path("stdlib")), set()
    for name in sys.stdlib_module_names - WITHOUT:
        try:
            if importlib.util.find_spec(name) is None:
                continue
        except (ImportError, ValueError):
            continue
        names.add(name)
        for file in (folder / name).rglob("*.py") if (folder / name).is_dir() else ():
            parts = file.relative_to(folder).with_suffix("").parts
            if not {"test", "tests", "__main__", "idle_test"} & set(parts):
                names.add(".".join(parts[:-1] if parts[-1] == "__init__" else parts))
    return sorted(names)


def version_file(name: str, description: str, folder: Path) -> Path:
    """Write what Windows shows under Properties, Details."""
    numbers = (*(int(part) for part in __version__.split(".")), 0)
    texts = {
        "CompanyName": "Elly (lkotlarenko)", "FileDescription": description, "FileVersion": __version__,
        "InternalName": name, "LegalCopyright": "© 2026 Elly (lkotlarenko) and Veil contributors. AGPL-3.0-or-later",
        "OriginalFilename": f"{name}.exe", "ProductName": "Veil", "ProductVersion": __version__,
    }  # fmt: skip
    lines = ", ".join(f"StringStruct({key!r}, {value!r})" for key, value in texts.items())
    file = folder / f"{name}.version"
    file.write_text(
        f"VSVersionInfo(ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}, mask=0x3F, flags=0, OS=0x40004,"
        " fileType=1, subtype=0, date=(0, 0)), kids=["
        f"StringFileInfo([StringTable('040904B0', [{lines}])]), VarFileInfo([VarStruct('Translation', [1033, 1200])])])",
        encoding="utf-8",
    )
    return file


def freeze(name: str, script: Path, description: str, work: Path, options: list[str]) -> Path:
    """Run PyInstaller for one program and return its folder."""
    command = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--onedir", "--noupx", "--log-level", "WARN", "--name", name,
        "--paths", str(ROOT / "src"), "--distpath", str(work / "dist"), "--workpath", str(work / "build"),
        "--specpath", str(work), *options,
    ]  # fmt: skip
    for module in NEVER:
        command += ["--exclude-module", module]
    if sys.platform == "win32":
        command += [
            "--windowed", "--icon", str(work / "veil.ico"), "--version-file", str(version_file(name, description, work)),
            "--manifest", str(ROOT / "packaging" / "windows" / "veil.manifest"),
        ]  # fmt: skip
    if sys.platform == "linux":
        command.append("--strip")
    if sys.platform == "darwin" and name == LAUNCHER:
        command += ["--windowed", "--icon", str(work / "veil.icns"), "--osx-bundle-identifier", IDENTIFIER]
    environment = {
        **os.environ, "PYTHONHASHSEED": "1", "PYTHONPATH": str(ROOT / "src"),
        # Builds that run at the same time must not share their half-finished files.
        "PYINSTALLER_CONFIG_DIR": str(work / f"cache-{name}"),
    }  # fmt: skip
    subprocess.run([*command, str(script)], check=True, env=environment)  # noqa: S603 - fixed arguments
    if sys.platform == "darwin" and name == LAUNCHER:
        return work / "dist" / f"{name}.app"  # Its links are part of how macOS signs an app.
    folder = work / "dist" / name
    replace_links(folder)
    return folder


def replace_links(folder: Path) -> None:
    """Updates contain no links, so an installed copy has none either.

    A library that is also in its own package folder is not needed a second time.
    """
    for link in [path for path in folder.rglob("*") if path.is_symlink()]:
        target = link.resolve(strict=True)
        link.unlink()
        if target.is_dir():
            shutil.copytree(target, link)
        elif not target.parent.name.endswith(".libs"):
            shutil.copy2(target, link)
    # The program loads the plain file ``Python`` on macOS. The framework it came from is left over.
    for framework in list(folder.rglob("*.framework")):
        shutil.rmtree(framework)


def refuse_missing_parts() -> None:
    """A library that is not here would only be missed when somebody uses what needs it."""
    not_needed = {
        "jeepney": sys.platform != "linux",
        "typing-extensions": sys.version_info >= (3, 15),
    }
    known = {str(package.name).lower().replace("_", "-") for package in importlib.metadata.distributions()}
    missing = [name for name in RUNTIME if name not in known and not not_needed.get(name)]
    if missing:
        raise SystemExit(f"Install {', '.join(missing)} first. See requirements-build.txt.")


def add_licences(folder: Path) -> None:
    """Put the licence of everything that is included next to it."""
    folder.mkdir()
    for name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
        shutil.copy(ROOT / name, folder / name)
    python = [Path(sysconfig.get_path("stdlib")) / "LICENSE.txt", Path(sys.base_prefix) / "LICENSE.txt"]
    if text := next((file for file in python if file.is_file()), None):
        shutil.copy(text, folder / "Python.txt")
    for name in RUNTIME:
        try:
            package = importlib.metadata.distribution(name)
        except importlib.metadata.PackageNotFoundError:
            continue  # Not needed on this system.
        texts = [
            Path(str(package.locate_file(file)))
            for file in package.files or ()
            if "dist-info" in str(file)
            and any(word in str(file).upper() for word in ("LICEN", "COPYING", "NOTICE"))
        ]
        if not texts:
            raise SystemExit(f"The licence of {name} is missing.")
        for text in texts:
            shutil.copy(text, folder / f"{name}-{text.name.removesuffix('.txt')}.txt")


def published_files() -> dict[str, list[Path]]:
    """Return the files of the packages, and of Python itself, as their projects published them."""
    files: dict[str, list[Path]] = {}
    for name in RUNTIME:
        try:
            package = importlib.metadata.distribution(name)
        except importlib.metadata.PackageNotFoundError:
            continue
        for file in package.files or ():
            files.setdefault(file.name, []).append(Path(str(package.locate_file(file))))
    if os.environ.get("GITHUB_ACTIONS") == "true":  # Elsewhere, somebody may have built their own Python.
        for path in Path(sys.base_prefix).rglob("*"):
            if "site-packages" not in path.parts and path.is_file():
                files.setdefault(path.name, []).append(path)
    return files


def refuse_private_paths(folder: Path) -> None:
    """Fail if a file contains where it was built. That would be a personal detail of the builder.

    GitHub also builds many packages, in folders with the same names as ours. A path is fine if exactly
    this text is already in the file that the project of the package published.
    """
    places = {str(ROOT), str(Path.home()), str(Path(tempfile.gettempdir()).resolve() / "veil-build")}
    wanted = [
        text for place in places if len(place) > 5 for text in (place.encode(), place.encode("utf-16-le"))
    ]
    published: dict[str, list[Path]] | None = None
    for path in folder.rglob("*"):
        if not path.is_file():
            continue
        content = path.read_bytes()
        found = {
            content[match.start() : match.end() + 40]
            for text in wanted
            for match in re.finditer(re.escape(text), content)
        }
        if not found:
            continue
        if published is None:
            published = published_files()
        originals = [file.read_bytes() for file in published.get(path.name, []) if file.is_file()]
        if not any(all(text in original for text in found) for original in originals):
            raise SystemExit(f"{path.relative_to(folder)} contains a path of this computer.")


def build(target: Path) -> Path:
    """Build everything into ``target``. Return the folder of the launcher."""
    refuse_missing_parts()
    target.mkdir(parents=True, exist_ok=True)
    app = target / ("Veil.app" if sys.platform == "darwin" else "Veil")
    versions = app / ("Contents/Resources/versions" if sys.platform == "darwin" else "versions")
    if app.exists():
        raise SystemExit(f"{app} is already there. Choose an empty folder.")
    with tempfile.TemporaryDirectory(prefix="veil-build-") as temporary:
        work = Path(temporary).resolve()
        if sys.platform == "win32":
            make_icons.write(work, ["ico"])
        if sys.platform == "darwin":
            make_icons.write(work, ["icns"])
        options = [
            "--collect-data",
            "veil",
            "--collect-submodules",
            "veil",
            "--collect-submodules",
            "uvicorn",
            "--collect-data",
            "certifi",
        ]
        for module in (*PARTS, *standard_library()):
            options += ["--hidden-import", module]
        source = ROOT / "src" / "veil"
        with ThreadPoolExecutor() as both:
            first = both.submit(freeze, Path(PROGRAM).stem, source / "__main__.py", "Veil", work, options)
            second = both.submit(freeze, LAUNCHER, source / "desktop" / "launcher.py", "Veil", work, [])
        inner, outer = first.result(), second.result()
        add_licences(inner / "licences")
        shutil.move(outer, app)
        shutil.move(inner, versions / __version__)
    refuse_private_paths(app)
    return app


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    print(build(Path(sys.argv[1]).resolve()), platform.machine())
