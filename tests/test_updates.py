# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Looking for, fetching and preparing new versions, with a fake GitHub and keys of the test."""

from __future__ import annotations

import hashlib
import io
import json
import stat
import sys
import time
import zipfile
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import PASSWORD, Answer, Browser, FakeWeb, finish, wait_for
from tests.signing import Signer
from veil import __version__
from veil.app import Application
from veil.core import updates as module
from veil.core.binary_catalog import YT_DLP as CATALOGUED
from veil.core.errors import Problem
from veil.core.folders import Folders
from veil.core.job import CANCELLED, FAILED, SUCCEEDED, UNFINISHED
from veil.core.signed_programs import LIST
from veil.core.updates import NEWEST
from veil.core.versions import PROGRAM, State, Versions
from veil.security.trusted_keys import YT_DLP
from veil.security.updates import UpdateRefused

RELEASE = "github.com/lkotlarenko/Veil/releases/download/"
STORAGE = "release-assets.githubusercontent.com"
ADDRESS = NEWEST.removeprefix("https://")
NEW = "9.0.0"


def archive(files: dict[str, bytes] | None = None, mode: int = 0o600) -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as zipped:
        for name, content in ({PROGRAM: b"program", "lib/x": b"y"} if files is None else files).items():
            entry = zipfile.ZipInfo(name)
            entry.external_attr = (stat.S_IFREG | mode) << 16
            zipped.writestr(entry, content)
    return data.getvalue()


class GitHub:
    """Publishes signed versions on the fake web, and lies if a test wants that."""

    def __init__(self, web: FakeWeb, signer: Signer) -> None:
        self.web = web
        self.signer = signer

    @staticmethod
    def _dates(expires: int) -> dict[str, str]:
        now = datetime.now(UTC)
        return {
            "published_at": f"{now - timedelta(days=200):%Y-%m-%dT%H:%M:%SZ}",
            "expires_at": f"{now + timedelta(days=expires):%Y-%m-%dT%H:%M:%SZ}",
        }

    def _file(self, place: str, content: bytes, served: bytes | None) -> dict[str, Any]:
        # GitHub answers with a redirect to its storage.
        path = f"/files/{hashlib.sha256(place.encode()).hexdigest()}"
        self.web.pages[place] = Answer(302, {"Location": f"https://{STORAGE}{path}"})
        self.web.pages[STORAGE + path] = Answer(body=content if served is None else served)
        return {
            "name": place.rsplit("/", 1)[-1],
            "url": f"https://{place}",
            "size": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
        }

    def _publish(self, address: str, facts: dict[str, Any], domain: str) -> None:
        data = json.dumps(self.signer.content(domain=domain, **facts)).encode()
        self.web.pages[address] = Answer(body=data)
        self.web.pages[f"{address}.sig"] = Answer(body=self.signer.sign(data, domain))

    def release(
        self,
        version: str = NEW,
        content: bytes | None = None,
        *,
        served: bytes | None = None,
        sequence: int = 90_000_000,
        expires: int = 100,
        **changes: Any,
    ) -> None:
        place = f"{RELEASE}v{version}/Veil-{version}-linux-x64-update.zip"
        file = self._file(place, archive() if content is None else content, served)
        facts = {"version": version, "sequence": sequence, "files": {"linux-x64": file}}
        self._publish(ADDRESS, {**facts, **self._dates(expires), **changes}, "veil-release-manifest-v1")

    def ytdlp(self, version: str, number: int, content: bytes = b"zip", served: bytes | None = None) -> None:
        file = self._file(f"github.com/yt-dlp/yt-dlp/releases/download/{version}/yt-dlp", content, served)
        facts = {"version": version, "sequence": number, "files": {"any": file}, **self._dates(50)}
        self._publish(f"{RELEASE}ytdlp-{number}/veil-ytdlp.json", facts, YT_DLP)
        listed = [{"ref": f"refs/tags/ytdlp-{one}"} for one in (1, number, "x")]
        self.web.pages[LIST.removeprefix("https://")] = Answer(body=json.dumps(listed).encode())

    def show_instead(self, address: str, other: str) -> None:
        """Serve a genuine manifest and its signature at the place of another one."""
        for ending in ("", ".sig"):
            self.web.pages[address + ending] = self.web.pages[other + ending]


@pytest.fixture
def github(web: FakeWeb) -> GitHub:
    return GitHub(web, Signer())


@pytest.fixture
def versions(folders: Folders, tmp_path: Path) -> Versions:
    return Versions(folders.data / "app", tmp_path / "installed")


@pytest.fixture
def app(
    folders: Folders, web: FakeWeb, github: GitHub, versions: Versions, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Application]:
    """Veil from an installer, on a Linux computer."""
    monkeypatch.setattr(module, "PAUSE", 0.0)
    monkeypatch.setattr(module, "this_computer", lambda: "linux-x64")
    versions.save(State(current="0.16.0"))
    app = Application(
        folders,
        outbound=web.client(),
        announce=lambda code: None,
        versions=versions,
        keys=github.signer.keys,
    )
    app.start()
    yield app
    app.close()


@pytest.fixture
def page(app: Application, serve: Callable[[Application], Browser]) -> Browser:
    browser = serve(app)
    app.owner.set(PASSWORD)
    browser.login()
    return browser


def test_an_update_from_the_first_look_to_the_restart(
    app: Application, page: Browser, github: GitHub, web: FakeWeb, versions: Versions
) -> None:
    assert page.get("/api/update").json["state"] == "unknown"
    assert web.requests == [], "Veil asks no one by itself"
    github.release()
    found = page.post("/api/update/look").json
    assert (found["state"], found["newest"], found["size"] > 0) == ("available", NEW, True)
    job = page.post("/api/update/install").json["job"]
    assert finish(app.jobs, job["id"]).state == SUCCEEDED
    folder = versions.updates / NEW
    assert (folder / PROGRAM).read_bytes() == b"program"
    assert (folder / "lib" / "x").read_bytes() == b"y"
    state = versions.load()
    assert (state.current, state.pending) == ("0.16.0", NEW), "only the launcher may start it"
    assert page.get("/api/update").json["state"] == "ready"
    assert page.post("/api/update/install").status == 400
    assert page.post("/api/restart").status == 200
    assert app.restarting
    assert {seen.headers["User-Agent"] for seen in web.requests} == {"Veil"}, "nothing else is sent"


def test_an_update_on_windows_starts_nothing(
    page: Browser, app: Application, github: GitHub, versions: Versions, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A damaged program shows a message there and waits for a click, in the middle of the update."""
    started: list[Path] = []
    monkeypatch.setattr("veil.core.updates.run", lambda program, *more, **options: started.append(program))
    monkeypatch.setattr("veil.core.updates.WINDOWS", True)
    github.release()
    page.post("/api/update/look")
    job = page.post("/api/update/install").json["job"]
    assert finish(app.jobs, job["id"]).state == SUCCEEDED
    assert started == [] and versions.load().pending == NEW


@pytest.mark.skipif(sys.platform == "win32", reason="Windows does without")
@pytest.mark.parametrize("ending", ["exit 0", "exit 1"])
def test_the_system_can_check_a_new_version_before_it_is_tried(
    page: Browser, app: Application, github: GitHub, versions: Versions, tmp_path: Path, ending: str
) -> None:
    """macOS checks every new file on its first use. That must not count as a slow start."""
    seen = tmp_path / "seen"
    script = f"#!/bin/sh\necho \"$@\" >> '{seen}'\n{ending}\n"
    github.release(content=archive({PROGRAM: script.encode()}, mode=0o700))
    page.post("/api/update/look")
    job = page.post("/api/update/install").json["job"]
    assert finish(app.jobs, job["id"]).state == SUCCEEDED
    assert seen.read_text() == "--warm-up\n"
    assert versions.load().pending == NEW, "only the launcher decides whether it works"


def test_the_newest_version_needs_nothing(page: Browser, github: GitHub) -> None:
    for version in ("0.1.0", __version__):
        github.release(version)
        assert page.post("/api/update/look").json["state"] == "current"
        assert page.post("/api/update/install").status == 400


def lie_about_content(github: GitHub) -> None:
    good = archive()
    github.release(content=good, served=good[:-1] + bytes([good[-1] ^ 1]))


def lie_about_size(github: GitHub) -> None:
    github.release(served=archive() + b"more")


def cut(github: GitHub) -> None:
    github.release(served=archive()[:-10])


def climb_out(github: GitHub) -> None:
    github.release(content=archive({PROGRAM: b"", "../../evil": b"evil"}))


def leave_out_the_program(github: GitHub) -> None:
    github.release(content=archive({"readme.txt": b"hello"}))


def send_elsewhere(github: GitHub) -> None:
    github.release()
    place = f"{RELEASE}v{NEW}/Veil-{NEW}-linux-x64-update.zip"
    github.web.pages[place] = Answer(302, {"Location": "https://evil.example/update.zip"})
    github.web.pages["evil.example/update.zip"] = Answer(body=archive())


@pytest.mark.parametrize(
    "trick", [lie_about_content, lie_about_size, cut, climb_out, leave_out_the_program, send_elsewhere]
)
def test_a_manipulated_update_leaves_nothing_behind(
    app: Application, github: GitHub, versions: Versions, trick: Callable[[GitHub], None]
) -> None:
    trick(github)
    app.updates.look()
    job = finish(app.jobs, app.updates.install().id)
    assert job.state == FAILED and job.error
    assert versions.load().pending == ""
    assert [path for path in versions.home.rglob("*") if path.is_file()] == [versions.home / "state.json"]
    assert not list(app.folders.data.parent.rglob("evil"))
    assert "evil.example" not in {seen.host for seen in github.web.requests}


def test_information_that_is_not_genuine_is_refused(page: Browser, github: GitHub) -> None:
    look = "/api/update/look"
    GitHub(github.web, Signer()).release()
    assert page.post(look).status == 502, "signed by a stranger"
    github.ytdlp("2099.01.01", 5)
    github.show_instead(ADDRESS, f"{RELEASE}ytdlp-5/veil-ytdlp.json")
    assert page.post(look).status == 502, "a real signature, but for another purpose"
    github.release(expires=-10)
    reply = page.post(look)
    assert reply.status == 502 and "too old" in reply.json["error"]
    github.web.pages[ADDRESS] = Answer(302, {"Location": "https://evil.example/veil-release.json"})
    assert page.post(look).status == 502
    github.web.pages[ADDRESS] = Answer(404)
    assert page.post(look).status == 502
    assert page.get("/api/update").json["state"] == "unknown"
    assert "evil.example" not in {seen.host for seen in github.web.requests}


def test_an_older_number_is_refused_even_with_a_higher_version(
    app: Application, github: GitHub, versions: Versions
) -> None:
    versions.save(State(current="0.16.0", sequence=95_000_000))
    github.release(sequence=94_000_000)
    with pytest.raises(UpdateRefused):
        app.updates.look()


def test_a_version_that_failed_can_be_tried_again_by_the_owner(
    app: Application, github: GitHub, versions: Versions
) -> None:
    notice = {"kind": "failed", "version": NEW, "reason": "late"}
    versions.save(State(current="0.16.0", failed_versions={NEW: 1.0}, notice=notice))
    github.release()
    app.updates.look()
    shown = app.updates.public()
    assert (shown["failed_before"], shown["state"], shown["notice"]) == (True, "available", notice)
    assert finish(app.jobs, app.updates.install().id).state == SUCCEEDED
    state = versions.load()
    assert (state.pending, state.failed_versions, state.notice) == (NEW, {}, {})


def test_the_notice_after_a_failed_update_can_be_closed(page: Browser, versions: Versions) -> None:
    versions.save(State(current="0.16.0", notice={"kind": "failed", "version": NEW}))
    assert page.get("/api/update").json["notice"]["kind"] == "failed"
    assert page.post("/api/update/dismiss").json["notice"] == {}
    assert versions.load().current == "0.16.0"


def test_a_version_that_needs_a_new_launcher_comes_with_its_installer(
    app: Application, github: GitHub
) -> None:
    github.release(launcher=2)
    app.updates.look()
    assert app.updates.public()["state"] == "installer"
    with pytest.raises(Problem):
        app.updates.install()


def test_a_full_disk_is_noticed_first(
    app: Application, github: GitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    github.release()
    app.updates.look()
    monkeypatch.setattr(module, "DISK_RESERVE", 2**62)
    before = len(github.web.requests)
    job = finish(app.jobs, app.updates.install().id)
    assert job.state == FAILED and "disk space" in job.error
    assert len(github.web.requests) == before


def test_an_update_can_be_cancelled(app: Application, github: GitHub, versions: Versions) -> None:
    github.release()

    def slowly(write: Callable[[bytes], None]) -> None:
        for _ in range(500):
            write(b"x")
            time.sleep(0.02)

    for place in [place for place in github.web.pages if place.startswith(STORAGE)]:
        size = str(len(archive()))
        github.web.pages[place] = Answer(headers={"Content-Length": size}, chunks=slowly)
    app.updates.look()
    job = app.updates.install()
    assert app.updates.install().id == job.id, "a second click changes nothing"
    wait_for(lambda: (now := app.jobs.get(job.id)) and now.part > 0)
    app.jobs.cancel(job.id)
    wait_for(lambda: (now := app.jobs.get(job.id)) is None or now.state not in UNFINISHED)
    ended = app.jobs.get(job.id)
    assert ended is None or ended.state == CANCELLED
    assert versions.load().pending == ""


def test_looking_once_a_day_is_a_choice(
    app: Application, page: Browser, github: GitHub, versions: Versions, monkeypatch: pytest.MonkeyPatch
) -> None:
    github.release()
    assert not page.get("/api/update").json["regularly"]
    monkeypatch.setattr(module, "FIRST_LOOK", 0.05)
    told: list[str] = []
    app.listeners.append(lambda: told.append(app.updates.public()["state"]))
    assert page.post("/api/update/regularly", {"enabled": True}).json["regularly"]
    wait_for(lambda: "available" in told)
    assert versions.load().pending == "", "nothing is fetched without a click"
    assert not page.post("/api/update/regularly", {"enabled": False}).json["regularly"]
    assert app.updates._timer is None


def test_a_copy_from_the_source_folder_can_only_look(
    veil: Application, browser: Browser, github: GitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    github.release()
    monkeypatch.setattr(veil.updates, "_keys", github.signer.keys)
    assert browser.post("/api/update/look").json["state"] == "installer"
    assert browser.post("/api/update/install").status == 400
    assert browser.post("/api/restart").status == 200 and veil.restarting, "it can still begin again"


def test_all_of_this_needs_a_login(app: Application, serve: Callable[[Application], Browser]) -> None:
    stranger = serve(app)
    assert stranger.get("/api/update").status == 401
    for path in ("update/look", "update/install", "update/regularly", "update/dismiss", "restart"):
        assert stranger.post(f"/api/{path}").status == 401
    for path in ("programs/look", "programs/previous"):
        assert stranger.post(f"/api/{path}").status == 401


def test_strangers_and_copies_without_an_installer_cannot_remove_veil(
    app: Application, veil: Application, browser: Browser, serve: Callable[[Application], Browser]
) -> None:
    """Only refusals. Nothing is removed here."""
    assert serve(app).post("/api/uninstall", {"delete_data": True}).status == 401
    assert browser.post("/api/uninstall", {"delete_data": False}).status == 403
    assert not app.removing and not veil.removing


def test_removing_veil_needs_an_answer_about_the_data(app: Application, page: Browser) -> None:
    assert page.get("/api/update").json["can_remove"]
    assert page.post("/api/uninstall").status == 400
    assert not app.removing


# --- yt-dlp ---


def program(page: Browser) -> dict[str, Any]:
    programs: list[dict[str, Any]] = page.get("/api/programs").json["programs"]
    return next(item for item in programs if item["id"] == "yt-dlp")


def set_up(app: Application) -> str:
    return finish(app.jobs, app.binaries.install(["yt-dlp"]).id).state


def contents(app: Application) -> list[bytes]:
    return [path.read_bytes() for path in app.binaries.files("yt-dlp")]


def test_a_signed_ytdlp_replaces_the_one_of_the_catalogue_and_back(
    app: Application, page: Browser, github: GitHub
) -> None:
    github.ytdlp("2099.01.02", 3, b"first")
    assert program(page)["newest"] == CATALOGUED.version
    assert page.post("/api/programs/look", {"program": "yt-dlp"}).status == 200
    assert program(page)["newest"] == "2099.01.02"
    assert set_up(app) == SUCCEEDED and contents(app) == [b"first"]
    github.ytdlp("2099.02.03", 4, b"second")
    app.binaries.look("yt-dlp")
    assert program(page)["outdated"]
    assert set_up(app) == SUCCEEDED and contents(app) == [b"second"]
    now = program(page)
    assert (now["version"], now["previous"], now["outdated"]) == ("2099.02.03", "2099.01.02", False)
    assert page.post("/api/programs/previous", {"program": "yt-dlp"}).status == 200
    assert contents(app) == [b"first"]
    now = program(page)
    assert (now["version"], now["previous"], now["outdated"]) == ("2099.01.02", "", True)


def test_a_changed_ytdlp_is_never_used(app: Application, github: GitHub) -> None:
    github.ytdlp("2099.01.02", 3, b"good", served=b"evil")
    app.binaries.look("yt-dlp")
    assert set_up(app) == FAILED
    github.ytdlp("2099.01.02", 3, b"good")
    app.binaries.look("yt-dlp")
    assert set_up(app) == SUCCEEDED
    folder = app.folders.data / "programs" / "yt-dlp"
    (folder / "yt-dlp").write_bytes(b"evil")
    with pytest.raises(Problem, match="damaged"):
        app.binaries.files("yt-dlp")
    # Changing the manifest too does not help, because its signature is checked each time.
    manifest = json.loads((folder / "manifest.json").read_bytes())
    manifest["files"]["any"]["sha256"] = hashlib.sha256(b"evil").hexdigest()
    (folder / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(Problem, match="damaged"):
        app.binaries.files("yt-dlp")


def test_a_ytdlp_manifest_must_be_genuine_and_not_older(page: Browser, github: GitHub) -> None:
    def ask() -> int:
        return page.post("/api/programs/look", {"program": "yt-dlp"}).status

    github.ytdlp("2099.03.03", 7)
    assert ask() == 200
    github.ytdlp("2099.09.09", 6)
    assert ask() == 502, "someone hides the newest one"
    github.ytdlp("2099.03.03", 9)
    github.release()
    github.show_instead(f"{RELEASE}ytdlp-9/veil-ytdlp.json", ADDRESS)
    assert ask() == 502, "the signature of a release is no signature for yt-dlp"
    assert program(page)["newest"] == "2099.03.03"
    github.web.pages[LIST.removeprefix("https://")] = Answer(body=b'{"message": "no"}')
    assert ask() == 502
    assert page.post("/api/programs/look", {"program": "ffmpeg"}).status == 400


def test_an_older_signed_ytdlp_never_replaces_the_catalogue(
    app: Application, page: Browser, github: GitHub
) -> None:
    github.ytdlp("2020.01.01", 3)
    app.binaries.look("yt-dlp")
    assert program(page)["newest"] == CATALOGUED.version
