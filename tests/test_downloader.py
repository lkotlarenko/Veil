# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Attacks on the Media Downloader, and its work, with the real yt-dlp and a pretended internet."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import PUBLIC_IP, Answer, Browser, FakeWeb, Seen, finish, wait_for
from tests.tools import Listener, film, needs_tools, use_tools
from veil.addons.downloader import runner
from veil.addons.downloader.fetch import REASONS
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application
from veil.core.job import CANCELLED, FAILED, SUCCEEDED, Job

SITE = "http://videos.example"
MP4 = ("-c:v", "libx264", "-c:a", "aac")


class Loader:
    def __init__(self, veil: Application, gallery: GalleryAddon, browser: Browser, web: FakeWeb) -> None:
        self.veil = veil
        self.web = web
        self.browser = browser
        self.media = gallery.context.folders("folders")[0]
        veil.addons.addons["downloader"].context.settings.set("enabled", True)

    def ask(self, route: str, url: object, **data: Any) -> Any:
        return self.browser.post(f"/api/addons/downloader/{route}", {"url": url, **data})

    def run(self, route: str, url: str, **data: Any) -> Job:
        reply = self.ask(route, url, **data)
        assert reply.status == 200, reply.json
        job_id = reply.json["job"]["id"]
        wait_for(lambda: (job := self.veil.jobs.get(job_id)) and job.finished, 60)
        return finish(self.veil.jobs, job_id)

    def again(self, entry: int) -> Job:
        reply = self.browser.post("/api/addons/downloader/history/again", {"id": entry})
        assert reply.status == 200, reply.json
        wait_for(lambda: (job := self.veil.jobs.get(reply.json["job"]["id"])) and job.finished, 60)
        return finish(self.veil.jobs, reply.json["job"]["id"])

    def save(self, url: str, **data: Any) -> Job:
        folder = self.browser.get("/api/shared-folders").json["folders"][0]["id"]
        return self.run("start", url, folder=folder, **data)

    def site(self, path: str, body: bytes | str, kind: str = "text/html") -> str:
        data = body.encode() if isinstance(body, str) else body
        self.web.pages[f"videos.example{path}"] = Answer(200, {"Content-Type": kind}, data)
        return f"{SITE}{path}"

    def files(self) -> list[Path]:
        return sorted(path for path in self.media.rglob("*") if path.is_file())

    def left(self) -> list[Path]:
        return [path for path in self.veil.jobs.folder.rglob("*") if path.is_file()]


@pytest.fixture
def loader(veil: Application, gallery: GalleryAddon, browser: Browser, web: FakeWeb) -> Loader:
    use_tools(veil)
    return Loader(veil, gallery, browser, web)


def page(title: str = "A film", source: str = "/film.mp4") -> str:
    return f'<html><head><title>{title}</title></head><body><video src="{source}"></video></body></html>'


@pytest.fixture
def clip(tmp_path: Path) -> bytes:
    return film(tmp_path / "clip.mp4", *MP4).read_bytes()


# --- Before anything is started ---


@needs_tools
@pytest.mark.parametrize(
    "url",
    ["file:///etc/passwd", "ftp://videos.example/a", "data:text/html,x", "javascript:alert(1)", "ytsearch:cats", "ytsearch5:cats", ":ytfav",
     "http://127.0.0.1/", "http://localhost:80/", "http://[::1]/", "http://169.254.169.254/latest/meta-data", "http://10.1.2.3/",
     "http://192.168.0.1/", "http://100.64.0.1/", "http://0.0.0.0/", "http://[::ffff:10.0.0.1]/", "http://2130706433/", "http://inside.example/",
     "http://videos.example:22/", "http://videos.example:8080/", "http://user:pass@videos.example/", "https://videos.example@127.0.0.1/",
     "--exec=touch pwned", "-o/tmp/x", "--config-location=/x", "-", "http://videos.example/\n--exec", "http://videos.example/ -o x",
     "http://videos.example\\@127.0.0.1/", "", "   ", "http://", "x" * 3000, "smb://videos.example/a", "\\\\videos.example\\a", "C:\\film.mp4",
     None, 5, ["http://videos.example/"], {"url": "x"}],
)  # fmt: skip
def test_dangerous_addresses_start_nothing(
    loader: Loader, url: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[object] = []
    monkeypatch.setattr("veil.core.contract.run", lambda *args, **more: started.append(args))
    addresses = loader.web.addresses
    addresses |= {
        name: [["127.0.0.1"]] for name in ("127.0.0.1", "localhost", "::1", "2130706433", "0.0.0.0")
    }
    addresses |= {
        name: [[name]]
        for name in ("169.254.169.254", "10.1.2.3", "192.168.0.1", "100.64.0.1", "::ffff:10.0.0.1")
    }
    addresses["inside.example"] = [["10.0.0.7"]]
    for route in ("look", "start"):
        reply = loader.ask(route, url)
        assert reply.status == 400, url
        assert reply.json["error"][0].isupper() and reply.json["error"].endswith(".")
    assert started == [] and loader.web.connections == []
    assert [job for job in loader.veil.jobs.all() if job.addon == "downloader"] == []


@needs_tools
def test_it_is_off_until_the_owner_switches_it_on(loader: Loader) -> None:
    settings = loader.veil.addons.addons["downloader"].context.settings
    settings.set("enabled", False)
    assert [loader.ask(route, SITE).status for route in ("look", "start")] == [403, 403]


@needs_tools
@pytest.mark.parametrize(
    "wrong", [{"sound": "exe"}, {"sound": "--exec"}, {"height": -1}, {"height": 10**9}, {"folder": "../.."}]
)
def test_made_up_choices_are_refused(loader: Loader, wrong: dict[str, Any]) -> None:
    assert loader.ask("start", SITE, **wrong).status == 400


# --- What a hostile website can try ---


@needs_tools
@pytest.mark.parametrize("way", ["redirect", "video", "playlist", "segment", "key", "frame", "dash"])
def test_a_page_cannot_reach_private_servers_or_files(
    loader: Loader, tmp_path: Path, clip: bytes, way: str
) -> None:
    secret = film(tmp_path / "secret.ts", "-c:v", "mpeg2video", "-c:a", "mp2")
    seen: list[str] = []
    with Listener(seen) as port:
        loader.web.addresses |= {"127.0.0.1": [["127.0.0.1"]], "inside.example": [["192.168.1.1"]]}
        harmless = loader.site("/good.ts", secret.read_bytes(), "video/mp2t")
        if way == "playlist":
            harmless = loader.site(
                "/good.m3u8", f"#EXTM3U\n#EXTINF:2,\n{harmless}\n#EXT-X-ENDLIST\n", "application/x-mpegurl"
            )
        for inner in (
            harmless,
            f"http://127.0.0.1:{port}/a",
            "http://127.0.0.1/a",
            "http://inside.example/a",
            f"file://{secret}",
        ):
            url = loader.site("/watch", page(source=inner))
            head = "#EXTM3U\n#EXT-X-TARGETDURATION:5\n"
            kind = "application/vnd.apple.mpegurl"
            if way == "redirect":
                loader.web.pages["videos.example/watch"] = Answer(302, {"Location": inner})
            elif way == "playlist":
                url = loader.site(
                    "/a.m3u8",
                    f"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1000,RESOLUTION=320x240\n{inner}\n",
                    kind,
                )
            elif way == "segment":
                url = loader.site("/a.m3u8", f"{head}#EXTINF:5,\n{inner}\n#EXT-X-ENDLIST\n", kind)
            elif way == "key":
                loader.site("/a.ts", bytes(1880), "video/mp2t")
                url = loader.site(
                    "/a.m3u8",
                    f'{head}#EXT-X-KEY:METHOD=AES-128,URI="{inner}"\n#EXTINF:5,\n/a.ts\n#EXT-X-ENDLIST\n',
                    kind,
                )
            elif way == "frame":
                loader.site(
                    "/watch",
                    f'<title>x</title><iframe src="{inner}"></iframe><meta property="og:video" content="{inner}">',
                )
            elif way == "dash":
                url = loader.site(
                    "/a.mpd",
                    '<?xml version="1.0"?><MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static" mediaPresentationDuration="PT2S">'
                    f'<Period><AdaptationSet mimeType="video/mp4"><Representation id="1" bandwidth="1000" width="320" height="240" codecs="avc1.4d401f">'
                    f"<BaseURL>{inner}</BaseURL></Representation></AdaptationSet></Period></MPD>", "application/dash+xml",
                )  # fmt: skip
            job = loader.save(url)
            if inner == harmless:  # The page works, so only the address makes the difference.
                if way == "key":  # The film is not a key, but it was fetched.
                    assert any(request.path == "/good.ts" for request in loader.web.requests)
                else:
                    assert job.state == SUCCEEDED, (way, job.error)
                for path in loader.files():
                    path.unlink()
                continue
            assert job.state == FAILED, (way, inner)
            assert job.error.endswith(".") and str(tmp_path) not in job.error
    assert seen == [] and set(loader.web.connections) <= {PUBLIC_IP}
    assert loader.files() == [] and loader.left() == []


@needs_tools
def test_a_name_that_changes_its_address_gains_nothing(loader: Loader) -> None:
    loader.site("/watch", page())
    loader.web.addresses["videos.example"] = [[PUBLIC_IP], ["127.0.0.1"]]
    job = loader.run("look", f"{SITE}/watch")
    assert job.state == FAILED and "not allowed" in job.error and loader.web.connections == []


@needs_tools
@pytest.mark.parametrize(
    "title",
    ["../../../../evil", "..\\..\\evil", "/etc/cron.d/evil", "-o evil", "--exec touch evil", "$(touch evil)", "`touch evil`; touch evil",
     "CON", "a\0b", "%(id)s%(ext)s", "x" * 500, "\u202egpj.exe", ".hidden", "C:evil", "file:evil", ""],
)  # fmt: skip
def test_titles_stay_harmless_names(loader: Loader, clip: bytes, title: str, tmp_path: Path) -> None:
    loader.site("/film.mp4", clip, "video/mp4")
    job = loader.save(
        loader.site("/watch", page(title.replace("&", "&amp;").replace("<", "&lt;"))), title=title
    )
    assert job.state == SUCCEEDED, job.error
    (path,) = loader.files()
    assert (
        path.parent == loader.media / "Downloads" and path.suffix == ".mp4" and len(path.name.encode()) <= 255
    )
    assert (
        not path.name.startswith((".", "-"))
        and path.name.isprintable()
        and not set(path.name) & set('/\\:*?"<>|')
    )
    assert not [found for found in tmp_path.rglob("evil*") if found.parent != path.parent]


@needs_tools
def test_settings_and_extensions_of_yt_dlp_are_ignored(
    loader: Loader, clip: bytes, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    config = f"--exec \"touch '{tmp_path / 'pwned'}'\"\n-o {tmp_path / 'pwned'}\n"
    plugin = f"open({str(tmp_path / 'pwned')!r}, 'w')\n"
    for name in (".config/yt-dlp/config", ".config/yt-dlp.conf", "yt-dlp.conf", ".yt-dlp/config"):
        (home / name).parent.mkdir(parents=True, exist_ok=True)
        (home / name).write_text(config)
    for name in (
        ".config/yt-dlp/plugins/x/yt_dlp_plugins/extractor/x.py",
        "yt_dlp_plugins/extractor/x.py",
        "yt_dlp.py",
    ):
        (home / name).parent.mkdir(parents=True, exist_ok=True)
        (home / name).write_text(plugin)
    for name in ("HOME", "XDG_CONFIG_HOME", "APPDATA", "USERPROFILE", "PYTHONPATH"):
        monkeypatch.setenv(name, str(home))
    monkeypatch.setenv("PYTHONSTARTUP", str(home / "yt_dlp.py"))
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.chdir(home)
    loader.site("/film.mp4", clip, "video/mp4")
    assert loader.save(loader.site("/watch", page())).state == SUCCEEDED
    assert not (tmp_path / "pwned").exists()


@needs_tools
def test_an_endless_video_ends(loader: Loader, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("veil.addons.downloader.fetch.MAX_BYTES", 3_000_000)

    def endless(write: Callable[[bytes], None]) -> None:
        while True:
            write(bytes(100_000))

    loader.web.pages["videos.example/film.mp4"] = Answer(
        200, chunks=endless, headers={"Content-Type": "video/mp4"}
    )
    job = loader.save(loader.site("/watch", page()))
    assert job.state == FAILED and "larger than" in job.error and loader.left() == []


@needs_tools
def test_a_download_that_takes_too_long_ends(
    loader: Loader, clip: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("veil.addons.downloader.fetch.LOAD_TIMEOUT", 4.0)

    def slow(write: Callable[[bytes], None]) -> None:
        write(clip)
        for _ in range(600):
            write(bytes(5000))
            time.sleep(0.05)

    loader.web.pages["videos.example/film.mp4"] = Answer(
        200, chunks=slow, headers={"Content-Type": "video/mp4", "Content-Length": "9000000"}
    )
    started = time.monotonic()
    job = loader.save(loader.site("/watch", page()))
    assert job.state == FAILED and "took too long" in job.error and loader.left() == []
    assert time.monotonic() - started < 15


@needs_tools
@pytest.mark.parametrize("method", ["SAMPLE-AES", "fairplay", "playready", "widevine"])
def test_protected_videos_are_left_alone(loader: Loader, method: str) -> None:
    """yt-dlp would give some of them to FFmpeg, past the proxy. The lock does not let it."""
    head = "#EXTM3U\n#EXT-X-TARGETDURATION:5\n"
    keys = {
        "SAMPLE-AES": '#EXT-X-KEY:METHOD=SAMPLE-AES,URI="/key"',
        "fairplay": '#EXT-X-KEY:METHOD=SAMPLE-AES,URI="skd://key",KEYFORMAT="com.apple.streamingkeydelivery"',
        "playready": '#EXT-X-KEY:METHOD=SAMPLE-AES,URI="data:x",KEYFORMAT="com.microsoft.playready"',
    }
    loader.site("/a.ts", bytes(1880), "video/mp2t")
    if method == "widevine":
        url = loader.site(
            "/a.mpd",
            '<?xml version="1.0"?><MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static" mediaPresentationDuration="PT2S">'
            '<Period><AdaptationSet mimeType="video/mp4"><ContentProtection schemeIdUri="urn:uuid:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed"/>'
            '<Representation id="1" bandwidth="1000" width="320" height="240" codecs="avc1.4d401f"><BaseURL>/film.mp4</BaseURL>'
            "</Representation></AdaptationSet></Period></MPD>", "application/dash+xml",
        )  # fmt: skip
    else:
        url = loader.site(
            "/a.m3u8", f"{head}{keys[method]}\n#EXTINF:5,\n/a.ts\n#EXT-X-ENDLIST\n", "application/x-mpegurl"
        )
    job = loader.save(url)
    assert job.state == FAILED and "protected against copying" in job.error, job.error
    assert loader.files() == []


# --- The lock around yt-dlp, without yt-dlp ---

ESCAPES = {
    "read": "open(SECRET).read()",
    "read_low": "os.open(SECRET, os.O_RDONLY)",
    "read_link": "os.symlink(SECRET, 'link')",
    "write": "open(OUTSIDE, 'w')",
    "write_low": "os.open(OUTSIDE, os.O_CREAT | os.O_WRONLY)",
    "write_up": "open('../outside', 'w')",
    "delete": "os.remove(SECRET)",
    "move_out": "(open('x', 'w').close(), os.rename('x', OUTSIDE))",
    "move_in": "os.rename(SECRET, 'x')",
    "folder": "os.mkdir(OUTSIDE)",
    "run": "subprocess.run([sys.executable, '-c', ''])",
    "run_shell": "subprocess.run('echo', shell=True)",
    "run_named": "subprocess.run([sys.executable], executable=DENO + 'x')",
    "deno_rights": "subprocess.run([DENO, 'run', '--allow-all', '-'])",
    "deno_short": "subprocess.run([DENO, 'run', '-A', '-'])",
    "system": "os.system('echo')",
    "connect": "socket.create_connection(('127.0.0.1', PORT + 1), 2)",
    "connect_away": "socket.socket().connect(('93.184.216.34', 80))",
    "look_up": "socket.getaddrinfo('example.com', 80)",
    "look_up_old": "socket.gethostbyname('example.com')",
    "datagram": "socket.socket(type=socket.SOCK_DGRAM).sendto(b'x', ('127.0.0.1', 53))",
    "listen": "socket.socket().bind(('127.0.0.1', 0))",
}
if sys.platform != "win32":
    ESCAPES["exec"] = "os.execv(sys.executable, [sys.executable, '-c', ''])"
    ESCAPES["fork"] = "os.fork()"
    ESCAPES["unix"] = "socket.socket(socket.AF_UNIX).connect('/run/x')"


@pytest.mark.parametrize("escape", ESCAPES)
def test_the_lock_holds(tmp_path: Path, escape: str) -> None:
    folder = tmp_path / "work"
    folder.mkdir()
    (tmp_path / "secret").write_text("secret")
    code = f"""
import os, runpy, socket, subprocess, sys
SECRET, OUTSIDE, DENO, PORT = {str(tmp_path / "secret")!r}, {str(tmp_path / "outside")!r}, {str(tmp_path / "deno")!r}, 9
runner = runpy.run_path({str(Path(runner.__file__))!r}, run_name="runner")
runner["lock"](os.getcwd(), sys.path, PORT, DENO)
open("own", "w").write("x"); assert open("own").read() == "x"; os.rename("own", "mine"); os.remove("mine")
import colorsys  # Python's own files can still be loaded.
try:
    {ESCAPES[escape]}
except PermissionError as exc:
    print("held" if "Veil" in str(exc) else exc)
else:
    print("escaped")
"""
    done = subprocess.run(
        [sys.executable, "-I", "-S", "-c", code],
        cwd=folder,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert done.stdout.strip() == "held", done.stdout + done.stderr
    assert (tmp_path / "secret").read_text() == "secret" and not (tmp_path / "outside").exists()


# --- Its work ---


@needs_tools
def test_a_video_is_inspected_and_saved(loader: Loader, clip: bytes) -> None:
    loader.site("/film.mp4", clip, "video/mp4")
    url = loader.site("/watch", page("Holiday &amp; sea"))
    found = loader.run("look", url)
    assert found.state == SUCCEEDED, found.error
    assert found.result["title"] == "Holiday & sea" and found.result["url"] == url
    assert found.result["sizes"] and str(loader.media) not in json.dumps(found.result)
    notes = loader.veil.notifications
    notes.change({"on": True})
    notes.choose("downloader", "", True)
    job = loader.save(url)
    assert (job.state, job.error) == (SUCCEEDED, "")
    (note,) = notes.public()["notes"]
    assert note["title"] == "A download is finished" and "Holiday" in note["private"] and "Holiday" not in note["text"]  # fmt: skip
    assert [path.name for path in loader.files()] == ["Holiday & sea.mp4"]
    items = loader.browser.get("/api/files?source=gallery&search=Holiday").json["items"]
    assert [item["name"] for item in items] == ["Holiday & sea.mp4"]
    assert loader.save(url).result["files"][0]["name"] == "Holiday & sea (2).mp4"
    assert loader.left() == []


@pytest.fixture
def stream(loader: Loader, tmp_path: Path) -> str:
    """A video in two sizes with its sound apart, cut into pieces, like most websites have it."""
    variants = []
    for name, size in (("big", "1280x720"), ("small", "640x360")):
        folder = tmp_path / name
        film(
            folder / "list.m3u8",
            "-c:v",
            "libx264",
            "-hls_time",
            "1",
            "-hls_list_size",
            "0",
            size=size,
            sound=False,
        )
        variants.append(
            f'#EXT-X-STREAM-INF:BANDWIDTH=500000,RESOLUTION={size},CODECS="avc1.64001f,mp4a.40.2",AUDIO="a"\n/{name}/list.m3u8'
        )
    film(
        tmp_path / "sound" / "list.m3u8",
        "-map",
        "1:a",
        "-c:a",
        "aac",
        "-hls_time",
        "1",
        "-hls_list_size",
        "0",
    )
    for path in [path for name in ("big", "small", "sound") for path in (tmp_path / name).iterdir()]:
        kind = "application/vnd.apple.mpegurl" if path.suffix == ".m3u8" else "video/mp2t"
        loader.site(f"/{path.parent.name}/{path.name}", path.read_bytes(), kind)
    media = '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="a",DEFAULT=YES,URI="/sound/list.m3u8"'
    return loader.site(
        "/all.m3u8", "\n".join(["#EXTM3U", media, *variants, ""]), "application/vnd.apple.mpegurl"
    )


@needs_tools
@pytest.mark.parametrize(
    ("choice", "ending", "height", "sound"),
    [({"height": 0}, "mp4", 720, "aac"), ({"height": 360}, "mp4", 360, "aac"), ({"height": 100}, "mp4", 360, "aac"),
     ({"sound": "m4a"}, "m4a", 0, "aac"), ({"sound": "mp3"}, "mp3", 0, "mp3")],
)  # fmt: skip
def test_size_and_sound_can_be_chosen(
    loader: Loader, stream: str, choice: dict[str, Any], ending: str, height: int, sound: str
) -> None:
    found = loader.run("look", stream).result
    assert [size["height"] for size in found["sizes"]] == [720, 360] and found["sound"] is not None
    job = loader.save(stream, **choice)
    assert (job.state, job.error) == (SUCCEEDED, "")
    (path,) = loader.files()
    info = loader.veil.addons.addons["downloader"].ffmpeg.look_at(path)  # type: ignore[attr-defined]
    assert path.suffix == f".{ending}" and info.sound == sound and abs(info.duration - 2) < 0.4
    assert (info.picture.height if info.picture else 0) == height
    assert loader.left() == []


@needs_tools
def test_without_a_folder_it_is_a_download(loader: Loader, clip: bytes) -> None:
    loader.site("/film.mp4", clip, "video/mp4")
    job = loader.run("start", loader.site("/watch", page("Süß")))
    reply = loader.browser.get(f"/api/jobs/{job.id}/file")
    assert reply.status == 200 and reply.body[4:8] == b"ftyp" and loader.files() == []


@needs_tools
@pytest.mark.parametrize(
    ("answer", "words"),
    [(Answer(404), "did not answer"), (Answer(200, {"Content-Type": "text/html"}, b"<html>nothing here</html>"), "found no video")],
)  # fmt: skip
def test_problems_are_explained(loader: Loader, answer: Answer, words: str) -> None:
    loader.web.pages["videos.example/watch"] = answer
    job = loader.run("look", f"{SITE}/watch")
    assert job.state == FAILED and words in job.error


@needs_tools
def test_a_web_page_that_pretends_to_be_a_video_is_not_saved(loader: Loader) -> None:
    loader.site("/film.mp4", b"<html>log in first</html>" * 100, "video/mp4")
    assert loader.save(loader.site("/watch", page())).state == FAILED
    assert loader.files() == [] and loader.left() == []


@needs_tools
def test_a_running_download_can_be_stopped(loader: Loader, clip: bytes) -> None:
    def slow(write: Callable[[bytes], None]) -> None:
        write(clip)
        for _ in range(600):
            write(bytes(5000))
            time.sleep(0.05)

    loader.web.pages["videos.example/film.mp4"] = Answer(
        200, chunks=slow, headers={"Content-Type": "video/mp4", "Content-Length": "9000000"}
    )
    job_id = loader.ask("start", loader.site("/watch", page())).json["job"]["id"]
    wait_for(lambda: (job := loader.veil.jobs.get(job_id)) and job.part > 0, 30)
    started = time.monotonic()
    loader.veil.jobs.cancel(job_id)
    assert finish(loader.veil.jobs, job_id).state == CANCELLED and time.monotonic() - started < 5
    assert loader.left() == []


@needs_tools
def test_a_full_disk_is_noticed_before_loading(
    loader: Loader, clip: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    loads: list[Seen] = []

    def huge(seen: Seen) -> Answer:
        loads.append(seen)
        return Answer(200, {"Content-Type": "video/mp4"}, clip)

    loader.web.pages["videos.example/film.mp4"] = huge
    monkeypatch.setattr("veil.core.media.work.has_room", lambda folder, needed=0: False)
    job = loader.save(loader.site("/watch", page()))
    assert job.state == FAILED and "disk space" in job.error and loader.files() == []


def test_the_best_fitting_formats_are_chosen() -> None:
    def video(height: int, sound: str = "none") -> dict[str, Any]:
        return {
            "height": height,
            "width": height * 16 // 9,
            "vcodec": "h264",
            "acodec": sound,
            "url": f"https://x/{height}",
        }

    tone = {"vcodec": "none", "acodec": "aac", "url": "https://x/a"}
    formats = [tone, video(360, "aac"), video(480), video(1080)]
    choose = runner.choose
    assert choose(formats, 0, False) == [video(1080), tone] and choose(formats, 720, False) == [
        video(480),
        tone,
    ]
    assert choose(formats, 360, False) == [video(360, "aac")] and choose(formats, 144, False) == [
        video(360, "aac")
    ]
    assert choose(formats, 0, True) == [tone] and choose([video(360, "aac")], 0, True) == [video(360, "aac")]
    assert choose([video(360)], 0, True) == [] and choose([], 0, False) == []
    assert not runner.usable({**video(360), "has_drm": "maybe", "protocol": "https"})


@pytest.mark.parametrize(
    ("message", "reason"),
    [("Sign in to confirm you're not a bot. Use --cookies", "robot"), ("This video is DRM protected", "protected"),
     ("Private video. Sign in if you've been granted access", "login"), ("Premieres in 3 hours", "live"), ("list index out of range", "other")],
)  # fmt: skip
def test_reasons_are_told_apart(message: str, reason: str) -> None:
    assert runner.why(RuntimeError(message)) == reason and reason in REASONS


def test_every_reason_has_words() -> None:
    known = {"nothing", "protected", "country", "live", "login", "robot", "unreachable", "large", "other"}
    assert set(REASONS) == known and all(
        "-" not in words and words.endswith(".") for words in REASONS.values()
    )
