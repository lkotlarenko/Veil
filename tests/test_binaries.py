# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Programs such as FFmpeg: found on the system or fetched with one click."""

from __future__ import annotations

import hashlib
import io
import os
import re
import shutil
import stat
import sys
import tarfile
import threading
import zipfile
from collections import namedtuple
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import Answer, Browser, FakeWeb, Seen, finish, wait_for
from veil.app import Application
from veil.core import binaries as binaries_module
from veil.core.binaries import Binaries
from veil.core.binary_catalog import PACKAGES, Package, Source
from veil.core.errors import Problem
from veil.core.jobs import CANCELLED, FAILED, SUCCEEDED, Job

SITE = "programs.example"
posix_only = pytest.mark.skipif(os.name == "nt", reason="the example program is a shell script")


def script(version: str = "3.1", more: str = "") -> bytes:
    return f"#!/bin/sh\necho 'demo version {version} {more}'\n".encode()


def tar_of(files: dict[str, bytes], link: str = "") -> bytes:
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:xz") as tar:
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


# --- Page ---


@pytest.mark.parametrize(
    "wanted", [None, [], "ffmpeg", ["unknown"], [["ffmpeg"]], [{}], ["../ffmpeg"], ["ffmpeg"] * 9]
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


def test_every_download_is_pinned_for_every_kind_of_computer() -> None:
    kinds = {
        f"{system}-{machine}" for system in ("linux", "macos", "windows") for machine in ("x64", "arm64")
    }
    for item in PACKAGES:
        assert set(item.sources) in ({"any"}, kinds)
        for sources in item.sources.values():
            for source in sources:
                assert source.url.startswith("https://") and "latest" not in source.url
                assert re.fullmatch(r"[0-9a-f]{64}", source.sha256) and source.size > 10_000
                assert not re.search("nonfree|unstable", source.url)
    assert binaries_module.this_computer().split("-")[0] in {"linux", "macos", "windows"} or sys.platform


def test_every_program_is_in_the_notices() -> None:
    notices = (Path(__file__).parents[1] / "THIRD_PARTY_NOTICES.md").read_text("utf-8")
    for item in PACKAGES:
        assert f"{item.name} {item.version}" in notices and item.licence in notices


def test_a_missing_page_is_explained(veil: Application, make: Make, web: FakeWeb) -> None:
    binaries = make(b"data")
    web.pages[SITE] = lambda seen: Answer(404) if isinstance(seen, Seen) else Answer()
    assert "not available" in install(veil, binaries).error
