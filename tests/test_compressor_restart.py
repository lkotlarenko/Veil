# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Veil is closed in the middle of a batch. The next start goes on with the files that are missing."""

from __future__ import annotations

import io
import threading
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.files import noise
from tests.helpers import Browser, FakeWeb, wait_for
from veil.addons.compressor.making import Maker
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application
from veil.core.folders import Folders
from veil.core.job import SUCCEEDED, Job
from veil.core.media.work import Made

NAMES = ["a.png", "b.png", "c.png", "d.png"]


class Pause:
    """The work on one file takes until Veil closes."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.made: list[str] = []
        self.at = "c.png"
        self.there = threading.Event()
        real = Maker.make

        def make(maker: Maker, job: Job, file: Any, *rest: Any) -> Made:
            if file.name == self.at:
                self.there.set()
                while True:
                    job.check()
                    threading.Event().wait(0.01)
            self.made.append(file.name)
            return real(maker, job, file, *rest)

        monkeypatch.setattr(Maker, "make", make)


@pytest.fixture
def pause(monkeypatch: pytest.MonkeyPatch) -> Pause:
    return Pause(monkeypatch)


@pytest.fixture
def media(gallery: GalleryAddon) -> Path:
    folder = gallery.context.folders("folders")[0]
    for item in folder.iterdir():
        item.unlink()
    for number, name in enumerate(NAMES):
        noise(folder / name, 300 + 40 * number)
    return folder


@pytest.fixture
def again(veil: Application, folders: Folders, web: FakeWeb) -> Iterator[Any]:
    started: list[Application] = []

    def start() -> Application:
        veil.close()
        started.append(Application(folders, outbound=web.client(), announce=lambda code: None))
        started[-1].start()
        return started[-1]

    yield start
    for app in started:
        app.close()


def finished(app: Application, job_id: str) -> Job:
    wait_for(lambda: (job := app.jobs.get(job_id)) is not None and job.finished, 60)
    job = app.jobs.get(job_id)
    assert job is not None and job.state == SUCCEEDED, job and job.error
    return job


@pytest.mark.parametrize("where", ["folder", "download", "both"])
def test_a_batch_goes_on(veil: Application, gallery: GalleryAddon, browser: Browser, media: Path, pause: Pause, again: Any, where: str) -> None:  # fmt: skip
    gallery.index.scan(lambda: None, lambda seen: None)
    found = {item["name"]: item["ref"] for item in browser.get("/api/files?source=gallery&limit=60").json["items"]}  # fmt: skip
    folder = browser.get("/api/shared-folders").json["folders"][0]["id"] if where != "download" else ""
    data = {"files": [found[name] for name in NAMES], "folder": folder, "download": "zip" if where == "both" else "", "preset": "small"}  # fmt: skip
    reply = browser.post("/api/addons/compressor/start", data)
    assert reply.status == 200, reply.json
    assert pause.there.wait(30)
    assert pause.made == ["a.png", "b.png"]
    pause.at = ""
    job = finished(again(), reply.json["job"]["id"])
    assert pause.made == NAMES, "nothing is done twice"
    assert [row["state"] for row in job.result["files"]] == ["done"] * 4
    made = sorted(row["name"] for row in job.result["files"])
    if where != "download":
        assert sorted(path.name for path in (media / "Compressed").iterdir()) == made
    if where != "folder":
        with zipfile.ZipFile(io.BytesIO((job.folder / job.file).read_bytes())) as archive:
            assert sorted(archive.namelist()) == made and archive.testzip() is None


def test_a_whole_folder_goes_on(veil: Application, browser: Browser, media: Path, pause: Pause, again: Any) -> None:  # fmt: skip
    top = browser.get("/api/addons/compressor/folders").json["folders"][0]["id"]
    reply = browser.post("/api/addons/compressor/folder", {"folder": top, "media": "all", "preset": "small"})
    assert reply.status == 200, reply.json
    assert pause.there.wait(30)
    pause.at = ""
    app = again()
    finished(app, reply.json["job"]["id"])
    assert pause.made == NAMES, "nothing is done twice"
    run = app.addons.addons["compressor"].whole._runs.find(reply.json["run"])
    assert [row.state for row in run.rows] == ["done"] * 4


def test_a_result_that_is_gone_is_made_again(veil: Application, gallery: GalleryAddon, browser: Browser, media: Path, pause: Pause, again: Any) -> None:  # fmt: skip
    gallery.index.scan(lambda: None, lambda seen: None)
    found = {item["name"]: item["ref"] for item in browser.get("/api/files?source=gallery&limit=60").json["items"]}  # fmt: skip
    reply = browser.post("/api/addons/compressor/start", {"files": [found[name] for name in NAMES], "folder": "", "preset": "small"})  # fmt: skip
    assert pause.there.wait(30)
    pause.at = ""
    job_id = reply.json["job"]["id"]
    for path in (veil.jobs.folder / job_id / "ready").iterdir():
        path.write_bytes(b"half")
    job = finished(again(), job_id)
    assert pause.made == ["a.png", "b.png", *NAMES]
    with zipfile.ZipFile(io.BytesIO((job.folder / job.file).read_bytes())) as archive:
        assert len(archive.namelist()) == 4 and archive.testzip() is None
