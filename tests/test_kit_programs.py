# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the programs of addons can do since version 1.3 of the kit: real tasks, with FFmpeg, the library and the cloud."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.community import Repository, allow, ask, install, manifest
from tests.helpers import Answer, Browser, FakeWeb, finish, wait_for
from tests.storage_servers import S3, Storage
from tests.test_community import send_text, service
from tests.tools import film, needs_tools, use_tools
from veil.app import Application
from veil.core.community import extras

pytestmark = needs_tools

PROGRAM = """
export default {
  routes: {
    async rows(data, veil) { return [await veil.db.all('SELECT ? AS a, ? AS b', [data, new Uint8Array([0, 255])]), await veil.db.get('SELECT 1 AS one WHERE 0')]; },
    async names(data, veil) {
      const names = [];
      for (const [name, value] of Object.entries(veil)) names.push(...(value && typeof value === 'object' ? Object.keys(value).map(key => `${name}.${key}`) : [name]));
      return names;
    },
    async settings(data, veil) { return veil.settings; },
    async news(data, veil) { await veil.tellPages({ hello: data }); },
    async heavy(data, veil) { return veil.library.fetch('https://files.example/a.txt', 'a.txt'); },
    async convert(data, veil) { return veil.ffmpeg.run(data); },
    async look(data, veil) { return veil.ffmpeg.about(data); },
  },
  tasks: {
    async pieces(data, veil) {
      const file = await veil.library.create('large.txt');
      for (let i = 0; i < 3; i += 1) await file.write(new Uint8Array(5 * 1024 ** 2).fill(65 + i));
      return file.finish();
    },
    async endless(data, veil) {
      const file = await veil.library.create('endless.txt');
      for (;;) { await file.write('x'.repeat(1000)); await veil.progress({ text: 'writing' }); }
    },
    async convert(data, veil) { return veil.ffmpeg.run(data); },
    async twice(data, veil) { await veil.ffmpeg.run(data); return veil.ffmpeg.run({ ...data, name: 'second.mp4' }); },
    async load(data, veil) { return veil.library.fetch(data.url, 'loaded.txt'); },
    async space(data, veil) { await veil.needSpace(data); return 'enough'; },
    async round(data, veil) {
      const [file] = veil.files.list();
      await veil.service.send({ ref: file.ref }, 'one.txt');
      const back = await veil.service.bring('one.txt', 'back.txt');
      return { about: await veil.service.about(), back: back.name, text: new TextDecoder().decode((await veil.library.read(back.id)).bytes) };
    },
  },
};
"""
RIGHTS = {"database": True, "library": True, "input_files": True, "services": True, "programs": ["ffmpeg"], "network": ["files.example"], "badge": True}  # fmt: skip


@pytest.fixture
def storage() -> Iterator[Storage]:
    server = Storage()
    yield server
    server.close()


@pytest.fixture
def addon(veil: Application, web: FakeWeb, browser: Browser) -> str:
    use_tools(veil)
    allow(veil)
    Repository(web).offer(
        manifest(entry_backend="backend.js", permissions=RIGHTS, migrations=["1.sql"], settings_schema=[{"name": "place", "kind": "service", "label": "Place"}]),
        {"backend.js": PROGRAM, "1.sql": "CREATE TABLE a (b);"},
    )  # fmt: skip
    return install(veil)


def run(browser: Browser, addon: str, name: str, data: Any = None) -> dict[str, Any]:
    return ask(browser, addon, "run", name=name, data=data)


def do(veil: Application, browser: Browser, addon: str, name: str, data: Any = None, **more: Any) -> Any:
    reply = ask(browser, addon, "task", name=name, data=data, **more)
    return finish(veil.jobs, reply["job"]["id"])


@pytest.fixture
def clip(addon: str, browser: Browser, veil: Application, tmp_path: Path) -> str:
    """A video in the library of the addon."""
    path = film(tmp_path / "clip.mp4", "-c:v", "libx264", "-c:a", "aac")
    return str(veil.own.guests.places.library.add(addon, "clip.mp4", path)["id"])


def test_the_guide_describes_everything_a_program_has(addon: str, browser: Browser) -> None:
    names = set(run(browser, addon, "names")["result"])
    guide = (Path(__file__).parents[1] / "docs" / "ADDON_SDK.md").read_text(encoding="utf-8")
    missing = {
        name
        for name in names
        if not name.startswith("settings") and not re.search(rf"\b{re.escape(name)}\b", guide)
    }
    assert len(names) >= 40 and missing == set()


def test_a_program_uses_its_database(addon: str, browser: Browser) -> None:
    found = run(browser, addon, "rows", "ü")["result"]
    assert found == [[{"a": "ü", "b": {"0": 0, "1": 255}}], None]


def test_large_files_pass_in_pieces(addon: str, browser: Browser, veil: Application) -> None:
    job = do(veil, browser, addon, "pieces")
    assert job.state == "succeeded", job.error
    found = job.result["answer"]
    data = veil.own.guests.places.library.path(addon, found["id"]).read_bytes()
    assert found["size"] == len(data) == 15 * 1024**2
    assert (data[:1], data[5 * 1024**2 :][:1], data[-1:]) == (b"A", b"B", b"C")


def test_a_stopped_task_leaves_nothing(addon: str, browser: Browser, veil: Application) -> None:
    job = ask(browser, addon, "task", name="endless", data=None)["job"]["id"]
    folder = veil.own.guests.places.library.folder(addon)
    wait_for(lambda: [path for path in folder.iterdir() if path.stat().st_size > 1000])
    browser.post("/api/jobs/cancel", {"id": job})
    assert finish(veil.jobs, job).state == "cancelled"
    wait_for(lambda: list(folder.iterdir()) == [])


def test_a_task_ends_after_its_time(addon: str, browser: Browser, veil: Application) -> None:
    for wrong in (9, 21601, -1, 0):
        assert browser.post(f"/api/addons/{addon}/task", {"name": "endless", "seconds": wrong}).status == 400
    job = do(veil, browser, addon, "endless", seconds=10)
    assert job.state == "failed" and "not finished in time" in job.error
    assert list(veil.own.guests.places.library.folder(addon).iterdir()) == []


def test_a_task_asks_for_room_first(addon: str, browser: Browser, veil: Application) -> None:
    assert do(veil, browser, addon, "space", 1000).result["answer"] == "enough"
    job = do(veil, browser, addon, "space", 2**52)
    assert job.state == "failed" and "space" in job.error
    for wrong in (-1, "5", None, 1.5):
        assert do(veil, browser, addon, "space", wrong).state == "failed"


def test_pages_hear_news(addon: str, browser: Browser, veil: Application) -> None:
    told: list[Any] = []
    publish = veil.events.publish

    def listen(kind: str, data: Any) -> None:
        told.append((kind, data))
        publish(kind, data)

    veil.events.publish = listen  # type: ignore[method-assign]
    run(browser, addon, "news", "x")
    assert ("addon", {"addon": addon, "data": {"hello": "x"}}) in told
    assert "error" in run(browser, addon, "news", "x" * 5000)


# --- Loading files ---


def test_files_come_straight_into_the_library(
    addon: str, browser: Browser, veil: Application, web: FakeWeb
) -> None:
    web.pages["files.example/a.txt"] = Answer(body=b"from outside")
    job = do(veil, browser, addon, "load", {"url": "https://files.example/a.txt"})
    assert job.state == "succeeded", job.error
    assert (
        veil.own.guests.places.library.path(addon, job.result["answer"]["id"]).read_bytes() == b"from outside"
    )
    assert "only works in a task" in run(browser, addon, "heavy")["error"]
    # A page with an error is no file.
    web.pages["files.example/gone.txt"] = Answer(404, body=b"not here")
    job = do(veil, browser, addon, "load", {"url": "https://files.example/gone.txt"})
    assert job.state == "failed" and "404" in job.error


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example/a",
        "http://127.0.0.1/a",
        "http://localhost/a",
        "http://169.254.169.254/",
        "file:///etc/passwd",
        "https://files.example.evil.example/a",
        "https://files.example@evil.example/a",
        "",
        None,
        5,
        "https://files.example/moved",
    ],
)
def test_files_only_come_from_servers_that_the_owner_saw(url: Any, addon: str, browser: Browser, veil: Application, web: FakeWeb) -> None:  # fmt: skip
    web.pages["files.example/moved"] = Answer(302, {"Location": "https://evil.example/a"})
    web.pages["evil.example"] = Answer(body=b"caught")
    job = do(veil, browser, addon, "load", {"url": url})
    assert job.state == "failed" and job.error
    assert all(seen.host != "evil.example" for seen in web.requests)
    assert list(veil.own.guests.places.library.folder(addon).iterdir()) == []


# --- FFmpeg ---


def test_ffmpeg_makes_a_file(addon: str, clip: str, browser: Browser, veil: Application) -> None:
    about = run(browser, addon, "look", {"id": clip})["result"]
    assert (about["video"]["width"], about["video"]["height"], about["name"]) == (320, 240, "clip.mp4") and about["audio"]  # fmt: skip
    job = do(veil, browser, addon, "convert", {"inputs": [{"id": clip, "start": 0.5, "length": 1}], "options": ["-vf", "scale=160:-2", "-an"], "name": "small.mp4"})  # fmt: skip
    assert job.state == "succeeded", job.error
    data = browser.get(f"/api/jobs/{job.id}/file").body
    assert data[4:8] == b"ftyp"
    job = do(veil, browser, addon, "convert", {"inputs": [{"id": clip}], "options": ["-vn"], "name": "sound.mp3", "library": True})  # fmt: skip
    assert job.state == "succeeded", job.error
    assert job.result["answer"]["kind"] == "audio"
    made = run(browser, addon, "look", {"id": job.result["answer"]["id"]})["result"]
    assert made["video"] is None and 1.5 < made["duration"] < 2.5
    assert "only works in a task" in run(browser, addon, "convert", {"inputs": [{"id": clip}], "options": [], "name": "a.mp4"})["error"]  # fmt: skip


def test_a_task_makes_one_file(addon: str, clip: str, browser: Browser, veil: Application) -> None:
    job = do(veil, browser, addon, "twice", {"inputs": [{"id": clip}], "options": ["-an"], "name": "a.mp4"})
    assert job.state == "failed" and "makes one file" in job.error


def test_ffmpeg_gives_no_way_around_the_right_to_a_library(veil: Application, web: FakeWeb, browser: Browser) -> None:  # fmt: skip
    use_tools(veil)
    allow(veil)
    rights = {"programs": ["ffmpeg"], "input_files": True}
    Repository(web).offer(manifest(entry_backend="backend.js", permissions=rights), {"backend.js": PROGRAM})
    addon = install(veil)
    for work in ({"inputs": [{"id": "0" * 32}]}, {"inputs": [{"ref": "x"}], "library": True}):
        job = do(veil, browser, addon, "convert", {"options": ["-an"], "name": "a.mp4", **work})
        assert "no permission for “library”" in job.error


@pytest.mark.parametrize(
    "change", [
        {"options": ["-i", "/etc/passwd"]}, {"options": ["-vf", "movie=/etc/passwd"]}, {"options": ["/srv/x.mp4"]}, {"options": ["-f", "tee"]},
        {"name": "x.sh"}, {"name": "x.m3u8"}, {"name": ""}, {"inputs": []}, {"inputs": [{"id": "../../veil.db"}]},
        {"inputs": [{"id": "0" * 32}]}, {"inputs": [{"ref": "gallery:1"}]}, {"inputs": ["/etc/passwd"]}, {"inputs": [{"path": "/etc/passwd"}]},
        {"inputs": [{"url": "http://127.0.0.1/"}]}, {"options": "-an"},
    ],
)  # fmt: skip
def test_ffmpeg_only_does_what_is_known(change: dict[str, Any], addon: str, clip: str, browser: Browser, veil: Application) -> None:  # fmt: skip
    work = {"inputs": [{"id": clip}], "options": ["-an"], "name": "a.mp4", **change}
    job = do(veil, browser, addon, "convert", work)
    assert job.state == "failed" and "root:" not in job.error and not job.file
    assert [path.name for path in veil.own.guests.places.library.folder(addon).iterdir()] == [clip]


def test_a_playlist_cannot_make_ffmpeg_read_other_files(addon: str, browser: Browser, veil: Application, tmp_path: Path) -> None:  # fmt: skip
    """The content decides what FFmpeg believes, so a text with the name of a video is the usual trick."""
    secret = tmp_path / "secret.mp4"
    film(secret, "-c:v", "libx264", "-c:a", "aac")
    for number, text in enumerate((f"ffconcat version 1.0\nfile '{secret}'\n", f"#EXTM3U\n#EXTINF:1,\nfile://{secret}\n#EXT-X-ENDLIST\n")):  # fmt: skip
        trick = tmp_path / f"trick{number}.mp4"
        trick.write_text(text)
        made = veil.own.guests.places.library.add(addon, trick.name, trick)["id"]
        assert "error" in run(browser, addon, "look", {"id": made})
        assert do(veil, browser, addon, "convert", {"inputs": [{"id": made}], "options": [], "name": "a.mp4"}).state == "failed"  # fmt: skip


# --- The cloud ---


def test_files_go_to_a_service_and_return(addon: str, browser: Browser, veil: Application, storage: Storage, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr("veil.core.services.base.WAITS", ())
    monkeypatch.setattr(extras, "CHUNK", 5)  # Many pieces.
    veil.services.client = storage.client()
    chosen = browser.post("/api/services", {"type": "s3", "name": "My cloud", "values": S3}).json["id"]
    browser.post("/api/settings", {"addon": addon, "values": {"place": chosen}})
    ref = send_text(browser, b"one two three")
    ask(browser, addon, "give", refs=[ref])
    job = do(veil, browser, addon, "round", files=[ref])
    assert job.state == "succeeded", job.error
    assert job.result["answer"] == {"about": {"ready": True, "name": "My cloud"}, "back": "back.txt", "text": "one two three"}  # fmt: skip
    # Not even its program learns which service it is, or how to get in.
    assert run(browser, addon, "settings")["result"] == {"place": True}
    assert service(browser, addon, "service.about")["answer"] == {"ready": True, "name": "My cloud"}
