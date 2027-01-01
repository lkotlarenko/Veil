# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Programs such as FFmpeg: found on the system or fetched with one click."""

from __future__ import annotations

import hashlib
import io
import os
import platform
import re
import shutil
import stat
import struct
import sys
import sysconfig
import tarfile
import threading
import zipfile
from collections import namedtuple
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any, Literal

import pytest

from tests.helpers import Answer, Browser, FakeWeb, Seen, finish, wait_for
from tests.tools import FOLDER
from tests.windows_parts import missing, needed
from veil.app import Application
from veil.core import binaries as binaries_module
from veil.core import fetch
from veil.core.binaries import Binaries
from veil.core.binary_catalog import PACKAGES
from veil.core.errors import Problem
from veil.core.folders import Folders
from veil.core.job import CANCELLED, DISK_RESERVE, FAILED, SUCCEEDED, Job
from veil.core.packages import Package, Source
from veil.core.this_computer import this_computer, this_process

SITE = "programs.example"
posix_only = pytest.mark.skipif(os.name == "nt", reason="the example program is a shell script")


def script(version: str = "3.1", more: str = "") -> bytes:
    return f"#!/bin/sh\necho 'demo version {version} {more}'\n".encode()


def tar_of(files: dict[str, bytes], link: str = "", mode: Literal["w:xz", "w:gz"] = "w:xz") -> bytes:
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode=mode) as tar:
        for name, content in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(content), 0o777
            tar.addfile(info, io.BytesIO(content))
        if link:
            info = tarfile.TarInfo(link)
            info.type, info.linkname = tarfile.SYMTYPE, "/bin/sh"
            tar.addfile(info)
    return data.getvalue()


def package(data: bytes, members: dict[str, str] | None = None, **changes: Any) -> Package:
    members = {"demo/bin/demo": "demo"} if members is None else members
    source = Source(
        f"https://{SITE}/demo.tar.xz", len(data), hashlib.sha256(data).hexdigest(), members
    )  # fmt: skip
    demo = Package(
        id="demo", name="Demo", purpose="Does nothing.", version="3.1", licence="MIT", homepage="https://demo.example",
        programs=("demo",), sources={"any": (source,)}, version_options=("--version",),
        version_pattern=r"version (\d+(?:\.\d+)*)", minimum=(2,),
    )  # fmt: skip
    return replace(demo, **changes)


Make = Callable[..., Binaries]


@pytest.fixture
def make(veil: Application, web: FakeWeb, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Make]:
    """Offer one example package from a fake website. The system has no programs."""
    monkeypatch.setenv("PATH", str(tmp_path / "system"))
    (tmp_path / "system").mkdir()

    def build(data: bytes, served: bytes | None = None, **changes: Any) -> Binaries:
        web.pages[SITE] = Answer(body=data if served is None else served)
        return Binaries(tmp_path / "programs", web.client(), veil.jobs, [package(data, **changes)])

    yield build


def install(veil: Application, binaries: Binaries) -> Job:
    return finish(veil.jobs, binaries.install(["demo"]).id)


def left(tmp_path: Path) -> list[str]:
    return sorted(
        path.relative_to(tmp_path / "programs").as_posix() for path in (tmp_path / "programs").rglob("*")
    )


@posix_only
def test_a_program_is_fetched_checked_and_removed(
    veil: Application, make: Make, tmp_path: Path, web: FakeWeb
) -> None:
    binaries = make(tar_of({"demo/README": b"hello", "demo/bin/demo": script()}))
    assert binaries.find("demo") is None
    assert binaries.public({})[0]["state"] == "missing"
    job = install(veil, binaries)
    assert (job.state, job.error, job.size) == (SUCCEEDED, "", 0)
    path = binaries.find("demo")
    assert path is not None and stat.S_IMODE(path.stat().st_mode) == 0o700
    assert left(tmp_path) == ["demo", "demo/demo", "demo/veil.json"]
    shown = binaries.public({"demo": ["Notes"]})[0]
    assert (shown["state"], shown["version"], shown["needed_by"]) == ("own", "3.1", ["Notes"])
    assert str(tmp_path) not in str(shown)
    binaries.remove("demo")
    assert binaries.find("demo") is None and left(tmp_path) == []


@posix_only
def test_the_other_kind_of_archive_works_too(veil: Application, make: Make, tmp_path: Path) -> None:
    assert install(veil, make(tar_of({"demo/bin/demo": script()}, mode="w:gz"))).state == SUCCEEDED
    assert (tmp_path / "programs" / "demo" / "demo").read_bytes() == script()


def flipped(data: bytes) -> bytes:
    middle = len(data) // 2
    return data[:middle] + bytes([data[middle] ^ 1]) + data[middle + 1 :]


@pytest.mark.parametrize(
    "tamper",
    [flipped, lambda data: data + b"x", lambda data: data[:-1], lambda data: b"", lambda data: script()],
)
def test_a_changed_download_is_never_unpacked_or_started(
    veil: Application,
    make: Make,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    tamper: Callable[[bytes], bytes],
) -> None:
    data = tar_of({"demo/bin/demo": script()})
    binaries = make(data, served=tamper(data))
    monkeypatch.setattr(binaries, "_unpack", lambda *args: pytest.fail("a wrong file was unpacked"))
    monkeypatch.setattr(binaries_module, "run", lambda *args, **more: pytest.fail("it was started"))
    job = install(veil, binaries)
    assert job.state == FAILED and "Demo" in job.error
    assert left(tmp_path) == [] and binaries.find("demo") is None


def test_a_failed_update_keeps_the_working_copy(veil: Application, make: Make, tmp_path: Path) -> None:
    old = make(b"old", members={}, version="1", version_options=())
    assert install(veil, old).state == SUCCEEDED
    new = make(b"new", served=b"bad", members={}, version="2", version_options=())
    assert install(veil, new).state == FAILED
    assert new.public({})[0]["version"] == "1" and new.public({})[0]["outdated"]
    assert (tmp_path / "programs" / "demo" / "demo.tar.xz").read_bytes() == b"old"
    assert install(veil, make(b"new", members={}, version="2", version_options=())).state == SUCCEEDED
    assert left(tmp_path) == ["demo", "demo/demo.tar.xz", "demo/veil.json"]


@pytest.mark.parametrize(
    "data",
    [
        tar_of({"other": b"x"}),
        tar_of({}, link="demo/bin/demo"),
        b"not an archive",
        tar_of({"../demo/bin/demo": b"x"}),
    ],
)
def test_an_archive_without_the_expected_file_is_refused(
    veil: Application, make: Make, tmp_path: Path, data: bytes
) -> None:
    job = install(veil, make(data))
    assert job.state == FAILED and "download of Demo" in job.error
    assert left(tmp_path) == []


def test_unexpected_files_of_an_archive_stay_inside(veil: Application, make: Make, tmp_path: Path) -> None:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("../../evil", b"x")
        archive.writestr("demo/bin/demo", b"x")
    binaries = make(data.getvalue(), version_options=())
    source = replace(binaries._packages["demo"].sources["any"][0], url=f"https://{SITE}/demo.zip")
    binaries._packages["demo"] = replace(binaries._packages["demo"], sources={"any": (source,)})
    assert install(veil, binaries).state == SUCCEEDED
    assert left(tmp_path) == ["demo", "demo/demo", "demo/veil.json"]
    assert not list(tmp_path.rglob("evil"))


@posix_only
@pytest.mark.parametrize("content", [script(more="--enable-gpl --enable-nonfree"), b"#!/bin/sh\nexit 1\n"])
def test_programs_that_fail_or_must_not_be_passed_on_are_refused(
    veil: Application, make: Make, tmp_path: Path, content: bytes
) -> None:
    assert install(veil, make(tar_of({"demo/bin/demo": content}))).state == FAILED
    assert left(tmp_path) == []


@posix_only
def test_programs_of_the_system_come_first_if_they_are_good_enough(make: Make, tmp_path: Path) -> None:
    path = tmp_path / "system" / "demo"

    def offer(content: bytes) -> str:
        path.unlink(missing_ok=True)
        path.write_bytes(content)
        path.chmod(0o700)
        return str(make(b"x", probe=("--list",), needs=("fast",)).public({})[0]["state"])

    assert offer(script("2.5", "fast")) == "system"
    assert offer(script("1.9", "fast")) == "missing"  # Too old.
    assert offer(script("2.5", "slow")) == "missing"  # Without an important part.
    assert offer(b"#!/bin/sh\nexit 3\n") == "missing"


def test_kept_files_are_compared_each_time(veil: Application, make: Make, tmp_path: Path) -> None:
    binaries = make(b"original", members={}, version_options=())
    with pytest.raises(Problem):
        binaries.files("demo")
    install(veil, binaries)
    (path,) = binaries.files("demo")
    path.write_bytes(b"0riginal")
    with pytest.raises(Problem, match="damaged"):
        binaries.files("demo")


def test_a_download_can_be_stopped(veil: Application, make: Make, web: FakeWeb, tmp_path: Path) -> None:
    binaries = make(bytes(1000))
    release = threading.Event()

    def slowly(write: Callable[[bytes], None]) -> None:
        write(bytes(100))
        release.wait(10)

    web.pages[SITE] = Answer(headers={"Content-Length": "1000"}, chunks=slowly)
    job = binaries.install(["demo"])
    wait_for(lambda: (running := veil.jobs.get(job.id)) and running.part > 0)
    assert binaries.install(["demo"]).id == job.id  # A second click does not start another one.
    assert binaries.public({})[0]["job"] == job.id
    veil.jobs.cancel(job.id)
    assert finish(veil.jobs, job.id).state == CANCELLED
    release.set()
    assert left(tmp_path) == []


def test_a_full_disk_is_noticed_before_the_download(
    veil: Application, make: Make, web: FakeWeb, monkeypatch: pytest.MonkeyPatch
) -> None:
    binaries = make(b"data")
    usage = namedtuple("usage", "total used free")
    job = None
    monkeypatch.setattr(veil.jobs, "_check_space", lambda handler: None)
    monkeypatch.setattr(shutil, "disk_usage", lambda path: usage(10**12, 10**12, 10**6))
    job = install(veil, binaries)
    assert (job.state, job.error) == (FAILED, "There is not enough free disk space.")
    assert web.requests == []


def test_leftovers_of_a_crash_are_removed(make: Make, tmp_path: Path) -> None:
    binaries = make(b"x")
    (tmp_path / "programs" / ".veil-abc").mkdir(parents=True)
    (tmp_path / "programs" / ".veil-abc" / "demo").write_bytes(b"half")
    binaries.clean_up()
    assert left(tmp_path) == []


# --- Libraries, and parts such as languages ---


def file_of(name: str, data: bytes) -> Source:
    return Source(f"https://{name}.example/{name}.data", len(data), hashlib.sha256(data).hexdigest())


def zip_of(files: dict[str, bytes]) -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return data.getvalue()


HELPER = """import sys
data = open(sys.argv[2], "rb").read()
print("version 3.1" if sys.argv[1] == "--try" and data == b"good" else "no")
"""


class Shelf:
    """A library that a helper loads, with three parts."""

    def __init__(self, veil: Application, web: FakeWeb, tmp_path: Path, content: bytes = b"good", **changes: Any) -> None:  # fmt: skip
        self.veil, self.web, self.folder = veil, web, tmp_path / "programs"
        (tmp_path / "core").mkdir()
        (tmp_path / "core" / "helper.py").write_text(HELPER)
        data = zip_of({"demo.libs/libdemo.so": content, "../LICENSE": b"free"})
        web.pages[SITE] = Answer(body=data)
        source = Source(f"https://{SITE}/demo.whl", len(data), hashlib.sha256(data).hexdigest(),
                        {"demo.libs/libdemo.so": "demo.so", "../LICENSE": "LICENSE.txt"})  # fmt: skip
        whole = package(b"", version_options=(), from_system=False, library=True, tried_by="helper.py",
                        sources={"linux-x64": (source,)}, parts_name="Words")  # fmt: skip
        self.packages = [replace(whole, **changes)]
        for name in ("one", "two", "three"):
            self.packages.append(replace(whole, id=f"demo-{name}", name=name.title(), programs=(), library=False, tried_by="",
                                 part_of="demo", parts_name="", sources={"any": (file_of(name, name.encode()),)}))  # fmt: skip
            web.pages[f"{name}.example"] = Answer(body=name.encode())

    def offer(self, data: bytes) -> str:
        """One more part, and the name to install it with."""
        whole = self.packages[1]
        self.packages.append(replace(whole, id="demo-words", name="Words", sources={"any": (file_of("words", data),)}))  # fmt: skip
        return "demo-words"

    def open(self, computer: str = "linux-x64", system: tuple[int, ...] = (99,)) -> Binaries:
        return Binaries(self.folder, self.web.client(), self.veil.jobs, self.packages, computer, system=system)  # fmt: skip

    def install(self, binaries: Binaries, *names: str) -> Job:
        return finish(self.veil.jobs, binaries.install(list(names)).id)


@pytest.fixture
def shelf(veil: Application, web: FakeWeb, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Shelf:
    monkeypatch.setattr(binaries_module, "_CORE", tmp_path / "core")
    return Shelf(veil, web, tmp_path)


def test_a_part_brings_its_library_and_goes_alone(shelf: Shelf) -> None:
    binaries = shelf.open()
    job = shelf.install(binaries, "demo-one", "demo-two")
    assert (job.state, job.title) == (SUCCEEDED, "Setting up Demo, One and Two")
    library = binaries.find("demo")
    assert library is not None and library.read_bytes() == b"good"
    assert [part.id for part in binaries.parts("demo")] == ["demo-one", "demo-two"]
    assert [path.read_bytes() for path in binaries.files("demo-two")] == [b"two"]
    shown = {item["id"]: item for item in binaries.public({"demo": ["Scan"]})}
    assert shown["demo-one"]["part_of"] == "demo" and shown["demo"]["parts_name"] == "Words"
    assert shown["demo-one"]["from"] == ["one.example"] and shown["demo-one"]["needed_by"] == ["Scan"]
    assert [shown[name]["state"] for name in ("demo", "demo-one", "demo-two", "demo-three")] == ["own"] * 3 + ["missing"]  # fmt: skip
    binaries.remove("demo-one")
    assert binaries.find("demo") and [part.id for part in binaries.parts("demo")] == ["demo-two"]
    binaries.remove("demo")
    assert list(shelf.folder.iterdir()) == []


@pytest.mark.parametrize("computer", ["linux-x64", "macos-arm64", "windows-x64"])
def test_one_file_for_every_system_is_complete_without_an_ending(
    veil: Application, web: FakeWeb, tmp_path: Path, computer: str
) -> None:
    """On Windows, Veil once offered the same version again and again, because it missed an ``.exe``."""
    web.pages["demo.example"] = Answer(body=b"zip")
    single = package(b"", version_options=(), from_system=False, sources={"any": (Source("https://demo.example/demo", 3, hashlib.sha256(b"zip").hexdigest()),)})  # fmt: skip
    binaries = Binaries(tmp_path / "programs", web.client(), veil.jobs, [single], computer, system=(99,))
    assert finish(veil.jobs, binaries.install(["demo"]).id).state == SUCCEEDED
    (shown,) = binaries.public({})
    assert (shown["state"], shown["outdated"]) == ("own", False)


def test_files_that_stay_as_they_are_keep_their_own_names(
    veil: Application, web: FakeWeb, tmp_path: Path
) -> None:
    """Since 2.6.0, yt-dlp is two files with other names, and Veil offered the same version again and again."""
    web.pages["demo.example"] = Answer(body=b"zip")
    one = Source("https://demo.example/demo-3.1.whl", 3, hashlib.sha256(b"zip").hexdigest())
    single = package(b"", version_options=(), from_system=False, signed_updates=True, sources={"any": (one, replace(one, url="https://demo.example/more-1.whl"))})  # fmt: skip
    binaries = Binaries(tmp_path / "programs", web.client(), veil.jobs, [single], "linux-x64", system=(99,))
    assert finish(veil.jobs, binaries.install(["demo"]).id).state == SUCCEEDED
    assert not binaries.public({})[0]["outdated"]
    (tmp_path / "programs" / "demo" / "more-1.whl").unlink()
    assert binaries.public({})[0]["outdated"], "a part is missing"


def test_a_changed_part_is_never_used(shelf: Shelf) -> None:
    binaries = shelf.open()
    shelf.install(binaries, "demo-one")
    (path,) = binaries.files("demo-one")
    for wrong in (b"0ne", b"onee", b""):
        path.write_bytes(wrong)
        with pytest.raises(Problem, match="One is missing or damaged"):
            binaries.files("demo-one")


def test_a_wrong_part_does_not_stop_the_ones_before_it(shelf: Shelf) -> None:
    binaries = shelf.open()
    shelf.web.pages["two.example"] = Answer(body=b"tvo")
    job = shelf.install(binaries, "demo-one", "demo-two")
    assert job.state == FAILED and "Two is not the expected file" in job.error
    assert [part.id for part in binaries.parts("demo")] == ["demo-one"]
    assert not list(shelf.folder.glob(".veil-*"))


def test_another_click_waits_for_its_turn(shelf: Shelf) -> None:
    binaries = shelf.open()
    release = threading.Event()

    def slowly(write: Callable[[bytes], None]) -> None:
        release.wait(10)
        write(b"one")

    shelf.web.pages["one.example"] = Answer(headers={"Content-Length": "3"}, chunks=slowly)
    first = binaries.install(["demo-one"])
    second = binaries.install(["demo-one", "demo-two"])
    assert second.id != first.id and second.title == "Setting up Two"
    assert binaries.install(["demo-two"]).id == second.id  # Both are on their way already.
    busy = {item["id"]: item["job"] for item in binaries.public({})}
    assert busy == {"demo": first.id, "demo-one": first.id, "demo-two": second.id, "demo-three": ""}
    release.set()
    assert [finish(shelf.veil.jobs, job.id).state for job in (first, second)] == [SUCCEEDED] * 2
    assert len(binaries.parts("demo")) == 2 and not any(item["job"] for item in binaries.public({}))


@pytest.mark.parametrize("content", [b"bad", b""])
def test_a_library_that_does_not_load_is_refused(veil: Application, web: FakeWeb, tmp_path: Path,
                                                 monkeypatch: pytest.MonkeyPatch, content: bytes) -> None:  # fmt: skip
    monkeypatch.setattr(binaries_module, "_CORE", tmp_path / "core")
    shelf = Shelf(veil, web, tmp_path, content)
    binaries = shelf.open()
    job = shelf.install(binaries, "demo")
    assert (job.state, job.error) == (FAILED, "Demo does not work on this computer.")
    assert list(shelf.folder.iterdir()) == []


def test_nothing_is_offered_that_cannot_work_here(shelf: Shelf, web: FakeWeb) -> None:
    shelf.packages[0] = replace(shelf.packages[0], systems={"macos": (15,), "linux": (2, 27)}, sources=dict.fromkeys(
        ("linux-x64", "macos-arm64"), shelf.packages[0].sources["linux-x64"]))  # fmt: skip
    for computer, system, reason in (
        ("linux-x64", (2, 27), ""), ("linux-x64", (2, 41), ""), ("macos-arm64", (15, 1), ""),
        ("linux-x64", (2, 17), "not compatible with the version of Linux"), ("linux-x64", (), "version of Linux"),
        ("macos-arm64", (14, 7, 1), "Demo needs macOS 15 or newer."), ("windows-arm64", (), "There is no copy of Demo"),
    ):  # fmt: skip
        binaries = shelf.open(computer, system)
        shown = binaries.public({})
        assert all((reason in item["unavailable"]) and item["offered"] == (not reason) for item in shown)
        if reason:
            with pytest.raises(Problem, match=reason):
                binaries.install(["demo-one"])
    assert web.requests == []


def test_a_library_fits_the_python_and_not_the_computer(monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows with ARM also runs programs for x64."""
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(platform, "machine", lambda: "ARM64")
    monkeypatch.setattr(sysconfig, "get_platform", lambda: "win-amd64")
    assert (this_computer(), this_process()) == ("windows-arm64", "windows-x64")  # fmt: skip


@pytest.mark.parametrize("kind", ["escape", "bomb", "locked", "missing"])
def test_a_bad_archive_with_the_right_checksum_stays_harmless(
    shelf: Shelf, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    """The checksum prevents this already. The unpacking does not rely on it."""
    files = {"demo.libs/libdemo.so": b"good", "../LICENSE": b"free", "../../../evil": b"x", "/evil": b"x"}
    if kind == "bomb":
        monkeypatch.setattr(binaries_module, "MAX_UNPACKED", 1024 * 1024)
        files["demo.libs/libdemo.so"] = bytes(4 * 1024 * 1024)
    if kind == "missing":
        del files["demo.libs/libdemo.so"]
    data = zip_of(files)
    if kind == "locked":  # The flag for a password, in both places of the archive.
        data = data.replace(b"PK\x03\x04\x14\x00\x00", b"PK\x03\x04\x14\x00\x01")
        for system in (b"\x00", b"\x03"):  # Windows and the others.
            start = b"PK\x01\x02\x14" + system + b"\x14\x00"
            data = data.replace(start + b"\x00", start + b"\x01")
    old = shelf.packages[0].sources["linux-x64"][0]
    source = replace(old, size=len(data), sha256=hashlib.sha256(data).hexdigest())
    shelf.packages[0] = replace(shelf.packages[0], sources={"linux-x64": (source,)})
    shelf.web.pages[SITE] = Answer(body=data)
    job = shelf.install(shelf.open(), "demo")
    expected = {"escape": "", "bomb": "The download is larger than expected.", "locked": "The download of Demo is damaged. Please try again."}  # fmt: skip
    assert job.error == expected.get(kind, "The download of Demo is damaged. Please try again.")
    assert not list(tmp_path.rglob("evil")) and not Path("/evil").exists()
    assert (shelf.folder / "demo").exists() == (kind == "escape")


def test_a_large_part_only_needs_room_for_itself(shelf: Shelf, monkeypatch: pytest.MonkeyPatch) -> None:
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(shelf.veil.jobs, "_check_space", lambda handler: None)
    binaries = shelf.open()
    shelf.install(binaries, "demo")
    big = replace(shelf.packages[1].sources["any"][0], size=200_000_000)
    binaries._packages["demo-one"] = replace(shelf.packages[1], sources={"any": (big,)})
    for free, error in ((DISK_RESERVE + 399_000_000, "There is not enough free disk space."),
                        (DISK_RESERVE + 401_000_000, "One is not the expected file")):  # fmt: skip
        monkeypatch.setattr(shutil, "disk_usage", lambda path, free=free: usage(10**12, 10**12 - free, free))
        assert error in shelf.install(binaries, "demo-one").error


# --- Page ---


@pytest.mark.parametrize(
    "wanted",
    [None, [], "ffmpeg", ["unknown"], [["ffmpeg"]], [{}], ["../ffmpeg"], ["ffmpeg"] * 2, ["ffmpeg"] * 999],
)
def test_only_known_programs_can_be_asked_for(browser: Browser, web: FakeWeb, wanted: Any) -> None:
    assert browser.post("/api/programs/install", {"programs": wanted}).status == 400
    assert browser.post("/api/programs/remove", {"program": "../data"}).status == 400
    assert web.requests == []


def test_programs_need_a_login(server: Browser) -> None:
    assert server.get("/api/programs").status == 401
    assert server.post("/api/programs/install", {"programs": ["ffmpeg"]}).status in {401, 403}


def test_nothing_is_fetched_without_a_click(browser: Browser, web: FakeWeb) -> None:
    assert {item["id"] for item in browser.get("/api/programs").json["programs"]} == {p.id for p in PACKAGES}
    assert web.requests == []


# --- Catalogue ---


def test_the_version_of_the_system_is_only_asked_for_when_it_matters(
    folders: Folders, web: FakeWeb, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On a Mac, the answer needs a reader for XML. A start of Veil has no use for that."""
    asked: list[bool] = []

    def answer() -> tuple[int, ...]:
        asked.append(True)
        return (99,)

    monkeypatch.setattr(binaries_module, "system_version", answer)
    app = Application(folders, outbound=web.client(), announce=lambda code: None)
    try:
        assert not asked
        app.binaries.public({})
        app.binaries.public({})
        assert len(asked) == 1
    finally:
        app.close()


def test_every_download_is_pinned_for_every_kind_of_computer() -> None:
    kinds = {
        f"{system}-{machine}" for system in ("linux", "macos", "windows") for machine in ("x64", "arm64")
    }
    for item in PACKAGES:
        # Nobody makes one library for Windows with ARM. Veil is a program for x64 there, too. A Mac needs no help for its graphics.
        fewer = [kinds - {"windows-arm64"}, kinds - {"macos-x64", "macos-arm64"}] if item.library else []
        assert set(item.sources) in ({"any"}, kinds, *fewer)
        for sources in item.sources.values():
            assert len({source.name for source in sources}) == len(sources)
            for source in sources:
                assert source.url.startswith("https://") and "latest" not in source.url
                assert re.fullmatch(r"[0-9a-f]{64}", source.sha256) and source.size > (
                    1_000 if source.name.endswith(".json") else 10_000
                )
                assert not re.search("nonfree|unstable|/main/|/master/", source.url)
                assert all(
                    re.fullmatch(r"[A-Za-z0-9][\w.+-]*", part)
                    for name in source.members.values()
                    for part in name.split("/")
                )
    assert this_computer().split("-")[0] in {"linux", "macos", "windows"} or sys.platform


@pytest.mark.skipif(sys.platform != "win32" or not FOLDER, reason="only with the programs for Windows")
def test_windows_needs_nothing_that_is_not_there() -> None:
    """Whisper once worked on every computer of GitHub, and on no computer without the runtime of Visual C++."""
    checked = 0
    for item in PACKAGES:
        folder = Path(FOLDER) / item.id
        if item.programs and folder.is_dir():
            files = {file.name: file.read_bytes() for file in folder.iterdir() if file.is_file()}
            assert not missing(files), item.name
            checked += 1
    assert checked >= 5


def test_a_missing_library_is_noticed() -> None:
    """A program that needs one library that Windows has, one beside it, and one that is nowhere."""
    names = (b"KERNEL32.dll", b"beside.dll", b"MSVCP140.dll")
    data = bytearray(1024)
    data[:2], data[0x3C:0x40] = b"MZ", struct.pack("<I", 64)
    struct.pack_into("<HH", data, 64 + 4, 0x8664, 1)
    struct.pack_into("<H", data, 64 + 20, 240)
    struct.pack_into("<H", data, 64 + 24, 0x20B)
    struct.pack_into("<I", data, 64 + 24 + 112 + 8, 0x1000)  # Where the list of libraries is.
    struct.pack_into("<8sIIII", data, 64 + 24 + 240, b".rdata", 512, 0x1000, 512, 512)
    for number, name in enumerate(names):
        struct.pack_into("<I", data, 512 + 20 * number + 12, 0x1000 + 100 + 20 * number)
        data[512 + 100 + 20 * number : 512 + 100 + 20 * number + len(name)] = name
    program = bytes(data)
    assert needed(program) == {"kernel32.dll", "beside.dll", "msvcp140.dll"}
    assert missing({"demo.exe": program, "Beside.dll": b""}) == {"demo.exe": {"msvcp140.dll"}}
    assert not missing({"demo.exe": program, "beside.dll": b"", "msvcp140.dll": b""})


def test_what_needs_the_runtime_of_microsoft_brings_it() -> None:
    for name in ("whisper", "llama", "tesseract"):
        for kind, sources in next(item for item in PACKAGES if item.id == name).sources.items():
            brought = {file for source in sources for file in source.members.values()}
            assert ({"msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"} <= brought) == kind.startswith(
                "windows"
            )


def test_every_part_belongs_to_something() -> None:
    known = {item.id: item for item in PACKAGES}
    assert len(known) == len(PACKAGES) and all(re.fullmatch(r"[a-z][a-z-]{1,31}", name) for name in known)
    for item in PACKAGES:
        if item.part_of:
            whole = known[item.part_of]
            assert whole.parts_name and not whole.part_of and not item.from_system
            if item.library:
                assert item.task and len(item.programs) == 1  # It helps the whole, and is no model.
                continue
            assert not item.programs and set(item.sources) == {"any"}
            archives = [source for source in item.sources["any"] if source.members]
            assert not archives or len(item.sources["any"]) == 1, "either files or one archive"
        if item.library and not item.part_of:
            assert not item.from_system and (Path(binaries_module.__file__).parent / item.tried_by).is_file()


def test_every_program_is_in_the_notices() -> None:
    notices = (Path(__file__).parents[1] / "THIRD_PARTY_NOTICES.md").read_text("utf-8")
    for item in PACKAGES:
        assert (item.homepage if item.part_of else f"{item.name} {item.version}") in notices
        assert item.licence in notices


def test_a_missing_page_is_explained(veil: Application, make: Make, web: FakeWeb) -> None:
    binaries = make(b"data")
    web.pages[SITE] = lambda seen: Answer(404) if isinstance(seen, Seen) else Answer()
    assert "not available" in install(veil, binaries).error


def test_everything_in_the_catalogue_fits_into_one_task() -> None:
    """The largest model has more than 5 GB. A limit below that ended its download in the middle."""
    for computer in ("linux-x64", "windows-x64", "macos-arm64"):
        size = sum(
            source.size
            for package in PACKAGES
            for source in package.sources.get(computer) or package.sources.get("any") or ()
        )
        assert size < binaries_module.MAX_FETCHED


@pytest.mark.parametrize("honest", [True, False])
def test_an_interrupted_download_goes_on_where_it_stopped(shelf: Shelf, web: FakeWeb, monkeypatch: pytest.MonkeyPatch, honest: bool) -> None:  # fmt: skip
    """``honest``: the server can send the rest. Another one only has the whole file again."""
    monkeypatch.setattr(fetch, "PAUSES", (0.01, 0.01, 0.01))
    data = hashlib.sha256(b"x").digest() * 30_000
    words = shelf.offer(data)
    asked: list[str] = []

    def page(seen: Seen) -> Answer:
        wanted = seen.headers.get("Range", "")
        asked.append(wanted)
        start = int(wanted.removeprefix("bytes=").removesuffix("-")) if wanted and honest else 0
        rest = data[start:]
        if len(asked) < 3:  # The connection ends too early.
            head = {"Content-Length": str(len(rest))}
            body = rest[:300_000]
        else:
            head, body = {}, rest
        if wanted and honest:
            head["Content-Range"] = f"bytes {start}-{len(data) - 1}/{len(data)}"
        return Answer(206 if wanted and honest else 200, head, body)

    web.pages["words.example"] = page
    job = shelf.install(shelf.open(), words)
    assert (job.state, job.error) == (SUCCEEDED, "")
    assert len(asked) == 3 and asked[0] == "" and all(one.startswith("bytes=") for one in asked[1:])


def test_a_server_that_sends_another_part_is_not_believed(shelf: Shelf, web: FakeWeb, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(fetch, "PAUSES", (0.01,))
    data = b"abcdefgh" * 50_000
    words = shelf.offer(data)

    def page(seen: Seen) -> Answer:
        if "Range" not in seen.headers:
            return Answer(200, {"Content-Length": str(len(data))}, data[:200_000])
        return Answer(206, {"Content-Range": f"bytes 0-{len(data) - 1}/{len(data)}"}, data)

    web.pages["words.example"] = page
    job = shelf.install(shelf.open(), words)
    assert job.state == FAILED and "interrupted" in job.error
